---
name: juno-keyed-listings
description: Keep a Juno keyed select_list well parented and rebuilt when the narrow state changes. Use when a table section vanishes after a refresh or place change, GTK logs a gtk_box_append parent assertion with no Python traceback, or rows keep wide columns after a resize.
---

# One cache, two failure modes

**Trigger:** A `select_list` table disappears after a data refresh, Range or Boot change, or place switch, with `gtk_box_append: assertion 'gtk_widget_get_parent (child) == NULL' failed` on stderr and no Python exception. Or a page looks correct in a capture with a pinned `JUNO_WIDTH` but clips on a manual run, with table columns staying at their wide widths after the tier flips.

## The cache

`select_list()` in `juno/widgets.py` caches per key: the keyed `Gtk.ListBox` in `_LISTINGS` and its `Inset` well in `_LIST_WELLS`. `_render()` builds a fresh content tree and swaps it into the clamp with `set_child()`. The old tree is discarded, but the cached widgets survive. Reconciliation reuses rows by `(kind, key)`, and the `render` callback only builds new rows, so surviving rows keep the column widths they were built with.

## A reused widget has only one parent

When a place renders a second time with the same key, `current is listing` takes the branch that skips reparenting. The well is still parented to the old content. The caller appends the same well into the new section, GTK refuses because the child already has a parent, and the new island silently has no list well. The rows still exist, just in a tree nobody shows.

A place change renders twice: `_go_place()` calls `_render()`, and `trail.start()` emits a change that `_trail_changed()` handles with another `_render()`. This is why the symptom appears without an explicit refresh. A data refresh with a changed snapshot reaches the same second render through `_apply()`.

Detach the cached well before returning it:

```python
parent = well.get_parent()
if parent is not None and hasattr(parent, "remove"):
    parent.remove(well)
```

`hasattr` matters because some LumaUI parts wrap children through `Adw.Bin` rather than a plain `Gtk.Box`.

## Clear the cache when the narrow state changes

Compare against the narrow state the rows were **built** with, not a value recomputed inside the render. `content_width` already reads the new allocation by the time the tier-changed render runs, so comparing it start-of-render against end-of-render sees no change.

```python
narrow = self.content_narrow
if narrow != getattr(self, "_rendered_narrow", None):
    clear_list_cache()
    self._rendered_narrow = narrow
```

Put this in the window's `_render()` after `_drawn_tier` is recomputed and before pages render. It covers a window resize or a sidebar toggle changing the content budget. `clear_list_cache()` drops all keyed listings, including full-table subpages; they rebuild on the next render with no row selected, because `select_list()` clears GTK row selection instead of restoring a detail subject.

## Verify with parentage, not row counts

Use the environment and `JunoWindow` construction from `juno-headless-gtk-harness`, with the functional-check pattern from `juno-widget-logic-check`. For each place with a keyed list:

- Record the well from `_LIST_WELLS` for that place's key.
- Render the place, then force a second render with a changed collect (`_apply(replace(snapshot, ...))`).
- Assert `any(node is well for node in descendants(window.clamps[place].get_child()))`, and that `listing.get_parent()` is the well.
- Capture stderr and assert there is no `gtk_box_append` CRITICAL. A green run without checking parentage can pass while the table is missing.

Run without `JUNO_WIDTH`: create the window, present it, then resize to 360 px. Before the cache clear the scrolled content measures about 743 px minimum; after it measures about 372 px and fits the island. A screenshot taken with `JUNO_WIDTH=360` will not reproduce the clip, because the first paint is already narrow. Re-run the detail-page functional check: after Back the trail is clear and no item row is selected, even though the cache was cleared.

Keep the harness in a temporary folder; it is an ephemeral functional check, not a unit-suite file. This skill covers a real missing widget and stale geometry. The pixman warning in `gtk-overlay-scroll-invalid-rect` is a separate symptom with no visible defect; do not conflate the two just because both fire during a re-render.
