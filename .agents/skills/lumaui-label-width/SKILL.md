---
name: lumaui-label-width
description: Diagnose GTK4/LumaUI labels that widen a clamp or break short text. Use when a scrolled page fills the window despite Adw.Clamp, cards are wider than intended, a short status splits like "o-"/"k", or a count truncates to "...".
---

# Size the label before resizing the container

**Trigger:** `Adw.Clamp(maximum_size=N)` is set but content still fills the window, or a short label splits or truncates in a tight row.

## Two causes of a clamp that does nothing

1. The clamp was replaced. `Gtk.ScrolledWindow.set_child(x)` replaces the current child. If the clamp was only passed to the constructor and a later render calls `scroll.set_child(content)`, the clamp is discarded. Keep a reference and fill the clamp instead.

```python
self.clamps[key] = Adw.Clamp(maximum_size=820, tightening_threshold=820)
scroll = ScrollView(self.clamps[key])
...
self.clamps[key].set_child(content)
```

Do not call `scroll.set_child(content)` after construction.

2. A child exceeds the cap with its minimum width. `Gtk.Label` requests its entire unbroken string as minimum width unless it can wrap or ellipsize. One long OS version in a `TwoColumnInset` doubles the damage because that grid measures `2 x min-width + gap`.

## One rule for long and short labels

Treat the value, not every label:

- Long content in a row: ellipsize and keep the full value reachable with a tooltip.
- Long values in a grid: pass `wrap=True`, which lowers the minimum width to the longest word.
- Short labels, counts and statuses: reserve width with `set_size_request(...)` and never ellipsize them. Ellipsizing `63x` turns it into `...` while the title takes the space that should have gone to the count.
- Short status text: never use `wrap=True`. `TypeLabel(..., wrap=True)` uses `Pango.WrapMode.WORD_CHAR` and splits a two-character `ok` into `o-` / `k`. Put a hint on its own line below a heading instead of appending it to a title and count row.

```python
if not wrap and len(str(value)) > 24:
    label.label.set_ellipsize(Pango.EllipsizeMode.END)
    label.label.set_tooltip_text(str(value))
```

Read the current `text()` helper and the row code before adding another ellipsize call. Long message labels and fixed-width short labels are usually already handled there.

## Why

`tightening_threshold == maximum_size` is valid: the threshold controls when side padding starts, not whether the cap applies. Do not set CSS `font-size` or `max-width` on a LumaUI type role; the break is Pango sizing inside our own label.

## Table rows with a wrapped Message column (`row-wrap`)

`table_rows`/`table_line` live in `juno/widgets.py`. A column role of `row-wrap` signals that the cell must take multiple lines. The fix:

- The wrapper `TypeLabel` gets `hexpand=True`, `halign=FILL`, `wrap=True`, `wrap_mode=WORD_CHAR`, `single_line_mode=False`, `lines=-1`, `max_width_chars=0`, `width_chars=0`, `ellipsize=NONE`, `xalign=0`, and a tooltip with the full text. Its parent box also gets `hexpand`.
- The `row-wrap` cell uses `-1` for its size request (or no fixed min) so Pango can reflow inside the island. A `set_size_request(120, -1)` on the Message column pins the row to that minimum and prevents wrapping — that was the regression in `Occurrences in this window`.
- Ordinary `row-title` cells still ellipsize with a tooltip.
- `table_rows` box itself gets `hexpand=True` so the island's clamp measures the wrapped height correctly.

Occurrence tables use this: Logs Analysis detail `juno/pages/logs.py: _occurrence_columns()` returns Time/Level/Unit=`row-title`, Message=`row-wrap`; Events detail `juno/pages/events.py: _occurrences()` does Time=`caption`, Message=`row-wrap`. Both widen via `cap_footer(widen_limit(...))` with a centred Show more button, never a `Showing N of M` note.

## Verify

After the window is mapped, compare scroll, clamp and content widths, or capture at two window widths with a detail page open. Short counts must stay readable and long values must not widen the card. For occurrence tables, capture `JUNO_PLACE=logs JUNO_SELECT=SERVICE_STOP` and assert the Message cell has `layout.get_line_count() > 1` and no `...` truncation, and that the bottom action bar has no Pattern/Unit chip on just opening the detail.
