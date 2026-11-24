---
name: gtk-overlay-scroll-invalid-rect
description: Diagnose and mitigate pixman_region32_init_rect "Invalid rectangle passed" warnings when GTK re-renders content inside an overlay scrollbar. Use when a LumaUI ScrollView logs pixman BUG lines after a query change, selection, or section toggle.
---

# Overlay scrollbars can feed an invalid rectangle to pixman

**Trigger:** the terminal shows this after a re-render, with no traceback and no visible rendering defect:

```
*** BUG ***
In pixman_region32_init_rect: Invalid rectangle passed
Set a breakpoint on '_pixman_log_error' to debug
```

In Juno, changing Range or Boot on a log place, or expanding the Units inactive section, produced a pair of warnings per render. The scroll view had a visible vertical overlay scrollbar at the time.

## Separate the symptom from the trigger

Do not read this as a data or layout defect in Juno's snapshot. Interpose the exported function to capture the bad rectangle:

```c
void pixman_region32_init_rect(void *r, int x, int y,
                               unsigned int w, unsigned int h)
```

A compiled `LD_PRELOAD` shim that logs suspicious calls and prints `backtrace_symbols_fd` is enough. The observed call was `x=7 y=7 w=4294967286 h=523`, i.e. width `-10`, reached through `cairo_region_union_rectangle` and GSK render-node bounds code. The same warning appeared with `GSK_RENDERER=cairo`, `gl` and `ngl`, so it is not one renderer's clip path.

## Bisect before changing rendering code

A tight driver can present `JunoApp`, drive places and actions with `GLib.timeout_add`, and mark each step on stderr. Correlate each warning with the nearest step marker. Then no-op one render sub-step at a time:

- No-op `_sidebar`, `_details`, `_bar` and `_tune_margins`: no effect.
- No-op `clamp.set_child`: warnings gone, so the content swap is load bearing.
- Vertical scrollbar policy `NEVER`, or overlay scrolling off: warnings gone.
- Scrollbar CSS overrides on margins, min size and transitions: no effect.
- Plain `Gtk.ScrolledWindow` instead of the kit's `ScrollView`: still warns, so the kit subclass's snapshot is not the cause.
- Replacing the page with a plain box of labels: no warnings; a `Gtk.ListBox` inside an `Inset` is what produces the bad geometry.

Caching the `Inset` well together with the keyed `Gtk.ListBox` in `select_list` removed the log-place warnings but left Units intermittent. The robust mitigation was to reserve a scrollbar gutter.

## Mitigation in Juno

`LumaUI.ScrollView` forces overlay scrolling on in its own `set_overlay_scrolling` override. Call the base class for Juno's content scroll views in `window.py::_build_shell`:

```python
Gtk.ScrolledWindow.set_overlay_scrolling(scroll, False)
```

This reserves a thin scrollbar gutter instead of the floating overlay bar. At 360 and 500 px the captured layout is unchanged where no scrollbar is visible. Four consecutive full-action driver runs then reported zero warnings.

## Verification loop

Drive the real app without harness-only size requests:

- Load the bundled fixture with `JUNO_NO_REFRESH=1`.
- Visit each place, select and deselect the first item, expand and collapse collapsible headers, cycle Range presets and set and clear Boot on both log places.
- Capture stderr and assert on the exact `Invalid rectangle` line, not on "did not crash".
- Run the loop several times; a single green run proves little for a frame-timing bug.

Keep the loop in `/tmp/opencode/juno-pixman/`. It is an ephemeral debug harness, not a test suite file.
