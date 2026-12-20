#!/bin/sh
# Уведомление macOS о том, что Claude Code ждёт владельца или закончил; на других системах молчит.
# usage: notify.sh <текст> [звук]
command -v osascript >/dev/null 2>&1 || exit 0
if [ -n "${2:-}" ]; then
  osascript -e "display notification \"$1\" with title \"Claude Code\" sound name \"$2\"" >/dev/null 2>&1 || true
else
  osascript -e "display notification \"$1\" with title \"Claude Code\"" >/dev/null 2>&1 || true
fi
