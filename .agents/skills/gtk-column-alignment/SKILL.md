---
name: gtk-column-alignment
description: Build aligned GTK4 columns for leader tables and fact grids. Use when value columns drift between rows, a header does not line up with its cells, bars start at different x positions, xalign appears to do nothing, or max_width_chars truncates a label that should fit.
---

# Measure the columns, then constrain them

**Trigger:** a table-like row has a label, a bar and two numbers, but the numbers or the bar do not line up across rows; or a header sits above the well and its captions miss the cells below.

## The four traps

1. `Gtk.Widget.set_size_request(w, -1)` sets a **minimum**, not a natural width. A long `Gtk.Label` still requests its full text width, so GTK allocates more than `w`. Fix the natural request too: `label.label.set_max_width_chars(max(6, w // 9))` alongside the size request. The divisor is an approximation for the app's font, so verify with a screenshot.

2. `Gtk.Label.set_xalign(1.0)` does nothing when the label is allocated its natural width. The inner label must fill its `TypeLabel`: set `hexpand=True` on both the `TypeLabel` and its inner `label`, then set `xalign=1.0`.

3. `Gtk.Expansion` shares extra space in proportion to natural request. Two rows whose titles have different text lengths will start their bars at different x positions even when both titles have `hexpand=True`. Use measured fixed column widths and put the expanding spacer **after** the bar, not in the title.

4. A header outside the `Gtk.ListBox` gets a different allocation from rows inside `ListBoxRow`s, leaving a few pixels of offset. Add the header as the first, non-selectable row of the same list:

```python
head = Gtk.ListBoxRow(selectable=False, activatable=False)
head.juno_header = True
head.rank = -1
head.set_child(header_widget)
listing.prepend(head)
```

`_reconcile_listing` must skip rows without an `item` attribute, otherwise reconciliation removes the header.

## Measure instead of guessing character counts

`Gtk.Label(label=text).get_layout().get_pixel_size()` works before the widget is mapped. Use one cached label to measure each cell, take the maximum per column, and add a small padding constant:

```python
_MEASURE_LABEL = Gtk.Label()

def text_width(value):
    _MEASURE_LABEL.set_label(str(value))
    return _MEASURE_LABEL.get_layout().get_pixel_size()[0] + 8
```

Pass the same `(title, value, peak)` width tuple to every row and to the header. This gives a fixed column that adapts to the longest text in that table, which is what a leaderboard needs.

## Narrow widths

At the phone tier, a single line cannot hold a long process name, a bar and two numbers. Make the row two lines: full-width title on line one, bar and numbers on line two. Keep the header in the same list, with the same value-column widths, so its captions still align with line two.

## Verify

- Force allocation with a small offscreen `Gtk.Window` and print each label's `get_allocation()`; header and row labels must have identical x and width.
- Capture at 360, 500 and 1180 px. Watch for clipped values at the window edge, not just ellipsized titles.
- Check that the full value is still reachable through a tooltip or the details pane.
