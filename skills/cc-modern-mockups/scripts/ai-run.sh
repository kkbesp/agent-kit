#!/bin/zsh
# Запуск ExtendScript-файла в Adobe Illustrator.
#   AI_TIMEOUT=1800 ai-run.sh <файл.jsx> [аргументы…]
# Аргументы приходят в скрипт коллекцией `arguments` (читать только существующие индексы).
# Запускать вне sandbox: osascript управляет приложением владельца.
set -euo pipefail
jsx="${1:A}"; shift
[[ -f "$jsx" ]] || { print -u2 "нет файла: $jsx"; exit 2; }
osascript - "${AI_TIMEOUT:-1800}" "$jsx" "$@" <<'OSA'
on run argv
  set lim to (item 1 of argv) as integer
  set jsxFile to (POSIX file (item 2 of argv)) as alias
  set jsArgs to {}
  if (count of argv) > 2 then set jsArgs to items 3 thru -1 of argv
  with timeout of lim seconds
    tell application "Adobe Illustrator"
      set r to do javascript jsxFile with arguments jsArgs
    end tell
  end timeout
  return r
end run
OSA
