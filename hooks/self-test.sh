#!/bin/sh
set -eu

hook_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)

cd "$hook_dir/.."  # самопроверки зовут друг друга по пути hooks/…
run() {
  printf '%-28s ' "$(basename "$1")"
  shift
  "$@"
  printf 'OK\n'
}

run client-names.py python3 "$hook_dir/client-names.py" --self-test
run ci-offload.py python3 "$hook_dir/ci-offload.py" --self-test
run firecrawl-budget.py python3 "$hook_dir/firecrawl-budget.py" --self-test
run sharp-tools.py python3 "$hook_dir/sharp-tools.py" --self-test
run no-blind-rewrite.py python3 "$hook_dir/no-blind-rewrite.py" --self-test

run toolbox-brief.sh bash "$hook_dir/toolbox-brief.sh" --self-test
