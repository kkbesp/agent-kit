#!/bin/bash
# SessionStart: показать уже существующие проектные инструменты без загрузки их кода.

set -uo pipefail
MAX_LINES=25

find_root() {
  local d="$1"
  [ -d "$d" ] || return 1
  d=$(cd "$d" 2>/dev/null && pwd) || return 1
  while [ "$d" != "/" ]; do
    if [ -d "$d/.git" ] || [ -d "$d/.codex" ] || [ -d "$d/.claude" ]; then
      printf '%s' "$d"
      return 0
    fi
    d=$(dirname "$d")
  done
  return 1
}

brief_for() {
  local root index total
  root=$(find_root "$1") || return 1
  index=""
  for candidate in "$root/.codex/toolbox/INDEX.md" "$root/.claude/toolbox/INDEX.md"; do
    [ -s "$candidate" ] && { index="$candidate"; break; }
  done
  [ -n "$index" ] || return 1

  echo "ГОТОВЫЕ ИНСТРУМЕНТЫ проекта — ${index#$root/}"
  head -n "$MAX_LINES" "$index"
  total=$(wc -l < "$index" | tr -d ' ')
  [ "$total" -le "$MAX_LINES" ] || echo "…ещё $(( total - MAX_LINES )) строк в ${index#$root/}"
}

if [ "${1:-}" = "--self-test" ]; then
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  mkdir -p "$tmp/.git" "$tmp/.codex/toolbox" "$tmp/sub"
  brief_for "$tmp" >/dev/null 2>&1 && { echo "FAIL: пустой toolbox"; exit 1; }
  printf '%s\n' '- `check.sh` — проверка' > "$tmp/.codex/toolbox/INDEX.md"
  brief_for "$tmp/sub" | grep -q check.sh || { echo "FAIL: индекс не найден"; exit 1; }
  echo "self-test: OK"
  exit 0
fi

input=$(cat 2>/dev/null || true)
dir=$(jq -r '.cwd // ""' <<<"${input:-\{\}}" 2>/dev/null)
[ -n "$dir" ] || dir="${CODEX_PROJECT_DIR:-$PWD}"
brief_for "$dir" || true
