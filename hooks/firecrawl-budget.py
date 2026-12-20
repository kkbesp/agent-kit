#!/usr/bin/env python3
"""PreToolUse-хук на Bash: не даёт сжечь кредиты Firecrawl вслепую.

Зачем. Тариф — 1000 кредитов в месяц, и списываются они за работу инфраструктуры,
а не за результат: 403 и 404 стоят столько же, сколько удачный скрейп. Серверный
кэш (`--max-age`) ускоряет повтор, но кредит берёт заново — проверено замером,
на экономию рассчитывать нельзя.

Три вещи агент не может знать заранее, поэтому их считает харнесс:

  1. `crawl` без `--limit`. Предполётная проверка баланса идёт по `limit`, а не по
     фактическому числу страниц, и дефолт равен 10000. На тысяче кредитов любой
     такой запрос гарантированно падает в 402.
  2. Смета больше остатка. Модификаторы складываются поверх базовой цены
     (JSON-извлечение +4 за страницу), и `crawl --limit 200 --format json`
     это 1000 кредитов, то есть весь месяц одной командой.
  3. Мёртвый URL. Домен не резолвится или страница отдаёт 404 — кредит спишется
     всё равно, а результата не будет.

Что блокируем и что нет:
  - deny — crawl без лимита, смета больше остатка, домен не резолвится.
    Это случаи, где запрос точно не окупится.
  - ask — 404 или 410 на предварительном запросе. Не deny, потому что часть
    сайтов отдаёт 404 голому curl и настоящую страницу браузеру Firecrawl —
    ровно то, ради чего его и зовут. Решает человек.
  - additionalContext — смета и остаток, когда сумма заметная. Не мешает работать,
    но агент видит цену до того, как потратит.

Специально НЕ трогаем:
  `parse`, `research`, `developer`, `agent`, `interact` — их цена не описана в
  биллинге поштучно (`interact` идёт по минутам сессии), сметы не построить.
  Проверка живости URL — только когда адресов не больше пяти, иначе хук сам
  становится дороже пользы.

Потолок известен: считаем по флагам командной строки. Стоимость PDF-страниц
и enhanced-режима заранее неизвестна, так что смета — нижняя граница, о чём
сказано в тексте предупреждения.

Самопроверка: python3 hooks/firecrawl-budget.py --self-test
"""

import json
import math
import os
import re
import shlex
import subprocess
import sys
import time

CACHE = os.path.expanduser("~/.cache/codex-hooks/firecrawl-credits.json")
TTL = 300
NOISY_AT = 25        # с этой сметы показываем цену агенту
LOW_BALANCE = 100    # с этого остатка показываем цену всегда
JSON_SURCHARGE = 4   # LLM-извлечение, +4 к странице
PRICED = {"scrape", "crawl", "map", "search"}


def segments(cmd):
    """Команда разбита по |, &&, ||, ; — вернуть аргументы тех кусков, что зовут firecrawl."""
    out = []
    for part in re.split(r"\|\||&&|[|;\n]", cmd):
        try:
            argv = shlex.split(part)
        except ValueError:
            continue
        while argv and argv[0] in ("npx", "-y", "sudo", "time", "env"):
            argv = argv[1:]
        if not argv:
            continue
        head = os.path.basename(argv[0]).split("@")[0]
        if head == "firecrawl":
            out.append(argv[1:])
    return out


def opt(argv, name):
    """Значение флага: --name X или --name=X. None — флага нет."""
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


def urls(argv):
    out = [a for a in argv if a.startswith(("http://", "https://"))]
    u = opt(argv, "-u") or opt(argv, "--url")
    if u and u not in out:
        out.append(u)
    return out


def per_page(argv):
    """Цена одной страницы с учётом модификаторов, которые видно по флагам."""
    price = 1
    fmt = (opt(argv, "-f") or opt(argv, "--format") or
           opt(argv, "--scrape-formats") or "")
    if "json" in fmt.split(",") or "--schema" in argv or "--schema-file" in argv:
        price += JSON_SURCHARGE
    return price


