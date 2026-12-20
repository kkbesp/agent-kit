#!/usr/bin/env python3
"""Генерация и правка картинок через OpenRouter Image API (POST /api/v1/images).

    imagegen.py gen "промпт" [-m sunburst] [-q high] [-a 16:9] [--ref фото.jpg] [-o папка]
    imagegen.py gen --prompt-file prompt.txt --dry-run   # проверить запрос, ничего не тратя
    imagegen.py models [фильтр]                          # модели и их параметры (бесплатно)
    imagegen.py price <модель>                           # тарифы модели (бесплатно)
    imagegen.py balance                                  # остаток лимита ключа (бесплатно)

Ключ: $OPENROUTER_API_KEY, иначе macOS Keychain (service openrouter-token).
Только стандартная библиотека Python.
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-image-2.6-sunburst"
DEFAULT_OUT = Path.home() / "Pictures/ai-images"
ALIASES = {
    "sunburst": "openai/gpt-image-2.6-sunburst",
    "flare": "openai/gpt-image-2.6-flare",
    "banana": "google/gemini-nano-banana-2.1",
    "seedream": "bytedance-seed/seedream-5-5",
    "flux": "black-forest-labs/flux-3-image",
}
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif", "image/svg+xml": "svg"}
# Параметры запроса, которые сверяются с supported_parameters модели.
CHECKED = ["quality", "aspect_ratio", "resolution", "size", "n", "output_format", "background",
           "output_compression", "seed", "input_references", "markup", "frame_count", "frame_duration_ms"]


def die(msg: str, code: int = 1) -> None:
    print(f"ошибка: {msg}", file=sys.stderr)
    sys.exit(code)


def api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key and sys.platform == "darwin":
        r = subprocess.run(["security", "find-generic-password", "-a", os.environ.get("USER", ""),
                            "-s", "openrouter-token", "-w"], capture_output=True, text=True)
        key = r.stdout.strip()
    if not key:
        die("нет ключа: задай OPENROUTER_API_KEY или запись openrouter-token в Keychain")
    return key


def request(method: str, path: str, body: dict | None = None, auth: bool = True, timeout: int = 60) -> dict:
    headers = {"Content-Type": "application/json", "X-Title": "image-gen"}
    if auth:
        headers["Authorization"] = f"Bearer {api_key()}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            err = json.loads(raw).get("error", {})
            msg = err.get("message") or raw
            src = (err.get("metadata") or {}).get("limit_source")
        except (json.JSONDecodeError, AttributeError):
            msg, src = raw, None
        hint = {
            401: "ключ не принят",
            402: "не хватает баланса или in-flight бюджета (деньги не списаны)",
            403: "исчерпан лимит ключа",
            429: "лимит частоты, повтори позже",
            502: "генерация не завершилась (деньги не списаны)",
        }.get(e.code, "")
        die(f"HTTP {e.code} {hint} {f'[{src}]' if src else ''}: {msg[:800]}".strip())
    except urllib.error.URLError as e:
        die(f"сеть: {e.reason}")
    except TimeoutError:
        die(f"таймаут {timeout} с — генерация могла завершиться и списаться; проверь `balance`")
    return {}


def resolve_model(name: str) -> str:
    return ALIASES.get(name, name)


def model_info(model: str) -> dict:
    data = request("GET", "/images/models", auth=False).get("data", [])
    for m in data:
        if m["id"] == model:
            return m
    close = [m["id"] for m in data if model.split("/")[-1].split("-")[0] in m["id"]][:8]
    die(f"модели {model} нет в /images/models. Похожие: {', '.join(close) or '—'}. Список: imagegen.py models")
    return {}


def describe(desc: dict) -> str:
    t = desc.get("type")
    if t == "enum":
        return "|".join(map(str, desc["values"]))
    if t == "range":
        return f"{desc['min']}-{desc['max']}"
    return "да"


def check_params(payload: dict, info: dict) -> None:
    sup = info.get("supported_parameters", {})
    problems = []
    for key in CHECKED:
        if key not in payload:
            continue
        val = payload[key]
        if key not in sup:
            problems.append(f"{key}: модель не поддерживает")
            continue
        d = sup[key]
        if d.get("type") == "enum" and str(val) not in map(str, d["values"]):
            problems.append(f"{key}={val}: допустимо {describe(d)}")
        if d.get("type") == "range":
            n = len(val) if isinstance(val, list) else val
            if isinstance(n, int) and not d["min"] <= n <= d["max"]:
                problems.append(f"{key}={n}: допустимо {describe(d)}")
    if problems:
        die("параметры не подходят модели " + info["id"] + ":\n  " + "\n  ".join(problems))


def to_ref(src: str) -> dict:
    if re.match(r"^(https?|data):", src):
        url = src
    else:
        p = Path(src).expanduser()
        if not p.is_file():
            die(f"нет файла референса {p}")
        mime = mimetypes.guess_type(p.name)[0] or "image/png"
        if not mime.startswith("image/"):
            die(f"{p} не картинка ({mime})")
        if p.stat().st_size > 20 * 1024 * 1024:
            die(f"{p} больше 20 МБ — уменьши перед отправкой")
        url = f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"
    return {"type": "image_url", "image_url": {"url": url}}


def slug(text: str) -> str:
    words = re.findall(r"\w+", text.lower())[:6]
    return ("-".join(words) or "image")[:48]


def cmd_gen(a: argparse.Namespace) -> None:
    prompt = Path(a.prompt_file).expanduser().read_text().strip() if a.prompt_file else (a.prompt or "").strip()
    if not prompt:
        die("пустой промпт")
    model = resolve_model(a.model)
    payload: dict = {"model": model, "prompt": prompt}
    for key, val in [("quality", a.quality), ("aspect_ratio", a.aspect), ("resolution", a.resolution),
                     ("size", a.size), ("n", a.n), ("output_format", a.format), ("background", a.background),
                     ("output_compression", a.compression), ("seed", a.seed),
                     ("frame_count", a.frames), ("frame_duration_ms", a.frame_ms)]:
        if val is not None:
            payload[key] = val
    if a.ref:
        payload["input_references"] = [to_ref(r) for r in a.ref]
    if a.markup:
        if not a.ref:
            die("--markup работает только вместе с --ref (правка исходной картинки)")
        payload["markup"] = to_ref(a.markup)
    if a.background == "transparent" and a.format not in (None, "png", "webp"):
        die("прозрачный фон — только png или webp")

    info = model_info(model)
    check_params(payload, info)

    shown = {k: v for k, v in payload.items() if k not in ("input_references", "markup", "prompt")}
    if a.ref:
        shown["input_references"] = a.ref
    if a.markup:
        shown["markup"] = a.markup
    if a.dry_run:
        print(json.dumps({"dry_run": True, "endpoint": "POST /api/v1/images", "params": shown,
                          "prompt_chars": len(prompt), "prompt": prompt}, ensure_ascii=False, indent=2))
        return

    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    res = request("POST", "/images", payload, timeout=a.timeout)
    took = round(time.time() - t0, 1)
    base = a.name or f"{time.strftime('%Y%m%d-%H%M%S')}-{slug(prompt)}"
    files = []
    for i, img in enumerate(res.get("data", []), 1):
        ext = EXT.get(img.get("media_type", ""), a.format or "png")
        path = out / f"{base}{'' if len(res['data']) == 1 else f'-{i}'}.{ext}"
        if img.get("b64_json"):
            path.write_bytes(base64.b64decode(img["b64_json"]))
        elif img.get("url"):
            urllib.request.urlretrieve(img["url"], path)
        else:
            continue
        files.append(str(path))
    if not files:
        die("ответ без картинок: " + json.dumps(res, ensure_ascii=False)[:500])
    usage = res.get("usage", {})
    meta = {"model": model, "params": shown, "prompt": prompt, "files": files,
            "cost_usd": usage.get("cost"), "seconds": took, "created": res.get("created")}
    Path(out / f"{base}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(json.dumps({"files": files, "cost_usd": usage.get("cost"), "seconds": took,
                      "meta": str(out / f"{base}.json")}, ensure_ascii=False, indent=2))


def cmd_models(a: argparse.Namespace) -> None:
    data = request("GET", "/images/models", auth=False).get("data", [])
    for m in sorted(data, key=lambda m: m["id"]):
        if a.filter and a.filter.lower() not in m["id"].lower():
            continue
        params = ", ".join(f"{k}={describe(v)}" for k, v in m.get("supported_parameters", {}).items())
        print(f"{m['id']}\n    {params}")


def cmd_price(a: argparse.Namespace) -> None:
    model = resolve_model(a.model)
    eps = request("GET", f"/images/models/{model}/endpoints", auth=False).get("endpoints", [])
    if not eps:
        die(f"нет эндпоинтов у {model}")
    for ep in eps:
        print(ep.get("provider_slug"))
        for p in ep.get("pricing", []):
            unit = p["unit"]
            cost = p["cost_usd"] * 1_000_000 if unit == "token" else p["cost_usd"]
            per = "за 1M токенов" if unit == "token" else f"за {unit}"
            print(f"    {p['billable']}{' (' + p['variant'] + ')' if p.get('variant') else ''}: ${cost:g} {per}")


def cmd_balance(_: argparse.Namespace) -> None:
    d = request("GET", "/key").get("data", {})
    print(json.dumps({k: d.get(k) for k in ("limit", "limit_remaining", "usage", "usage_daily", "usage_monthly")},
                     indent=2))


def main() -> None:
    p = argparse.ArgumentParser(description="OpenRouter Image API")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen", help="сгенерировать или отредактировать картинку")
    g.add_argument("prompt", nargs="?")
    g.add_argument("--prompt-file")
    g.add_argument("-m", "--model", default=DEFAULT_MODEL, help=f"id или алиас: {', '.join(ALIASES)}")
    g.add_argument("-q", "--quality", help="low|medium|high|xhigh|max|auto (GPT Image)")
    g.add_argument("-a", "--aspect", help="1:1, 16:9, 9:16, 4:5 …")
    g.add_argument("-r", "--resolution", help="1K|2K|4K (Nano Banana, Seedream, Flux)")
    g.add_argument("--size", help="тир (2K) или пиксели 2048x2048, если провайдер принимает")
    g.add_argument("-n", type=int)
    g.add_argument("-f", "--format", choices=["png", "jpeg", "webp", "gif", "svg"])
    g.add_argument("--background", choices=["auto", "transparent", "opaque"])
    g.add_argument("--compression", type=int)
    g.add_argument("--seed", type=int)
    g.add_argument("--frames", type=int, help="кадров GIF")
    g.add_argument("--frame-ms", type=int, help="мс на кадр GIF")
    g.add_argument("--ref", action="append", help="референс: путь или URL (можно несколько)")
    g.add_argument("--markup", help="прозрачный PNG с разметкой места правки (GPT Image 2.6)")
    g.add_argument("-o", "--out", default=str(DEFAULT_OUT))
    g.add_argument("--name", help="имя файла без расширения")
    g.add_argument("--timeout", type=int, default=600)
    g.add_argument("--dry-run", action="store_true", help="проверить и показать запрос без генерации")
    g.set_defaults(fn=cmd_gen)
    m = sub.add_parser("models", help="модели Image API и их параметры")
    m.add_argument("filter", nargs="?")
    m.set_defaults(fn=cmd_models)
    pr = sub.add_parser("price", help="тарифы модели")
    pr.add_argument("model")
    pr.set_defaults(fn=cmd_price)
    b = sub.add_parser("balance", help="лимит и расход ключа")
    b.set_defaults(fn=cmd_balance)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
