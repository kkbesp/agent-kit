#!/usr/bin/env python3
"""PreToolUse-хук на Bash: `git commit` не уносит в репозиторий одного клиента названия других.

Коллеги из одного проекта не должны узнать из правил агентов, уроков и коммитов, какие ещё проекты ведёт владелец
(13.12.2026: в репозитории одного клиента нашлось 322 строки про другие проекты). Список клиентов — ~/.config/clients.txt,
вне всех репозиториев. Проверяются добавленные строки индекса (с `-a` — и неиндексированные правки) и текст `-m`.

Второе правило про то же — что уходит из репозитория наружу: push, создание и слияние PR в любой записи дают запрос
владельцу (20.12.2026); обычный push — один раз за сессию, дальше серия прогонов CI идёт без вопроса (22.12.2026). Ask-правила `Bash(git push:*)` и `Bash(gh pr merge:*)` сверяют начало команды и
`git -C <папка> push` не видят, поэтому здесь ищем по всему тексту. Ложный запрос на упоминание в кавычках
дешевле пропущенного push.

Самопроверка: python3 hooks/client-names.py --self-test
"""
import json
import os
import re
import shlex
import subprocess
import tempfile
import sys

CLIENTS = os.path.expanduser("~/.config/clients.txt")
LETTER = r"[^\W\d_]"
ARG = r"""(?:"[^"]*"|'[^']*'|\\.|[^\s;&|"'\\])+"""  # одно слово шелла: кавычки, `\ ` и их склейка
SP = r"(?:\s|\\\n)+"  # пробелы и перенос строки через `\`
# `push` — первое слово после git и его общих опций: `git stash push` и `git commit -m push` не подходят.
PUSH_RE = (
    rf"\bgit(?:{SP}(?:-[Cc]|--git-dir|--work-tree|--namespace|--config-env|--attr-source|--super-prefix){SP}{ARG}"
    rf"|{SP}-[\w-]+(?:={ARG})?)*{SP}push\b"
)
PR_RE = r"\bgh\s+pr\b[^;&|\n]*?\b(?:merge|create)\b|\bgh\s+api\b[^;&|]*?(?:/merge|mergePullRequest|AutoMerge)"
PUSH = re.compile(PUSH_RE)
PR = re.compile(PR_RE)
OUTWARD = re.compile(PUSH_RE + "|" + PR_RE)
# Перезапись истории на сервере — вопрос каждый раз: -f, --force*, +ветка, --delete, --mirror.
FORCE = re.compile(r"\s(?:-f\b|-[a-zA-Z]*f[a-zA-Z]*\b|--force|--delete\b|-d\b|--mirror\b|\+[^\s:]*:?)")
ASK = "Push, создание или слияние PR уходит наружу — по правилам владельца только по его прямому поручению."


def plain_push(command):
    """Обычный push без перезаписи истории и без PR в той же команде."""
    return bool(PUSH.search(command)) and not PR.search(command) and not FORCE.search(command[PUSH.search(command).end():])


def mark(session):
    """Отметка «push в этой сессии владелец уже разрешил»: после неё серия прогонов CI идёт без вопросов (22.12.2026)."""
    return os.path.join(tempfile.gettempdir(), "agent-kit-push", re.sub(r"[^\w-]", "_", session))


def load(path=CLIENTS):
    """[(признаки, regex)] из файла; нет файла — пусто."""
    entries = []
    if not os.path.exists(path):
        return entries
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        keys, names = line.split(":", 1)
        pattern = re.compile(rf"(?<!{LETTER})(?:{names.strip()})(?!{LETTER})", re.IGNORECASE)
        entries.append((keys.split(), pattern))
    return entries


def foreign(entries, where):
    """Регулярки чужих клиентов для репозитория по его origin и пути; свой клиент не проверяется."""
    own = [i for i, (keys, _) in enumerate(entries) if any(k in where for k in keys)]
    return [p for i, (_, p) in enumerate(entries) if i not in own]


def hits(patterns, lines):
    found = []
    for where, text in lines:
        for p in patterns:
            m = p.search(text)
            if m:
                found.append(f"{where}: «{m.group(0)}» — {text.strip()[:100]}")
                break
    return found


