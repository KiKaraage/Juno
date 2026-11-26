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

## Instrument the ticks without getting stuck

`tools/bench_scroll.py` is the working harness. It builds `JunoWindow`, counts rows and descendants in the active place's largest `Gtk.ListBox`, then oscillates the `ScrollView` adjustment between a band over the list and a band at the end of the range. Its pure helpers (percentile, band choice) live in the harness so the unit suite can test them.

Offscreen GTK has traps that each cost a run:

- `Gtk.WidgetPaintable.new(window).snapshot()` plus `snapshot.to_node()` returns **no node** when no frame has been presented. `adjustment.set_value()` invalidates the paintable, so each tick needs a bounded settle: a nested `GLib.MainLoop` released by `GLib.timeout_add(settle_ms, loop.quit)`. Do not use `while Gtk.events_pending(): Gtk.main_iteration()`, because each redraw queues another frame and the loop never exits.
- `Gtk.Widget.add_tick_callback()` never fires in this headless `dbus-run-session` setup. Do not build the harness around frame callbacks.
- Warm up with one render before sampling and only append a sample when `to_node()` produced a node. Report the successful `rendered` count, and label a run with partial renders `unmeasured`. One lucky full run is a single observation, not a baseline.
- `GSK_RENDERER=cairo` makes offscreen snapshots much more reliable in the Flatpak than the default `VulkanRenderer`. Use the same renderer on both sides and record the renderer name.
- A large live tree (the uncapped Inventory at roughly 8 000 descendant widgets) returns no render node on either renderer. Report its row and widget counts separately and name the timing unmeasured.
- Add a watchdog timeout that prints an `unmeasured` line and quits, so a stuck harness cannot silently consume a session.

## Run the same harness in the stock sandbox

Pipe it into the installed app; no `--filesystem` permission is needed:

```sh
cat tools/bench_scroll.py | flatpak run --command=python3 \
  --env=PYTHONPATH=/app/share/io.github.kikaraage.Juno \
  --env=JUNO_NO_REFRESH=1 --env=JUNO_WIDTH=500 --env=JUNO_HEIGHT=900 \
  --env=GSK_RENDERER=cairo --env=JUNO_PLACE=units \
  --env=JUNO_BENCH_LABEL=sandbox io.github.kikaraage.Juno -
```

For the local half, put the repo root on `PYTHONPATH`, not `src/`; see `screenshot-capture`. Isolate the private bus as shown there so the run cannot unmount the host document portal; see `document-portal-recovery`.

## Fix in this order

1. Cap visible rows and expose the real total plus a way to widen the window, rather than silently truncating.
2. Reuse rows on refresh and skip rebuilds when the snapshot is unchanged.
3. Build long lists lazily in idle batches.
4. Only then consider a cell-rendered table, checking runtime-44 API support first.

## The cap is page state, not model state

In Juno, keep a `dict[str, int]` of limits on the page instance, next to other session-only state such as collapsible open flags. Slice the items at that limit before calling `select_list`; the keyed `Gtk.ListBox` is reused, so widening reconciles new rows instead of rebuilding the well. Pair the honest `cap_note()` with a quiet `Show N more` button (`cap_footer()` and `widen_limit()` in `juno/widgets.py`). Grow the limit with a pure step function that clamps to the total, store it under the list's key, then call `JunoWindow.rerender()` from an idle so the clicked button is not destroyed inside its own signal handler. Heading counts must count the filtered records, not the raw snapshot, and the cap note counts the filtered total.

A cap is a structural fix, not a proven frame-time win. After capping, the scroll harness may finally render 12/12 ticks for the live tree, but if the padding band is still as fast or faster, do not claim a fade-mask saving. Report the row and widget drop and name the timing direction unconfirmed.

## Verify

Capture each supported width, confirm rows and counts are truthful, run lint/inspect/test, and write the before/after numbers down. See `lumaui-fix-verification-loop` for the capture mechanics.
