#!/usr/bin/env python3
"""Барьер против молчаливой потери кусков файла.

Инцидент, из которого вырос хук: правка SPEC.md питоновским срезом
`s[:a] + new + s[b:]`, где якорь конца стоял на заголовке далеко ниже якоря
начала. Между ними лежал целый раздел — он исчез без единой ошибки.

Суть класса: Edit требует точного совпадения и ПАДАЕТ при промахе. Перезапись
файла целиком из Bash (срез по индексам, heredoc поверх существующего, tee)
не падает никогда — она делает ровно то, что попросили, даже если попросили
выбросить половину.

Широкая перезапись чистого файла с версией в HEAD проходит. Для остальных
распознанных файлов сохраняется проверенная краткосрочная копия в скрытом кеше:
до 5 МБ на файл, 50 МБ и 20 копий всего, очистка старше 3 дней при использовании.
Если копия невозможна или пути неоднозначны, нужен одноразовый диалог с человеком.
"""
import json
import os
import re
import subprocess
import sys
import hashlib
from pathlib import Path
import tempfile
import fcntl
import time

sys.dont_write_bytecode = True
from destructive_guard import confirm_operation, effective_cwd

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_CACHE_BYTES = 50 * 1024 * 1024
MAX_COPIES = 20
MAX_AGE_SECONDS = 3 * 24 * 60 * 60

# --- срез по индексам с последующей записью: ровно тот случай ---
SLICE_REWRITE = re.compile(
    r"""(?xs)
    (?=.*\bopen\s*\([^)]*['"]w['"])          # где-то открывают файл на запись
    (?=.*(?:\.index\s*\(|\.find\s*\(|\brindex\b))  # и ищут якорь
    .*\[\s*:?\s*[A-Za-z_]\w*\s*:?\s*\]?      # и режут по вычисленному индексу
    """
)
SLICE_SIMPLE = re.compile(r"\w+\s*\[\s*:\s*\w+\s*\]\s*\+.*\+\s*\w+\s*\[\s*\w+\s*:\s*\]")

# --- перезапись целиком через редирект/heredoc/tee ---
REDIR = re.compile(r"(?<![>\d])>\s*(?!>)([^\s;|&<>]+)")
TEE = re.compile(r"\btee\b\s+(?!-a\b)(?:--\s+)?([^\s;|&<>]+)")
QUOTED = re.compile(r"""['"]([^'"\n]{3,})['"]""")

SAFE_PREFIXES = ("/tmp/", "/private/tmp/", "/var/folders/", "/dev/")


def is_safe(path: str) -> bool:
    return any(path.startswith(p) for p in SAFE_PREFIXES)


def tracked_by_git(path: str) -> bool:
    d = os.path.dirname(os.path.abspath(path)) or "."
    try:
        r = subprocess.run(
            ["git", "-C", d, "ls-files", "--error-unmatch", os.path.abspath(path)],
            capture_output=True, timeout=5,
        )
        if r.returncode != 0:
            return False
        # Being tracked does not preserve edits made since the last commit.
        diff = subprocess.run(
            ["git", "-C", d, "diff", "--quiet", "HEAD", "--", os.path.abspath(path)],
            capture_output=True, timeout=5,
        )
        return diff.returncode == 0
    except Exception:
        return False


def backup_before_rewrite(path):
    source = Path(path)
    if source.is_symlink():
        raise OSError("Файл является ссылкой; автоматическая копия не создаётся")
    size = source.stat().st_size
    if size > MAX_FILE_BYTES:
        raise OSError(f"Размер файла {size / 1024 / 1024:.1f} МБ, лимит копии — 5 МБ")
    with source.open("rb") as f:
        body = f.read(MAX_FILE_BYTES + 1)
    if len(body) > MAX_FILE_BYTES:
        raise OSError("Файл больше 5 МБ; автоматическая копия не создаётся")
    directory = Path.home() / "Library" / "Caches" / "agent-safety" / "rewrite-originals"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    digest = hashlib.sha256(body).hexdigest()
    saved = directory / (digest + ".bak")
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        snapshots = []
        for entry in directory.iterdir():
            if not re.fullmatch(r"[a-f0-9]{64}\.bak", entry.name) or entry.is_symlink():
                continue
            stat = entry.stat()
            if time.time() - stat.st_mtime > MAX_AGE_SECONDS:
                entry.unlink()
            else:
                snapshots.append((stat.st_mtime, entry, stat.st_size))
        if saved.exists():
            if saved.is_symlink() or saved.read_bytes() != body:
                raise OSError("Существующая копия не прошла проверку")
            os.utime(saved, None)
            return str(saved)
        snapshots.sort()
        total = sum(size for _, _, size in snapshots)
        while snapshots and (len(snapshots) >= MAX_COPIES or total + len(body) > MAX_CACHE_BYTES):
            _, oldest, size = snapshots.pop(0)
            oldest.unlink()
            total -= size
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(prefix=".incoming-", dir=directory, delete=False) as f:
                temporary = Path(f.name)
                f.write(body)
            if temporary.read_bytes() != body:
                raise OSError("Не удалось проверить копию исходного файла")
            os.replace(temporary, saved)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
    return str(saved)


