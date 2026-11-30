---
name: source-status-honesty
description: Keep provider statuses truthful when a command exits zero but returns no data. Use when a source says Live or ok with zero records, when adding a provider, or when an empty panel shows a healthy badge.
---

# Exit zero is not data

**Trigger:** the Sources place showed `journalctl / Live / ok` while the panel held no records. `_status()` treated return code 0 as proof of a live source.

## Lesson

- A `SourceStatus` is live only when the command succeeds and yields usable rows or bytes. Keep `count`, `sampled` and `bytes_read` as measured values.
- Separate "no data source at all" from "no rows in this window". For journal reads, a full read with zero parsed lines and no cursor means no journal. An incremental read with no new lines is normal and must stay `ok`.
- Put the reason in `SourceStatus.detail` with the right noun (`records`, `apps`, `cgroup objects`) and set `mode="unavailable"`, not `"live"`.
- Keep the rule in the provider, next to the read, with a fake-runner test for both the empty-full-read and empty-incremental cases.
- This skill judges one provider. For the whole-snapshot fallback when every provider fails, see `snapshot-cache-fallback`.

## Verify

- A fake runner returning `(0, "", "")` makes a full journal read unavailable with a "no journal entries" detail.
- The same runner with a valid cursor keeps the status `ok`.
- Capture the Sources place with no helper and no live sources. No provider shows `Live` unless it actually returned data.

## A new provider changes the whole snapshot

- Adding a status to `Collector.statuses` makes every collect depend on that provider. A fake runner that does not answer its command turns a previously `live` snapshot into `partial`, so extend `CollectFake` in the same change that wires the provider.
- Call-count assertions move too. `boot_timestamps` uses `systemctl show` and raises the forced `systemctl` count by one; a batched `systemd_analyze` adds an `sh` call. Update `CountingFake` expectations together with the provider.
- Derive `boot_id` from `MetricView.basic("BootID")` before any provider keyed on it. Calling `boot_timestamps(boot_id=boot_id)` above that line raises `UnboundLocalError` in every collector test.
- A disk-cached provider needs a load and save opt-out for tests. Fake runners otherwise read the host's real cache files and report thousands of unrelated records. See `add-source-provider`.

