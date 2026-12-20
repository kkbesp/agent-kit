---
name: repo-hygiene
description: Keeps a repository tidy before a commit or at the end of a task that created or moved files — stray files at the root, duplicate docs and reports, dead code, unused exports and dependencies, leftover legacy copies, naming drift, formatter and linter debt. Use also when the owner complains about clutter or missing structure. Triggers - мусор, хлам, порядок, структура папок, мёртвый код, прибери проект.
---

# Repository hygiene

A working feature with stray reports at the root and a commented-out old version is not done: the owner reads the file tree and the diff like a reviewer.

## Rules

- A new file goes next to its siblings by purpose, following the project's layout. No fitting place: propose one in the project's architecture doc instead of inventing a top-level folder.
- The root holds only top-level files: README, manifests, lockfiles, tool configs, license, `AGENTS.md`. Screenshots, logs, scratch scripts, notes and reports never live there.
- Temporary output goes to the ignored artifacts dir already in `.gitignore` (`.artifacts/`, `tmp/`) and is deleted at the end unless the owner needs it.
- One source of truth per topic: update the existing plan or doc instead of adding `PLAN-v2.md` or `REPORT-final.md`. Replaced code is deleted, not kept as `old_`, `_backup`, `v1/` or a commented block; git keeps history.
- Names follow the project's case and wording, one name per concept across files, routes, DB and UI.

## Find mess with tools, not by eye

Run from the project root what fits the stack; fix what is in the task's scope.

| Stack | Command | Finds |
| --- | --- | --- |
| any | `git status --porcelain --untracked-files=all` | files you created |
| any | `fd -H -t f -d 1` | files at the root |
| any | `fd -t f -e log -e bak -e orig -e tmp -e swp` | leftover junk |
| TS/JS | `pnpm dlx knip` | unused files, exports, dependencies |
| TS/JS | project `lint` / `typecheck` scripts | style and type debt |
| Python | `uv run --with vulture vulture . --min-confidence 80`; `ruff check --select F401,F841,ERA` | dead code, unused imports, commented-out code |
| Go | `go vet ./...`; `golangci-lint run`; `go mod tidy -diff` | unused code and modules |
| shell | `shellcheck <changed scripts>` | script bugs |
| docs | `rg -l '<topic>' --type md` | duplicate documents |

Outside the project, pin the tool version (`pnpm dlx tool@<version>`). A finding outside the task's scope goes to the existing backlog, not into this diff.

## Cleanup without breaking things

- Prove "unused" before deleting: `rg -n '<name>'` over code, configs, CI and docs, plus dynamic imports and string references; build and run the relevant tests after.
- Move with `git mv`, update every reference in the same change, run the typecheck.
- Delete only what you created in this task. Untracked files from the owner or another agent are not yours; a wider cleanup needs the owner's request and its own change, separate from feature work (skill `code-simplification` for code-level work).

## Done means

`git status` shows only files that belong to the task, each in the right place; linters and formatters pass on changed files; no TODO without an owner and a reason; no debug prints, test-only flags or secrets left.