def preflight_backups(paths):
    if len(paths) > MAX_COPIES:
        raise OSError("За один вызов переписывается больше 20 файлов; лимит кеша не позволяет сохранить их все")
    sizes = [Path(path).stat().st_size for path in paths]
    if any(size > MAX_FILE_BYTES for size in sizes):
        raise OSError("Один из файлов больше 5 МБ; автоматическая копия не создаётся")
    if sum(sizes) > MAX_CACHE_BYTES:
        raise OSError("Исходники одного вызова превышают общий лимит кеша 50 МБ")


def candidates(cmd: str):
    out = []
    for m in list(REDIR.finditer(cmd)) + list(TEE.finditer(cmd)):
        out.append(m.group(1))
    for m in QUOTED.finditer(cmd):
        s = m.group(1)
        if "/" in s or re.search(r"\.\w{1,5}$", s):
            out.append(s)
    seen, res = set(), []
    for p in out:
        p = p.strip().strip("'\"")
        if p in seen:
            continue
        seen.add(p)
        try:
            if os.path.isfile(p) and not is_safe(os.path.abspath(p)):
                res.append(p)
        except OSError:
            pass
    return res


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    if payload.get("tool_name") != "Bash":
        return 0
    try:
        os.chdir(effective_cwd(payload))
    except OSError:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "Не удалось определить рабочую папку для сохранения исходника."}}, ensure_ascii=False))
        return 0
    cmd = (payload.get("tool_input") or {}).get("command") or ""
    if not cmd:
        return 0

    sliced = bool(SLICE_REWRITE.search(cmd) or SLICE_SIMPLE.search(cmd))
    # Python source is not shell syntax. Keep real redirects in its header.
    # Do not strip shell-interpreter heredocs: their bodies execute shell I/O.
    shell = re.sub(
        r"(?ms)^([ \t]*(?:\S*/)?python(?:\d+(?:\.\d+)*)?\s+-\s+<<-?\s*(['\"]?)([A-Za-z_]\w*)\2[^\n]*\n).*?^\t*\3[ \t]*$",
        lambda match: match.group(1), cmd,
    )
    heredoc = bool(re.search(r"<<-?\s*['\"]?\w+", shell)) and bool(REDIR.search(shell))
    if not (sliced or heredoc or TEE.search(shell)):
        return 0

    changes_directory = bool(re.search(r"(?:^|[;&|\n])\s*cd\s+|\bos\.chdir\s*\(", cmd))
    if changes_directory:
        accepted, reason = confirm_operation(
            payload, "Перезапись со сменой папки внутри команды. Пути копий нельзя определить надёжно; лучше указать workdir отдельно.", command=cmd,
        )
        # Allowed: say nothing (the note was repeated in the context ~700 times in 5 days).
        if accepted:
            return 0
        decision = {"permissionDecision": "deny", "permissionDecisionReason": reason}
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}}, ensure_ascii=False))
        return 0

    at_risk = [p for p in candidates(cmd if sliced else shell) if not tracked_by_git(p)]
    if not at_risk:
        return 0

    copies = []
    try:
        preflight_backups(at_risk)
        for path in at_risk:
            copies.append(f"{os.path.abspath(path)} → {backup_before_rewrite(path)}")
        decision = {"additionalContext": "Перед перезаписью сохранены исходники в краткосрочном кеше (до 3 дней, с очисткой при использовании): " + "; ".join(copies)}
    except OSError as error:
        accepted, reason = confirm_operation(
            payload, "Перезапись без резервной копии: " + str(error),
            paths=[os.path.abspath(p) for p in at_risk], command=cmd,
        )
        decision = ({"additionalContext": reason} if accepted else {
            "permissionDecision": "deny", "permissionDecisionReason": reason,
        })
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}}, ensure_ascii=False))
    return 0


def selftest():
    import contextlib
    import io
    from unittest.mock import patch

    target = "/fixture/untracked.md"
    cases = [
        ("python3 - <<'PY'\nfrom pathlib import Path\nprint(Path('" + target + "').read_text(), '=>')\nPY", False),
        ("python3 - <<'PY'\nprint('tee " + target + "')\nPY", False),
        ("cat > " + target + " <<'EOF'\nreplacement\nEOF", True),
        ("cat <<'EOF' > " + target + "\nreplacement\nEOF", True),
        ("printf replacement | tee " + target, True),
        ("printf addition | tee -a " + target, False),
        ("bash -s <<'EOF'\nprintf replacement | tee " + target + "\nEOF", True),
        ("sh <<'EOF'\ncat > " + target + " <<'TEXT'\nreplacement\nTEXT\nEOF", True),
        ("python3 - <<'PY'\ns = 'abc'\nopen('" + target + "', 'w').write(s[:a] + new + s[b:])\nPY", True),
    ]
    for command, blocked in cases:
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
        output = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(payload)), contextlib.redirect_stdout(output), \
             patch("os.path.isfile", side_effect=lambda p: p == target), \
             patch(__name__ + ".tracked_by_git", return_value=False), \
             patch(__name__ + ".preflight_backups"), \
             patch(__name__ + ".backup_before_rewrite", return_value="/fixture/backup.md"):
            main()
        assert bool(output.getvalue()) == blocked, command
        if blocked:
            assert "permissionDecision" not in json.loads(output.getvalue())["hookSpecificOutput"]
    print("self-test: OK (9 cases)")
    return 0


if __name__ == "__main__":
    sys.exit(selftest() if "--self-test" in sys.argv else main())

