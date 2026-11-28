---
name: snapshot-cache-fallback
description: Show the last-good snapshot when no source is usable instead of demo data. Use when a refresh fails with no live sources, when the app starts with only cached data, or when a demo fixture appears as an automatic fallback.
---

# Stale real data beats demo data

**Trigger:** a refresh found no usable `source`, so the UI replaced populated panels with a `demo` `snapshot`. There was no on-disk last-good `snapshot` to read back, even though an export file existed.

## Lesson

- Separate the two caches. A `cache hit` is one slow provider reused in memory for 180 s. A `last-good snapshot` is the whole `snapshot` persisted on disk. A process restart loses the first but not the second.
- Keep the `fixture` behind explicit dev hooks such as `JUNO_FIXTURE` and `JUNO_NO_REFRESH=1`. Never load it as an automatic fallback.
- Define `usable()` once: a `snapshot` with at least one `ok` `SourceStatus` and a `mode` other than `demo`, `cached` or `unavailable`. Use it for both saving and loading so a labelled stale snapshot cannot overwrite the good copy.
- Persist the full, unredacted `snapshot` in Juno's XDG cache folder. Write through a temporary file and `os.replace`, throttle to 60 s and flush on close. Redaction belongs to export, not to a local cache.
- Apply the cached label only when showing the saved `snapshot`: set `mode="cached"`, set `SourceStatus.cached`, keep `sampled_at` and `taken` from the saved read, and append `SourceStatus` entries from the failed read so failure evidence survives. With no saved `snapshot`, show an `unavailable` `snapshot`, never invented zeros.
- Keep `mode` in `Snapshot.visible_equal()` fields so the UI notices the flip to a fallback. Check that header subtitles and the Sources tone map include the new modes.

## Verify

- A round trip saves and loads logs, cursor, boot ID and sample age; a demo, cached or unavailable snapshot is rejected; a missing, corrupt or wrong-schema file loads as `None`.
- `resolve()` returns the fresh result when usable, the labelled saved snapshot when the result fails, and the failed result when nothing was saved.
- Run `python3 -m unittest discover -s tests`, the SDK `lint`, `inspect` and `test` lanes, and rebuild the Flatpak after any UI change.

See `source-status-honesty` for the per-provider rule that decides whether a single `SourceStatus` may be `ok`.
