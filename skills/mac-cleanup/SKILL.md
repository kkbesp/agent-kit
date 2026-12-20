---
name: mac-cleanup
description: Frees disk space on this Mac without losing work. Cleans system and app caches with Mole (`mo`), developer caches (pnpm, npm, uv, pip, Go, Homebrew, Docker/Colima, Xcode), stale node_modules and build outputs in old projects, and finds large forgotten files. Always starts with a dry run, sizes and protected paths.
when_to_use: The owner asks to clean the computer, free space, clear project caches, or says the disk is full. Triggers - уборка, почисти мак, кэш, место на диске, освободи место, node_modules, docker занимает, мусор на компе.
---

# Mac cleanup

Cache is rebuilt and safe to delete. Data, credentials, project sources and anything the owner created are not.

## 1. Measure

```sh
df -h /
mo analyze --json ~ | jq '.'
du -sh ~/Library/Caches ~/Library/Developer ~/.cache ~/.npm ~/Library/pnpm ~/go/pkg 2>/dev/null
docker system df 2>/dev/null
```
Show a short table: location, size, what it is, safe to clean or not.

## 2. Caches

| What | Preview | Clean |
| --- | --- | --- |
| System and app caches, logs | `mo clean --dry-run` | `mo clean` (see the Trash check below) |
| pnpm store | `pnpm store path`, `du -sh` it | `pnpm store prune` |
| npm | `du -sh ~/.npm` | `npm cache clean --force` |
| uv, pip | `uv cache dir` | `uv cache prune` |
| Go | `go env GOCACHE GOMODCACHE` | `go clean -cache -testcache`; `-modcache` only on request (re-downloads everything) |
| Homebrew | `brew cleanup -n` | `brew cleanup --prune=all` |
| Docker, Colima | `docker system df -v` | `docker builder prune -f`, `docker image prune -f` (dangling only) |
| Xcode | `du -sh ~/Library/Developer/Xcode/DerivedData` | empty DerivedData; `xcrun simctl delete unavailable` |
| Codex and Claude session logs | `du -sh ~/.codex/sessions ~/.claude/projects` | only on request: this is history |

## 3. Old projects

List rebuildable directories in projects untouched for 30+ days:

```sh
fd -H -t d -d 6 '^(node_modules|\.next|dist|build|\.turbo|\.venv|target|\.pytest_cache|__pycache__)$' ~/Documents ~/Desktop \
  --changed-before 30d -x du -sh {} 2>/dev/null | sort -h | tail -40
```

Show the list with sizes and project names; delete only what the owner approved. Large files: `fd -t f -S +500M . ~ 2>/dev/null` is a report, never a deletion without approval.

## Never

- `rm -rf` with a variable or glob that was not printed first. Anything in `~/Library/Application Support`, Keychains, Mail, Photos, Messages, `.git`, `.env*`, `.local/`, databases and data folders. `docker system prune --volumes` or volume removal (databases live there). Time Machine snapshots. `sudo` scripts from the internet.
- `mo clean` before checking the Trash: Mole empties `~/.Trash` irreversibly (on 02.12.2026 it deleted folders the owner had just trashed). Check `rg -c '/\.Trash/' ~/.config/mole/clean-list.txt` after the dry run. A non-zero count means ask the owner first, or protect it with `mo clean --whitelist`.

## Report

`df -h /` before and after, what was cleaned and how much, what was skipped and why, candidates waiting for the owner's decision.
