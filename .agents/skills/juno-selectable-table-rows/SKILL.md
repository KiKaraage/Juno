---
name: juno-selectable-table-rows
description: Turn a selectable list row into aligned table columns in a LumaUI Inset well, keep its cells fresh on reconcile, and fit it at the phone tier. Use when replacing an item_row with a table, when table cells go stale after a refresh, or when table columns clip at narrow widths.
---

# Selectable rows that are also aligned tables

**Trigger:** A page's selectable rows need several numeric and text columns, the rendered cells stay stale after a refresh, or a table fits the desktop island but clips at 360 px.

Pair this with `juno-widget-logic-check`, which delegates the one-off `run` environment and offscreen snapshot rules to `juno-headless-gtk-harness`. The checks below assume that setup.

## Lesson

Build one cell line and use it twice. A static table (`juno/widgets.py:table_rows`) and a row inside `select_list()` must share the same builder, here `table_line()`. Otherwise header alignment and body alignment drift as soon as one changes.

Carry the typed record, not just its summary. `Item` has `title`, `subtitle`, `meta` and `status`; a table can show fields beyond those. Add the record as `Item.data` so `Item` equality changes when any shown field changes. Keyed row reconciliation only re-renders when `row.item != item`; without the payload, a changed numeric column keeps the old label because the summary text did not change.

The header is part of the cached `Gtk.ListBox`. `select_list(header=...)` creates it once, on first construction. When the tier flips, the window clears the keyed listing cache; a one-off harness must call `clear_list_cache()` too, or the wide header and wide cells survive into a phone render.

Drop low-value columns at the phone tier. Keep the identifying text column and the small numeric columns in the well; move timestamps or secondary fields into the details facts. Keep full values in a tooltip on the ellipsized cell so nothing is lost.

Do not invent rows for a fixture. When the model stores bounded references to records and a bundled snapshot has none, resolve occurrences from the same pure key the derive layer groups by, and show an honest empty state when there are no matching records. The fixture's aggregate count can be far larger than its sample of raw records.

## Verify

- Run the functional check with the `juno-widget-logic-check` harness: assert one header plus N keyed rows, and that every body row has identical `get_size_request()` widths.
- `TypeLabel` has no `get_width_request()`; use `cell.get_size_request()[0]`.
- For a `Gtk.ListBox`, walk direct children with `get_first_child()` / `get_next_sibling()`. `descendants()` returns cells too and breaks row counts.
- Re-render after setting the phone tier and clearing the listing cache, then assert the smaller column set.
- Capture 360, 500, 1024 and 1280 px with `JUNO_NO_REFRESH=1` and an 8 s delay. Use `JUNO_SELECT` with the exact item key for a detail capture. Review that columns line up and no value clips.
