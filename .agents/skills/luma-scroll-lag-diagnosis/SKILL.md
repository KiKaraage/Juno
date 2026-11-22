---
name: luma-scroll-lag-diagnosis
description: Diagnose scrolling that stutters over a list or table but is smooth over the same page's empty padding. Use when an Inventory or log table scrolls worse than the surrounding content area.
---

# Scrolling over a widget tree is not scrolling over padding

**Trigger:** dragging inside a table or list feels laggy, while dragging over the page's side padding at the same scroll position is smooth.

## Lesson

Separate three costs before changing layout code:

1. **Widget count.** `select_list` builds one `Gtk.ListBoxRow` with about six child widgets per item and no virtualization. An uncapped inventory with hundreds of rows allocates and snapshots all of them. Check the row cap and whether cell renderers are used; a plain `Gtk.ListBox` of widget rows is not a table.
2. **Full-viewport repaint.** LumaUI `ScrollView` applies an alpha-mask top fade on every `value-changed`, so each scroll tick re-snapshots the whole viewport, not just the moved rows. A larger widget tree makes that mask cost more.
3. **Refresh work during scroll.** Verify whether a poll lands at the same time. A generation-guarded refresh that reconciles every row competes with scroll frames.

Side padding is static margin with no children, which is why it is a useful control case. Do not add kinetic-scrolling workarounds until these three are separated.

## Measure honestly

- Count rows and total widgets in the list at a known snapshot size.
- Time a fixed number of scroll ticks over the table and over the padding with polling paused (`JUNO_NO_REFRESH=1` in Juno).
- Record the host, exact command, date and what was not measured. Frame timing without instrumentation stays unmeasured.

## Fix in this order

1. Cap visible rows and expose the real total plus a way to widen the window, rather than silently truncating.
2. Reuse rows on refresh and skip rebuilds when the snapshot is unchanged.
3. Build long lists lazily in idle batches.
4. Only then consider a cell-rendered table, checking runtime-44 API support first.

## Verify

Capture each supported width, confirm rows and counts are truthful, run lint/inspect/test, and write the before/after numbers down. See `lumaui-fix-verification-loop` for the capture mechanics.
