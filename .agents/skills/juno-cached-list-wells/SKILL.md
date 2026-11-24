---
name: juno-cached-list-wells
description: Keep a cached GTK list well out of the discarded content tree when Juno re-renders a place. Use when a table section vanishes after a refresh or place change, or GTK logs a gtk_box_append parent assertion with no Python traceback.
---

# A reused GTK widget has only one parent

**Trigger:** a `select_list` table disappears after a data refresh, Range or Boot change, or place switch. stderr shows `gtk_box_append: assertion 'gtk_widget_get_parent (child) == NULL' failed`, but no Python exception is raised.

## Lesson

`select_list()` in `juno/widgets.py` caches two widgets per key: the keyed `Gtk.ListBox` in `_LISTINGS` and its `Inset` well in `_LIST_WELLS`. `_render()` builds a fresh content tree and swaps it into the clamp with `set_child()`. The old tree is discarded, but the cached widgets survive.

When a place renders a second time with the same key, `current is listing` takes the branch that skips reparenting. The well is still parented to the old content. The caller then appends the same well into the new section, GTK refuses because the child already has a parent, and the new island silently has no list well. The rows still exist, just in a tree nobody shows.

A place change renders twice: `_go_place()` calls `_render()`, and `trail.start()` emits a change that `_trail_changed()` handles with another `_render()`. This is why the symptom appears without an explicit refresh. A data refresh with a changed snapshot reaches the same second render through `_apply()`.

Detach the cached well before returning it:

```python
parent = well.get_parent()
if parent is not None and hasattr(parent, "remove"):
    parent.remove(well)
```

`hasattr` matters because some LumaUI parts wrap children through `Adw.Bin` rather than a plain `Gtk.Box`. `clear_list_cache()` must clear both caches when the narrow state flips or the window closes; see `lumaui-tier-list-cache`.

## Verify with parentage, not row counts

Use the environment and `JunoWindow` construction from `juno-widget-logic-check`. For each place with a keyed list:

- Record the well from `_LIST_WELLS` for that place's key.
- Render the place, then force a second render with a changed collect (`_apply(replace(snapshot, ...))`).
- Assert `any(node is well for node in descendants(window.clamps[place].get_child()))`, and that `listing.get_parent()` is the well.
- Capture stderr and assert there is no `gtk_box_append` CRITICAL. A green run without checking parentage can pass while the table is missing.

Keep this harness in `/tmp`; it is an ephemeral functional check, not a unit-suite file. This skill covers a real missing widget. The pixman warning in `gtk-overlay-scroll-invalid-rect` is a separate symptom with no visible defect; do not conflate the two just because both fire during a re-render.
