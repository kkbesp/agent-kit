---
name: server-ops
description: Diagnoses and safely changes Linux servers and VPS over SSH — outages and alerts, systemd units, journald logs, Docker Compose deployments, nginx or Caddy and TLS, firewall, disk and memory pressure, backups, config changes with rollback. Use for any task on a remote, staging or production host. Triggers - сервер, VPS, прод, деплой, упал, не отвечает, место на диске.
---

# Server operations

Work as the on-call engineer who is paged if this breaks: observe first, change one thing, verify, keep a way back. Shell and SSH mechanics (quoting, waiting, BatchMode) are in `terminal-ops`.

## Before touching anything

1. Confirm the target: `ssh host 'hostname; whoami; uptime; head -2 /etc/os-release'`. Diagnosis is free; a production change needs the owner's explicit permission in this task.
2. Read state, do not guess it:
   ```sh
   systemctl --failed; df -h /; free -m
   journalctl -p warning --since '-1h' --no-pager | tail -50
   docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
   ss -ltnp
   ```
   One service: `systemctl status <unit> --no-pager -l`, `journalctl -u <unit> --since '-30min' --no-pager | tail -100`, `docker logs --since 30m --tail 200 <name>`.
3. Write the hypothesis and the evidence that would confirm it before acting (skill `systematic-debugging`).

## Changing safely

- Back up first: `cp -a file file.bak.$(date +%Y%m%d%H%M%S)`. Validate before reload: `nginx -t`, `caddy validate`, `sshd -t`, `docker compose config -q`, `systemd-analyze verify <unit>`.
- Reload rather than restart, one service at a time. Verify the user-facing path, not just the process: `curl -fsS -o /dev/null -w '%{http_code} %{time_total}\n' https://host/health`.
- Config lives in the repository and is deployed from there; a hand edit on the server is reverted or committed back the same day.
- Docker: pinned tags or digests, `restart: unless-stopped`, healthchecks, named volumes for data, `logging: max-size`; `docker compose up -d --wait` waits for health. `docker system prune -a --volumes` on a host with data destroys volumes: do not run it.
- systemd: `Restart=on-failure`, `User=` not root, secrets in `EnvironmentFile=` with mode 600, hardening (`NoNewPrivileges=yes`, `ProtectSystem=strict`, `PrivateTmp=yes`) where the service allows.
- Firewall: allow SSH before enabling (`ufw allow OpenSSH && ufw enable`). A change that may cut SSH needs a timed rollback (`at now + 5 min`) or provider console access first.
- Secrets never go on the command line, in shell history or in logs (skill `secrets-management`).

## Disk, memory

- Disk: `du -xh --max-depth=1 / 2>/dev/null | sort -h | tail`, `journalctl --disk-usage`, `docker system df`. Free space with targeted cleanup (`journalctl --vacuum-time=14d`, old images by tag) and fix the cause (rotation, retention).
- Memory: `ps aux --sort=-rss | head`, `dmesg -T | grep -i -E 'oom|killed process'`.

## Incidents

1. User-facing service down: restore first (roll back to the last good release, restart the failed unit), investigate after.
2. Find the first error in time order, not the loudest.
3. Fix the root cause in the repository, deploy the normal way, confirm the alert clears.
4. Add a short note to the project's existing ops document: symptom, cause, fix, prevention.

## Done means

The owner-visible check passes (HTTP status, bot answers, page loads), the change is in the repository, the rollback is known, and the report names commands and exit codes.