def added_lines(repo, unstaged):
    """[(файл:строка, текст)] добавленных строк индекса (и рабочего дерева при `-a`)."""
    out = []
    for args in [["diff", "--cached"]] + ([["diff"]] if unstaged else []):
        diff = subprocess.run(["git", "-C", repo, *args, "-U0", "--no-color"], capture_output=True, text=True).stdout
        file, num = "?", 0
        for line in diff.splitlines():
            if line.startswith("+++ "):
                file = line[6:] if line.startswith("+++ b/") else line[4:]
            elif line.startswith("@@"):
                start = re.search(r"\+(\d+)", line)
                num = int(start.group(1)) if start else 0
            elif line.startswith("+"):
                out.append((f"{file}:{num}", line[1:]))
                num += 1
    return out


def check(command, cwd):
    if not re.search(r"\bgit\b[^|;&]*\bcommit\b", command):
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    repo = cwd
    if "-C" in words and words.index("-C") + 1 < len(words):
        repo = os.path.join(cwd, words[words.index("-C") + 1])
    root = subprocess.run(["git", "-C", repo, "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    if not root:
        return None
    origin = subprocess.run(["git", "-C", root, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    patterns = foreign(load(), f"{origin} {root}")
    if not patterns:
        return None
    unstaged = any(w in ("-a", "--all") or re.fullmatch(r"-[a-zA-Z]*a[a-zA-Z]*", w) for w in words)
    message = [("сообщение коммита", words[i + 1]) for i, w in enumerate(words[:-1]) if w in ("-m", "--message") or re.fullmatch(r"-[a-zA-Z]*m", w)]
    found = hits(patterns, added_lines(root, unstaged) + message)
    if not found:
        return None
    return (
        "В коммите названия других клиентов владельца — коллеги этого проекта их увидят. Замени на обезличенное "
        "(«прошлый проект», «урок N») или убери:\n" + "\n".join(found[:12]) + (f"\n…ещё {len(found) - 12}" if len(found) > 12 else "")
    )


def self_test():
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write("acme-shop /acme: акме[а-яё]*\nglobex-wash: глобекс[а-яё]*|globex[\\w-]*\nme/sokol: сокол\n")
    entries = load(f.name)
    pats = foreign(entries, "https://github.com/acme-shop/acme.git /x/acme")
    assert len(pats) == 2, pats
    assert hits(pats, [("a", "как в Глобексе 06.12")]), "чужой клиент ловится"
    assert hits(pats, [("a", "урок Сокол 17.11")]), "короткое имя ловится"
    assert not hits(pats, [("a", "соколиная охота"), ("a", "Акме 72")]), "часть слова и своё имя — не ловятся"
    assert not foreign(entries, "x")[0].search("соколиная")
    for command in (
        "git push", "git -C ../repo push origin main", 'cd x && git -C "/a b/repo" push', "git -c push.default=current push",
        "git --git-dir=/r/.git --no-pager push -f", "bash -c 'git push'", "/usr/bin/git push", "gh pr merge 12 --squash",
        "git -C /a\\ b/repo push", 'git -C "$HOME"/"a b"/repo push', "git -C repo \\\n  push origin main", "jj git push",
        "gh pr -R o/r merge 12", "gh pr create --fill", "gh api repos/o/r/pulls/12/merge -X PUT", "gh api graphql -f query='mutation {\n mergePullRequest(input: {}) }'",
    ):
        assert OUTWARD.search(command), command
    for command in (
        "git status", "git -C repo status", "git stash push -m wip", "git -C repo stash push", 'git commit -m "push fix"',
        "git log --grep push", "gh pr view 12 --json mergeable", "gh pr list --search is:merged", "gh api repos/o/r/pulls/12 --jq .merged",
    ):
        assert not OUTWARD.search(command), command
    for command in ("git push", "git -C repo push origin main", "git push -u origin fix"):
        assert plain_push(command), command
    for command in ("git push -f", "git push --force-with-lease", "git push origin +main", "git push origin --delete x",
                    "git -C r push --mirror", "git push && gh pr create --fill", "gh pr merge 1", "git status"):
        assert not plain_push(command), command
    print("ok")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
        sys.exit(0)
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            sys.exit(0)
        command = str(data.get("tool_input", {}).get("command", ""))
        session = str(data.get("session_id") or "default")
        if data.get("hook_event_name") == "PostToolUse":
            if plain_push(command):
                os.makedirs(os.path.dirname(mark(session)), exist_ok=True)
                open(mark(session), "w").close()
            sys.exit(0)
        reason = check(command, data.get("cwd") or os.getcwd())
        asks = OUTWARD.search(command) and not (plain_push(command) and os.path.exists(mark(session)))
        decision = "deny" if reason else "ask" if asks else None
        if decision:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason or ASK}}, ensure_ascii=False))
    except Exception as error:  # сбой хука работу не останавливает
        print(f"client-names: {error}", file=sys.stderr)
