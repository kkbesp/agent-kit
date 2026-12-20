---
name: terminal-ops
description: Shell work that does not lose time on macOS (zsh, BSD tools) and Linux (bash, GNU) — long-running and background commands, dev servers, waiting on processes or CI, heredocs and quoting, Python one-offs that need packages, SSH, pagers and interactive prompts, macOS-vs-Linux differences, reading large output. Use before any non-trivial terminal work. Triggers - команда зависла, dev-сервер, долго ждёт, heredoc, ssh.
---

# Terminal operations

Most lost time comes from waiting wrongly, not from wrong commands: timeouts on waits, Python one-offs that fail on missing modules, SSH retried blindly after the same error.

## Long-running work

- A command that may take over ~25 s runs in the shell tool's background mode (Claude Code: `run_in_background`; Codex: `exec_command` with `yield_time_ms: 30000`, then poll the returned `session_id` with `write_stdin`). Wait for it by ID, not with `sleep` loops, and never start the same command again while the first is alive.
- A process that must live during the task (dev server, watcher, tunnel) also starts in the tool's own background mode: it dies with the session. A detached `tmux`/`nohup`/`&` process outlives the session and eats RAM for days, so use tmux only when the owner wants a server that survives, named `agent-<project>-<purpose>`:
  ```sh
  tmux new-session -d -s agent-myapp-web -c "$PWD" 'pnpm dev 2>&1 | tee .artifacts/dev.log'
  until curl -fsS -o /dev/null http://127.0.0.1:5173; do sleep 1; done
  ```
  Reuse a running server (`lsof -nP -iTCP:<port> -sTCP:LISTEN`, `tmux has-session -t <name>`) instead of starting a second. Stop what you started before the final answer; `tmux ls` and `pgrep -fl 'vite|next dev'` must show nothing of yours.
- Wait for a condition, not for time: `until <check>; do sleep 1; done` inside one call, or the tool's own wait (`gh run watch <id> --exit-status`, `docker compose up --wait`, `pg_isready`). Never `sleep 30; check` across tool calls.
- Before blaming the code, check the port: `lsof -nP -iTCP:<port> -sTCP:LISTEN`.

## Commands that work the first time

- Multi-line input goes through a quoted heredoc so nothing expands: `python3 - <<'PY' … PY`. Unquoted `<<EOF` only when you want expansion. For files, use the editor tool when you have one.
- Quote every variable and path (`"$file"`); paths contain spaces.
- zsh errors on a glob with no matches (`zsh: no matches found`) — that does not mean the file is absent. Quote globs passed to tools (`fd '*.ts'`, `rg -g '*.md'`) or use `fd` / `rg --files`.
- Scripts start with `set -euo pipefail`; run `shellcheck` on any you save; report the exit code of the step that matters.
- Never wait on a prompt: `GIT_PAGER=cat`, `git --no-pager`, `PAGER=cat`, `DEBIAN_FRONTEND=noninteractive`, `ssh -o BatchMode=yes`, `-y` only where safe. A command that asks for a password or confirmation is a stop: tell the owner.
- Search with `rg` (text) and `ast-grep` (syntax); check a file's size or outline before reading it, then read the needed lines. Unknown CLI: `--help` first.
- Limit output before reading it: `| head -50`, `rg -c`, `wc -l`, `--json | jq '<field>'`. Send long test and build output to a file and read the tail or search it; never print a whole log or lockfile.

## Python, Node, Go one-offs

- Python with packages: `uv run --with requests --with rich python - <<'PY' … PY`; never bare `python3` plus `import requests`, never `pip install` into the system. In a project: `uv run …`.
- Node: `node --input-type=module -e '…'`; project tools via `pnpm exec <tool>` or `pnpm dlx <tool>@<version>`.
- Go: `go run ./cmd/x`, `go test ./... -run Name -count=1`.

## macOS (BSD) vs Linux (GNU)

| Task | macOS | Linux |
| --- | --- | --- |
| in-place edit | `sd a b f`; inside a script `sed -i '' 's/a/b/' f` | `sd a b f`; inside a script `sed -i 's/a/b/' f` |
| file mtime | `stat -f %m f` | `stat -c %Y f` |
| date math | `date -v-1d +%F` | `date -d yesterday +%F` |
| real path | `realpath f` | `readlink -f f` |
| PCRE grep | `rg -P` | `grep -P` |
| ports | `lsof -nP -iTCP -sTCP:LISTEN` | `ss -ltnp` |
| services | `brew services`, `launchctl` | `systemctl`, `journalctl -u` |

A script meant for both writes POSIX or detects with `uname`.

## SSH

- `ssh -o BatchMode=yes -o ConnectTimeout=10 host 'command'`: quote the remote command once, in single quotes; longer than a line — `ssh host 'bash -s' <<'EOF' … EOF`.
- The same SSH error twice (key, `kex_exchange_identification`, timeout): stop and report the exact error. Retrying does not help and trips fail2ban.
- Anything beyond a single command on a server: skill `server-ops`.

## Reporting

Name the command, its exit code and the relevant output line. "Should work" without a run is not a result.
