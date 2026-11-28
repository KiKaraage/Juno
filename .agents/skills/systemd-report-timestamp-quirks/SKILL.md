---
name: systemd-report-timestamp-quirks
description: Read systemd-report timestamp metrics correctly. Use when a boot or unit duration looks impossible, a unit shows a zero enter stamp, a kernel start is decades off the snapshot, or a live ranking disagrees with systemd-analyze.
---

# Check each timestamp family against the live report

**Trigger:** A boot window, an activation span or a "slowest unit" ranking looks implausible, or an observed value disagrees with `systemd-analyze`.

## What the report actually contains

`/usr/lib/systemd/systemd-report generate --json=short` on a current Fedora host has:

- `io.systemd.Manager.ActiveTimestamp`, `StateChangeTimestamp` and `InactiveExitTimestamp`, each per unit. `ActiveTimestamp` carries `fields: {"event": "enter"}` or `{"event": "exit"}`. These are CLOCK_REALTIME microseconds.
- No per-unit monotonic sibling. `Query` them with a name containing `Monotonic` and the result is empty, not zero.
- No `FinishTimestamp.Monotonic`, and no `KernelTimestamp`, on this host. Treat manager phase metrics as optional and fall back.

Inspect before trusting a duration:

```sh
/usr/lib/systemd/systemd-report generate --json=short | python3 -c '
import json, sys
m = json.load(sys.stdin)["metrics"]
names = {x["name"] for x in m}
print(sorted(n for n in names if "Monotonic" in n or "Timestamp" in n))'
```

## The quirks that will fool you

- **Most units have two `ActiveTimestamp` rows.** Measured on one Fedora 44 host: 488 of 976 rows belong to a unit that has more than one, usually `enter` plus `exit`. Filter on `fields.get("event") == "enter"` and skip `0`, because a zero appears under both events (435 exit rows and 157 enter rows on that host). Writing the last row, or skipping only the `event: exit` row, silently keeps a zero.
- **A zero enter stamp is normal, not a parse failure.** A unit that never entered active, or whose state was reset, has `event: enter` with value `0`. Treat `0` as "no time", never as the epoch, or it becomes a timestamp in 1970 and poisons every span derived from it.
- **Boot start is the earliest journal record, not `KernelTimestamp`.** The kernel logs before the clock is set, so the earliest stamp can be an epoch-near value. Drop stamps at or below `MAX_BOOT_SECONDS` before taking the minimum (`model.boot_start()`).
- **`graphical` can still be 0.** A host that does not export a manager timestamp, or whose row is the zero exit, leaves `boot.graphical` at 0. Let the window check fail closed then. Do not substitute `FinishTimestamp.Monotonic` for a wall-clock finish: they answer different questions.
- **A cached snapshot can carry a boot start from months ago.** The saved boot keeps its own `kernel_start` while the rest of the report is current. A window check derived from `snapshot.taken` will then reject everything, correctly. Do not widen the window to make rows appear.
- **Per-unit spans start at the later of boot start and `InactiveExitTimestamp`.** Using boot start alone credits a lazily started service with the whole boot and makes it rank as the slowest. That is exactly the mistake that produced a list of units which started after graphical finish.

## Compare with the host

`systemd-analyze blame` shows activation durations per unit. Use it to sanity-check a ranking, and expect a difference: blame lists every unit that started, while a boot ranking keeps only units that entered active before graphical finish.

## Verify

Feed a captured report into `MetricView` and print the parsed values for two units, one boot-time and one lazy, as in `tests/test_collector.py`. Assert the lazy one lands in `latest_units` and not in `slowest_units`. See `lumaui-fix-verification-loop` for why a live check still needs a launch check.