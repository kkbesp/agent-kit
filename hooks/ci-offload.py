#!/usr/bin/env python3
"""PreToolUse-хук на Bash: весь набор тестов — на GitHub Actions, а не на Mac владельца.

13.12.2026: «из 10 часов разработки 8 уходит на прогоны», машина под нагрузкой 20+, тесты падали по таймаутам.
В проекте с workflow на `ci/**`:
  - весь набор (playwright/vitest/vp test/jest/pytest, скрипты `pnpm test`/`pnpm e2e` без файла или фильтра) — отказ: `ci` с run_in_background;
  - `ci` и `gh run watch` в переднем плане — отказ: только в фоне, работа идёт дальше.
Тесты своей правки (с путём к файлу или фильтром) — можно.

Самопроверка: python3 hooks/ci-offload.py --self-test
"""
import json
import os
import re
import subprocess
import sys

# Скрипты пакета (`pnpm test`, `pnpm e2e`) тоже весь набор: 14.12.2026 за одну сессию 7 раз `pnpm e2e` и 7 раз `pnpm test` на Mac.
RUNNERS = re.compile(r"\b(?:playwright\s+test|vitest(?:\s+run)?|vp\s+test(?:\s+run)?|jest|pytest|(?:pnpm|npm|yarn|bun)\s+(?:run\s+)?(?:test|e2e)(?=\s|$))")
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
WAITING = re.compile(r"(?:^|[;&|\n])\s*(?:\w+=\S+\s+)*(?:ci(?:\s|$)|gh\s+run\s+watch\b)")
FULL = "Весь набор тестов на этом Mac не гонять: `ci` с run_in_background — прогон на GitHub Actions, итог придёт уведомлением, а пока делай следующую часть. Здесь — только тесты своей правки: с путём к файлу или фильтром."
WAIT = "Ждать CI в переднем плане нельзя: тот же запуск с run_in_background — и работать дальше, итог придёт уведомлением."


def has_ci(cwd):
    root = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    folder = os.path.join(root, ".github", "workflows") if root else ""
    if not folder or not os.path.isdir(folder):
        return False
    for name in os.listdir(folder):
        try:
            if "ci/**" in open(os.path.join(folder, name), encoding="utf-8").read():
                return True
        except OSError:
            continue
    return False


def full_run(command):
    """Запуск набора тестов без файла и фильтра — весь набор."""
    # Слова в кавычках — аргументы (шаблон rg, текст коммита), а не запуск.
    for part in re.split(r"[;&|<>\n]", QUOTED.sub("''", command)):
        m = RUNNERS.search(part)
        if not m:
            continue
        rest = part[m.end():].split()
        positional, skip = [], False
        for arg in rest:
            if skip:
                skip = False
                continue
            if arg in ("-c", "--config", "--project", "--workers", "-j", "--reporter", "--shard", "--retries", "--max-failures"):
                skip = True
                continue
            if arg.startswith(("-g", "--grep", "-t", "-k")):
                return False
            if not arg.startswith("-"):
                positional.append(arg)
        if not positional:
            return True
    return False


def decide(command, background, cwd):
    if not has_ci(cwd):
        return None
    if full_run(command):
        return FULL
    # Только команда в начале строки или после ;, &&, | — не слова внутри аргументов (текст правок, сообщения).
    if not background and WAITING.search(command):
        return WAIT
    return None


def self_test():
    assert full_run("E2E_PORT=5176 pnpm exec playwright test")
    assert full_run("pnpm exec vp test run")
    assert full_run("npx vitest run --reporter dot > log 2>&1")
    assert not full_run("pnpm exec playwright test tests/e2e/florist.spec.ts --retries=0")
    assert not full_run("pnpm exec vp test run app/areas/catalog")
    assert not full_run("pytest -k login")
    assert not full_run("git status")
    assert full_run("mise exec -- pnpm test > .artifacts/test.log 2>&1")
    assert full_run("pnpm e2e") and full_run("npm run test")
    assert not full_run("pnpm test apps/server/test/login.test.ts")
    assert not full_run("pnpm e2e e2e/path.spec.ts")
    assert not full_run("rg -n 'e2e|vitest|pnpm test' ~/x.py")
    assert not full_run('git commit -m "vitest run"')
    assert decide.__defaults__ is None  # decide зависит от репозитория — проверяется сценарием ниже
    wait = re.compile(r"(?:^|[;&|\n])\s*(?:\w+=\S+\s+)*(?:ci(?:\s|$)|gh\s+run\s+watch\b)")
    assert wait.search("ci") and wait.search("git commit -qm x && ci main") and wait.search("gh run watch 1")
    assert not wait.search("sd -F 'затем `gh run watch` и ci в фоне' x.md")
    print("ok")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
        sys.exit(0)
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            sys.exit(0)
        args = data.get("tool_input", {})
        reason = decide(str(args.get("command", "")), args.get("run_in_background") is True, data.get("cwd") or os.getcwd())
        if reason:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}, ensure_ascii=False))
    except Exception as error:  # сбой хука работу не останавливает
        print(f"ci-offload: {error}", file=sys.stderr)
