---
name: step-safe-boot-timing
description: Build boot timing from CLOCK_MONOTONIC sources and guard wall-clock stamps against NTP steps. Use when boot performance shows impossible durations, when adding systemd boot timing metrics, or when reading systemd-report timestamp families.
---

# Do not subtract two wall clocks that can straddle a sync

**Trigger:** A boot dashboard shows hours or days for "time to graphical", or you are adding boot timing from systemd-report `ActiveTimestamp` values.

## Lesson

- Per-unit `io.systemd.Manager.ActiveTimestamp` and `StateChangeTimestamp` are CLOCK_REALTIME only. They carry `event=enter` and record the clock that was in effect when the unit changed state. There is no per-unit monotonic sibling in systemd-report.
- Manager boot phases do expose both clocks with explicit suffixes: `io.systemd.Manager.FinishTimestamp.Monotonic`, `UserspaceTimestamp.Monotonic`, `GeneratorsStartTimestamp.Monotonic`, and their `.Realtime` twins. `KernelTimestamp` has only `.Realtime` because CLOCK_MONOTONIC is zero at kernel start. Prefer `FinishTimestamp.Monotonic` as the step-safe proxy for time to graphical. Older hosts may not export these, so keep a fallback.
- A bad RTC plus chronyd's initial step leaves early unit stamps on the old clock and later journal stamps on the new one. Taking the earliest journal timestamp as kernel start and subtracting a pre-step `graphical.target` stamp yields the step offset, not a duration; about 445 days in the observed case.
- Derive the boot window from snapshot time minus uptime (reuse the already collected `uptime_seconds`), allow a small slack, flag any stamp outside it as `clock_stepped`, and hide wall-clock duration when the step flag is set and no monotonic source exists. Drop stale unit activation times from the slowest list. Cap fallback durations at a sane maximum for imported snapshots that lack the flag.
- When a monotonic source exists, use it even if wall stamps are flagged and do not show a clock warning. The warning is only for the case where you have nothing better.
- Activation times are not durations. Label those cards with "at" or an equivalent phrase so a wall-clock reading cannot be mistaken for elapsed time.

## Pitfall

- systemd-report timestamps are microseconds. `timestamp_us()` in `juno/model.py` converts them to seconds. If the field keeps the raw `.Monotonic` value but the property divides by 1e6 again, the result is wrong by a factor of a million (23.5 s showed as 2.35e-05). Convert exactly once at the boundary and name the unit in the field or comment.
- Fixed epoch values in a fake runner become "future" or "past" relative to real `time.time()`. Test `_boots` directly with an explicit `taken` and `uptime_seconds` instead of asserting on a full `collect()` whose clock is the host clock.
- The monotonic manager metrics were added in 2026 systemd releases. A host without them must still show an honest fallback, not a fabricated number.

## Verify

- Stable clock: wall-clock stamps inside the boot window produce the expected seconds.
- Stepped clock: future-dated `graphical.target` sets `clock_stepped` and `time_to_graphical` becomes `None`.
- Stepped clock with `FinishTimestamp.Monotonic`: duration comes from the monotonic value and the wall step is ignored.
- Stale unit stamps are removed while fresh ones remain.
- Run `python3 -m unittest discover -s tests` and the `luma lint`, `luma inspect` (`errors: []`), `luma test` checks.