def estimate(argv):
    """(кредиты, пояснение) либо (None, None), если цена не считается."""
    if not argv:
        return None, None
    sub = argv[0]
    if sub not in PRICED:
        return None, None
    pp = per_page(argv)

    if sub == "map":
        return 1, "map — 1 за вызов"
    if sub == "scrape":
        n = max(len(urls(argv)), 1)
        return n * pp, f"scrape — {n} стр. по {pp}"
    if sub == "crawl":
        lim = opt(argv, "--limit")
        if lim is None or not lim.isdigit():
            return None, None
        n = int(lim)
        return n * pp, f"crawl — до {n} стр. по {pp}"
    if sub == "search":
        lim = opt(argv, "--limit")
        n = int(lim) if lim and lim.isdigit() else 5
        cost = math.ceil(n / 10) * 2
        note = f"search — {n} рез. = {cost}"
        if "--scrape" in argv:
            cost += n * pp
            note += f" + скрейп {n} по {pp}"
        return cost, note
    return None, None


def balance():
    """Остаток кредитов. None — не смогли узнать (тогда не мешаем работать)."""
    try:
        with open(CACHE) as f:
            c = json.load(f)
        if time.time() - c.get("at", 0) < TTL:
            return c.get("left")
    except Exception:
        pass
    try:
        out = subprocess.run(["firecrawl", "credit-usage"],
                             capture_output=True, text=True, timeout=15)
        m = re.search(r"Remaining Credits:\s*([\d,]+)", out.stdout)
        if not m:
            return None
        left = int(m.group(1).replace(",", ""))
    except Exception:
        return None
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w") as f:
            json.dump({"left": left, "at": time.time()}, f)
    except Exception:
        pass
    return left


