---
name: bounded-log-reads
description: Implement budgeted incremental log reads: validate cursors, widen a full read only inside the explicit window, deduplicate merges, and report sampling honestly. Use when adding row or byte budgets to log providers, fixing duplicate or missing rows on refresh, or exposing a read window.
---

# A budget wins over a correctness retry, and a gap must be labelled

**Trigger:** A log provider reads incrementally with a cursor and you are adding a read window, a byte budget or deduplication. Also use it when a refresh shows duplicate rows or stops showing newer records after a burst.

## Lesson

- Validate the cursor's shape before passing it to the command. Reject empty, whitespace-containing and control-character values. Shape checks do not prove the cursor belongs to this boot, so drop it when the boot ID changes.
- A bounded read that comes back completely full may have unseen records. Retry once with a wider limit, but cap the retry at a multiple of the **caller's window**, not a global maximum. A global cap silently turns a small default slice into a full read and removes the cost control you just added.
- If the widened read is still full, or the byte budget is hit, hold the cursor at the safe point and mark the result sampled. Do not advance past records you never parsed. An honest gap beats a fabricated complete count.
- Report `sampled` and `bytes_read` on the existing `SourceStatus`, and let the UI read them from that object. Do not build a second status system.
- Deduplicate at the merge with stable identity: cursor when present, otherwise boot, time, process, message and source file for file-sourced rows. Rebuild derived views from the deduplicated list so patterns and timeline obey the same rule.
- Filter retained history through the active window before merging. A window change should drop entries outside it, and an incremental read should not resurrect them.

## Pitfall

A fake runner that ignores the command's row-limit flag (`-n`) makes widening and budget logic look correct when it is not. Make the fake honour every flag that controls the budget, then assert the call count and the bytes returned. A cost comparison that reuses a previous snapshot after the cursor advanced measures an empty tail, not the window; take a fresh read for each window being compared.

## Verify

- Five overlapping reads of the same N rows leave N retained entries, not 5N.
- A burst larger than the window yields every entry once with a wide enough window, and carries a sampled label with the narrow one.
- An invalid cursor produces no cursor flag, keeps history, and leaves the stored cursor empty or at the safe point.
- A boot ID change drops the old cursor.
- Two reads with different windows report different retained counts and different byte counts.
