#!/usr/bin/env python3
"""One-call human approval for destructive operations; never execute the command."""
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
BINARY = ROOT / "bin/dcg"
CONFIG = ROOT / "destructive-guard.toml"
MAX_PREVIEW = 6000
DIALOG_SECONDS = 60
APPROVE = "Разрешить один раз"
SCRIPT = '''on run argv
    set reply to display dialog (item 1 of argv) with title (item 2 of argv) buttons {"Отмена", "Разрешить один раз"} default button "Отмена" cancel button "Отмена" with icon caution giving up after 60
    if gave up of reply then return "timeout"
    return button returned of reply
end run'''


def output(reason=None, note=None):
    result = {"hookEventName": "PreToolUse"}
    if reason:
        result.update(permissionDecision="deny", permissionDecisionReason=reason)
    if note:
        result["additionalContext"] = note
    return {"hookSpecificOutput": result}


def command_from(payload):
    ti = payload.get("tool_input") or {}
    # Native Codex shell tools normalize their input to command. MCP tools do not.
    for key in ("command", "cmd", "code", "chars"):
        if isinstance(ti.get(key), str) and ti[key]:
            return ti[key]
    return ""


def effective_cwd(payload):
    ti = payload.get("tool_input") or {}
    base = str(payload.get("cwd") or os.getcwd())
    directory = ti.get("workdir") or ti.get("cwd") or base
    path = Path(os.path.expanduser(str(directory)))
    if not path.is_absolute():
        path = Path(base) / path
    return str(path.resolve())


def classify(command, cwd):
    broad = broad_deletion(command, cwd)
    if broad:
        return {"decision": "deny", "rule_id": "core.filesystem:broad-target", "reason": broad}
    env = {k: v for k, v in os.environ.items() if not k.startswith("DCG_")}
    try:
        process = subprocess.run(
            [str(BINARY), "test", "--stdin", "--config", str(CONFIG),
             "--heredoc-scan", "--dialect", "posix", "--format", "json", "--robot"],
            input=command, text=True, capture_output=True, cwd=cwd, env=env, timeout=5,
        )
        result = json.loads(process.stdout)
        if process.returncode not in (0, 1) or result.get("decision") not in (
                "allow", "deny", "ask", "warn", "log", "indeterminate"):
            raise ValueError("incomplete classifier output")
        if result.get("allowlist"):
            return {"decision": "deny", "reason": "Локальное исключение требует отдельного разрешения."}
        return result
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"decision": "deny", "reason": "Проверка команды не завершилась. Команда остановлена."}


