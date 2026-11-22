---
name: verify-async-refresh-locally
description: Verify worker-thread + GLib.idle_add + generation-counter refresh with instrumented local runs: poll only while mapped, stale samples discarded, newest wins. Use for async data refreshes in GTK apps.
---

# Prove the refresh contract, not just that data appeared

**Trigger:** A refresh uses a worker thread, `GLib.idle_add` and a generation counter, and you are about to claim it works because a toast appeared.

## Lesson

Run a one-off instrumented script against the real window:

1. Patch the module-level poll constant before window construction, then wrap `window.refresh` with a call counter.
2. Map → wait → assert several polls happened; `unmap()` → wait → assert no more calls.
3. Generation guard: inject a fake collector whose first call sleeps and whose second returns immediately, set `_mapped = False` so the timer cannot interfere, call `refresh()` twice, and assert the final snapshot is the newer one.
4. Print concrete counts and PASS/FAIL; do not rely on a screenshot toast.

## Pitfall

The fake collector must accept the keyword the production call passes (`collect(previous=...)`). A wrong signature raises inside the `try/except` in `done()`, gets reported as a toast, and the check silently fails with the old snapshot, which happened once and looked like a broken generation guard.

## Verify

Expected result in this app: 3 polls in 3.5 s mapped, 0 after unmap, final snapshot from the second (newer) call.