def probe(url):
    """'dns' — домен не резолвится, 'gone' — 404/410, иначе None."""
    try:
        r = subprocess.run(
            ["curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
             "-L", "-m", "6", "-r", "0-0",
             "-A", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", url],
            capture_output=True, text=True, timeout=12)
    except Exception:
        return None
    if r.returncode == 6:
        return "dns"
    if r.returncode != 0:
        return None
    return "gone" if r.stdout.strip() in ("404", "410") else None


def verdict(argv):
    """(решение, текст) — решение из allow/ask/deny, текст пустой при allow."""
    if not argv:
        return "allow", ""
    sub = argv[0]

    if sub == "crawl" and "--status" not in argv and "--cancel" not in argv:
        lim = opt(argv, "--limit")
        if lim is None:
            return "deny", (
                "У `crawl` нет `--limit`. Предполётная проверка баланса идёт по этому "
                "параметру, а не по числу найденных страниц, и по умолчанию он равен "
                "10000 — запрос упрётся в 402 при любом остатке меньше 10000.\n\n"
                "Поставь явный лимит. Не знаешь размер раздела — сначала "
                "`firecrawl map <url>`, это 1 кредит и полный список URL.")

    cost, note = estimate(argv)
    left = balance() if (cost or sub in PRICED) else None

    if cost and left is not None and cost > left:
        return "deny", (
            f"Смета {cost} кредитов, на счету {left}. Запрос не влезает.\n\n"
            f"Расчёт: {note}. Модификаторы складываются поверх базовой цены "
            f"(JSON-извлечение +4 за страницу), так что сузить можно лимитом, "
            f"числом URL или отказом от `--format json`.")

    if sub in ("scrape", "crawl", "map"):
        targets = urls(argv)[:5]
        dead = [(u, probe(u)) for u in targets]
        dead = [(u, s) for u, s in dead if s]
        if any(s == "dns" for _, s in dead):
            bad = ", ".join(u for u, s in dead if s == "dns")
            return "deny", (
                f"Домен не резолвится: {bad}\n\nКредит спишется за работу "
                f"инфраструктуры даже при неудаче. Проверь адрес — опечатка "
                f"в домене или сайт уже не существует.")
        if dead:
            bad = ", ".join(u for u, _ in dead)
            return "ask", (
                f"Страница отдаёт 404/410 на обычный запрос: {bad}\n\n"
                f"Кредит спишется в любом случае. Если адрес просто неверный — "
                f"поправь. Если сайт так отвечает всем, кроме браузера, — "
                f"Firecrawl как раз для этого, подтверждай.")

    return "allow", ""


def note(argv):
    """Незаблокирующая подсказка про цену, либо None."""
    cost, expl = estimate(argv)
    if not cost:
        return None
    left = balance()
    if left is None:
        return None
    if cost < NOISY_AT and left >= LOW_BALANCE:
        return None
    return (f"Смета этой команды Firecrawl: {cost} кредитов ({expl}). "
            f"На счету {left} из 1000 в месяц. Оценка нижняя — страницы PDF "
            f"и enhanced-режим добавляют сверху.")


def selftest():
    fails = 0

    def eq(got, want, what):
        nonlocal fails
        if got != want:
            print(f"FAIL: {what} — получили {got!r}, ждали {want!r}")
            fails = 1

    eq(segments("firecrawl scrape https://a.com"), [["scrape", "https://a.com"]], "простая команда")
    eq(segments("npx -y firecrawl-cli@latest crawl https://a.com"), [], "npx-пакет не CLI-бинарь")
    eq(segments("rg firecrawl notes.md"), [], "упоминание в грепе — не вызов")
    eq(segments("cat .firecrawl/x.md"), [], "путь с firecrawl — не вызов")
    eq(segments("echo hi && firecrawl map https://a.com"), [["map", "https://a.com"]], "второй в цепочке")
    eq(segments("firecrawl search q | head"), [["search", "q"]], "пайп обрезан")

    eq(opt(["--limit", "50"], "--limit"), "50", "флаг через пробел")
    eq(opt(["--limit=50"], "--limit"), "50", "флаг через равно")
    eq(opt(["--limit"], "--limit"), None, "флаг без значения")

    eq(per_page(["scrape", "-f", "markdown"]), 1, "markdown без наценки")
    eq(per_page(["scrape", "-f", "json"]), 5, "json +4")
    eq(per_page(["scrape", "--format", "markdown,json"]), 5, "json в списке форматов")
    eq(per_page(["scrape", "--schema-file", "s.json"]), 5, "схема это тоже извлечение")
    eq(per_page(["scrape", "-f", "jsonld"]), 1, "jsonld не json")

    eq(estimate(["map", "https://a.com"])[0], 1, "map 1")
    eq(estimate(["scrape", "https://a.com", "https://b.com"])[0], 2, "два URL")
    eq(estimate(["scrape", "https://a.com", "-f", "json"])[0], 5, "URL с извлечением")
    eq(estimate(["crawl", "https://a.com", "--limit", "200"])[0], 200, "crawl по лимиту")
    eq(estimate(["crawl", "https://a.com", "--limit", "200", "-f", "json"])[0], 1000, "crawl с извлечением")
    eq(estimate(["crawl", "https://a.com"])[0], None, "crawl без лимита не считается")
    eq(estimate(["search", "q"])[0], 2, "поиск по умолчанию 5 результатов")
    eq(estimate(["search", "q", "--limit", "11"])[0], 4, "11 результатов округляются до двух десятков")
    eq(estimate(["search", "q", "--limit", "10", "--scrape"])[0], 12, "поиск со скрейпом")
    eq(estimate(["parse", "f.pdf"])[0], None, "parse не считаем")
    eq(estimate(["interact", "click"])[0], None, "interact не считаем")

    d, txt = verdict(["crawl", "https://a.com"])
    eq(d, "deny", "crawl без лимита блокируется")
    if "10000" not in txt:
        print("FAIL: в отказе нет настоящего числа дефолтного лимита")
        fails = 1
    eq(verdict(["crawl", "019fcf00-abcd", "--status"])[0], "allow", "проверка статуса не блокируется")
    eq(verdict(["parse", "f.pdf"])[0], "allow", "parse проходит")

    live = balance()
    if live is None:
        print("  SKIP: остаток кредитов недоступен, живые проверки пропущены")
    else:
        print(f"  живая проверка: остаток {live}")
        eq(verdict(["crawl", "https://a.com", "--limit", str(live + 500)])[0], "deny",
           "смета больше остатка блокируется")
        eq(probe("https://докен-которого-нет-12345.invalid"), "dns", "мёртвый домен опознан")
        eq(probe("https://docs.firecrawl.dev/billing"), None, "живая страница проходит")

    print("self-test: OK" if not fails else "self-test: ЕСТЬ ПАДЕНИЯ")
    return fails


def main():
    if "--self-test" in sys.argv:
        sys.exit(selftest())

    try:
        data = json.load(sys.stdin)
    except Exception:
        print("{}")
        return
    if data.get("tool_name") != "Bash":
        print("{}")
        return
    cmd = (data.get("tool_input") or {}).get("command", "")
    if "firecrawl" not in cmd:
        print("{}")
        return

    calls = segments(cmd)
    if not calls:
        print("{}")
        return

    notes = []
    for argv in calls:
        decision, reason = verdict(argv)
        if decision != "allow":
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": reason,
            }}, ensure_ascii=False))
            return
        n = note(argv)
        if n:
            notes.append(n)

    if notes:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": " ".join(notes),
        }}, ensure_ascii=False))
        return
    print("{}")


if __name__ == "__main__":
    main()