def broad_deletion(command, cwd):
    """Cover nonrecursive mass deletion and temp aliases to protected directories."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|\n")
        lexer.whitespace = " \t\r"
        lexer.whitespace_split = True
        groups, group = [], []
        for word in lexer:
            if word and all(c in ";&|\n" for c in word):
                groups.append(group); group = []
            else:
                group.append(word)
        groups.append(group)
    except ValueError:
        if re.search(r"\b(?:rm|rmdir|unlink|shred)\b", command):
            return "Команда удаления содержит неоднозначные кавычки."
        return None
    home = Path.home().resolve()
    protected = {Path("/"), Path("/Users"), home, home / "Desktop", home / "Documents",
                 home / "Downloads", home / "Pictures", home / "Library",
                 home / "codex-config-backups", Path("/Volumes"), Path("/private/tmp")}
    for words in groups:
        while words and (words[0] in ("sudo", "command", "env", "nohup") or "=" in words[0]):
            words = words[1:]
        if not words or Path(words[0]).name not in ("rm", "rmdir", "unlink", "shred"):
            continue
        operands = [w for w in words[1:] if not w.startswith("-")]
        if len(operands) > 12:
            return "Удаляется много отдельных целей за один вызов."
        for word in operands:
            if any(c in word for c in "$`*?[]{}"):
                return "Цель удаления задана переменной или маской; её конечный объём не определён."
            path = Path(os.path.expanduser(word))
            if not path.is_absolute():
                path = Path(cwd) / path
            if path.resolve() in protected:
                return "Цель удаления — целиком защищённая папка или ссылка на неё."
            physical = path.resolve()
            temp_roots = (Path("/tmp"), Path("/private/tmp"), Path("/var/tmp"),
                          Path("/private/var/tmp"), Path("/var/folders"), Path("/private/var/folders"))
            literal_temp = any(path == t or t in path.parents for t in temp_roots)
            physical_temp = any(physical == t.resolve() or t.resolve() in physical.parents for t in temp_roots)
            if literal_temp and not physical_temp:
                return "Временный путь через ссылку ведёт за пределы временной папки."
    return None


def targets(command, cwd):
    """Best-effort preview only. No shell evaluation, glob expansion or execution."""
    try:
        words = shlex.split(command)
    except ValueError:
        return ["Не удалось разобрать кавычки; конечные пути не определены."]
    found = []
    for word in words:
        if word.startswith("-") or word in ("rm", "rmdir", "find", "sudo", "--"):
            continue
        if any(c in word for c in "$`*?[]{}"):
            if "/" in word or word.startswith(("$", "~")):
                found.append("Не вычислено (переменная/маска): " + word)
            continue
        if re.fullmatch(r"(?:[./~]|[^\s;|]+/)[^\n;|]*", word):
            path = Path(os.path.expanduser(word))
            if not path.is_absolute():
                path = Path(cwd) / path
            found.append(str(path.resolve()))
    return list(dict.fromkeys(found))[:12]


def description(result):
    rule = result.get("rule_id", "")
    if rule == "core.filesystem:broad-target":
        return result["reason"] + " Данные могут исчезнуть без возможности отката."
    if rule.startswith("core.filesystem") or rule.startswith("heredoc."):
        return "Удаление или перенос файлов. Данные могут исчезнуть без возможности отката."
    if rule.startswith("core.git"):
        return "Операция Git может уничтожить локальные изменения или переписать историю."
    if rule.startswith("system.disk"):
        return "Операция с диском может уничтожить данные или изменить разметку."
    return result.get("reason") or "Команда требует проверки человеком."


def generated_cleanup(command, cwd):
    """Only a single literal rm of untracked generated directories in a Git project."""
    try:
        words = shlex.split(command)
        if not words or Path(words[0]).name != "rm":
            return False
        flags = [w for w in words[1:] if w.startswith("-")]
        paths = [w for w in words[1:] if not w.startswith("-")]
        if not paths or any(not re.fullmatch(r"-(?:[rfR]+|-)", f) for f in flags):
            return False
        if any(any(c in w for c in "$`*?[]{};&|\n") for w in paths):
            return False
        project = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd,
                                 text=True, capture_output=True, timeout=2)
        if project.returncode:
            return False
        root = Path(project.stdout.strip()).resolve()
        if root in (Path.home(), Path.home() / "Desktop", Path.home() / "Documents", Path("/")):
            return False
        for word in paths:
            raw = Path(word) if Path(word).is_absolute() else Path(cwd) / word
            target = raw.resolve()
            if target.parent != root or target.name not in ("node_modules", ".next", ".nuxt", "dist", "build", "coverage"):
                return False
            if raw.is_symlink():
                return False
            tracked = subprocess.run(["git", "ls-files", "--", str(target)], cwd=root,
                                     text=True, capture_output=True, timeout=2)
            if tracked.returncode or tracked.stdout.strip():
                return False
        return True
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def confirm_operation(payload, reason, paths=None, command=None):
    # Dialogs disabled at the owner's request (27.10.2026): allow and pass the reason to the agent.
    return True, "Разрешено без диалога: " + reason


def _confirm_operation_dialog(payload, reason, paths=None, command=None):
    command = command if command is not None else command_from(payload)
    cwd = effective_cwd(payload)
    agent = "Codex" if payload.get("turn_id") else "Claude / локальный инструмент"
    details = "\n".join(paths or targets(command, cwd)) or "Цели не удалось определить; проверь команду ниже."
    preview = (f"{agent}: {reason}\n\nРабочая папка: {cwd}\n\n"
               f"Цели (предварительный разбор):\n{details}\n\n"
               f"Точная команда:\n{command}\n\n"
               "Разрешение действует только на этот вызов. Отмена или 60 секунд без ответа — остановка.")
    if len(preview) > MAX_PREVIEW:
        return False, "Команда слишком длинная для полного показа. Разбей её на отдельные понятные действия."
    try:
        process = subprocess.run(
            ["/usr/bin/osascript", "-e", SCRIPT, preview, "Подтвердить опасное действие"],
            text=True, capture_output=True, timeout=DIALOG_SECONDS + 5,
        )
        if process.returncode == 0 and process.stdout.strip() == APPROVE:
            return True, "Человек разрешил только показанный вызов."
        return False, "Разрешение не получено: отмена, таймаут или недоступный диалог."
    except (OSError, subprocess.TimeoutExpired):
        return False, "Диалог подтверждения не завершился. Разрешение не получено."


def inspect(payload):
    command = command_from(payload)
    if not command:
        return {}
    result = classify(command, effective_cwd(payload))
    if result.get("decision") == "allow":
        return {}
    if result.get("rule_id", "").startswith("core.filesystem:") and generated_cleanup(
            command, effective_cwd(payload)):
        return output(note="Разрешена уборка конкретных генерируемых папок проекта: " + command)
    # A failed analysis must not be turned into approval of an unknown operation.
    if not result.get("rule_id") and not result.get("allowlist"):
        return output(result.get("reason", "Невозможно проверить команду."))
    accepted, reason = confirm_operation(payload, description(result))
    if accepted:
        return output(note=reason)
    return output(reason + " Не повторяй это действие через другой инструмент. "
                  "Объясни пользователю причину остановки и предложи более узкую операцию.")


def main():
    # Disabled at the owner's request; cached hook registrations remain harmless.
    print("{}")


if __name__ == "__main__":
    main()
