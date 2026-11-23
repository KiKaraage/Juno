---
name: process-kill-safe-match
description: Avoid killing the invoking shell when cleaning up stale local app processes with pkill -f. Use when a cleanup command exits 143 unexpectedly or a compound shell command dies before its work.
---

# `pkill -f` matches the shell that typed it

**Trigger:** A cleanup command such as `pkill -f "python3 -m juno"` returns exit 143 and the rest of the compound command never runs.

`pkill -f` matches against the full command line of every process. The shell running `pkill -f "python3 -m juno"` has that exact string in its own command line, so it signals itself and its parent before the next command runs.

Resolve PIDs first and signal only those:

```sh
pids=$(pgrep -f '^python3 -m juno' || true)
[ -n "$pids" ] && kill $pids
```

The `^` anchor keeps the match on the Python process rather than a shell whose command merely mentions it. After cleanup, verify with `pgrep -af '^python3 -m juno'`. For screenshot runs, prefer the private-bus approach in `screenshot-capture` over killing any process, so a user's live window is never disturbed.
