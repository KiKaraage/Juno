---
name: add-source-provider
description: Wire a new host data provider into Sources and Collector without breaking fake-runner tests or snapshot mode. Use when adding a systemd command, a cached provider, or any new SourceStatus to collect().
---

# A provider is a snapshot-wide change

**Trigger:** You add a provider and call it from `Collector.collect()`.

## The trap

A provider is not local to its own panel. Its `SourceStatus` joins `statuses`, so a fake runner that does not answer its command turns `mode` from `live` to `partial`. Count assertions shift because the command may share a binary with an existing provider: `boot_timestamps` uses `systemctl show` and raises the forced `systemctl` count by one. Providers keyed on `boot_id` must run after `MetricView.basic("BootID")`; calling them earlier raises `UnboundLocalError` in every collector test.

## Rules

- Extend `CollectFake` in the same change. Answer the direct command and the batched `sh -c` form if the provider uses one. Both shapes must parse into the same result.
- Add fake answers for new systemctl property reads and for `systemd-analyze` subcommands, including `--user` forms with a nonzero `default.target` fallback.
- Update `CountingFake` expectations in the same change. A count that moves by a number you did not predict means the provider reaches a binary other tests already count.
- Derive `boot_id` first, then call `boot_timestamps`, `systemd_analyze` and `systemd_security` with `force=force`. Pass their values to `_units()` and `_boots()` in the same slice.
- Put the new status in `statuses` only when the provider is a real source of data. A missing provider must leave the mode honest, not force `live`.
- Disk-cached providers need a `disk_cache=False` opt-out in `Sources.__init__` and must be constructed that way in tests. Otherwise fake runners read the host's real cache files.
- A batched provider needs a fallback to separate calls. The shell form may be unavailable in a sandbox or a fake runner.

## Verify

- `python3 -m unittest discover -s tests` with no cache pollution: clear `~/.cache/io.github.kikaraage.Juno/journal-boot-*.json` before the run.
- A new provider's fake answer produces `mode="live"` in `test_merge_into_snapshot`.
- `test_force_reaches_slow_providers` passes with the recalculated call counts.
- Rendering the affected place shows honest absence when the provider is unavailable, never fabricated rows or a healthy badge. See `source-status-honesty`.
