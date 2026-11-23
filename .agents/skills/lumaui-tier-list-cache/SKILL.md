---
name: lumaui-tier-list-cache
description: Drop keyed list caches when the narrow/wide state changes; otherwise rows keep their old column widths and overflow a narrow island. Use when a manual run looks fine with an explicit width env but clips when the window is resized, or when rows stay wide after a tier change.
---

# Clear keyed listings when narrow state changes

**Trigger:** A page looks correct in captures that pin `JUNO_WIDTH`, but a manual `./run-app` run clips or widens cards at narrow width. Or selecting/resizing leaves table columns at their wide widths.

## Lesson

`select_list()` keeps its `Gtk.ListBox` in `_LISTINGS` by key and reconciles rows by `(kind, key)`. The `render` callback is used only for **new** rows. When the tier flips from `regular` to `phone`, the items are unchanged, so every row survives reconciliation with the wide column widths it was built with. The island then holds a ~743 px minimum inside a ~400 px surface and clips horizontally.

Compare against the narrow state the rows were **built** with, not a value recomputed inside the render. `content_width` already reads the new allocation by the time the tier-changed render runs, so comparing it start-of-render against end-of-render sees no change.

```python
narrow = self.content_narrow
if narrow != getattr(self, "_rendered_narrow", None):
    clear_list_cache()
    self._rendered_narrow = narrow
```

Put this in the window's `_render()` after `_drawn_tier` is recomputed and before pages render. It covers both a window resize and the details pane changing the content budget at desktop widths. `clear_list_cache()` drops all keyed listings, including full-table subpages; they rebuild on the next render and `select_list()` reselects the still-present item.

## Verify

- Run without `JUNO_WIDTH`: create the window, present it, then resize to 360 px. Before the fix the scrolled content measures ~743 px minimum; after it measures ~372 px and fits the island.
- Read the capture: card edges stay inside the island and right-aligned times or counts are visible. A screenshot taken with `JUNO_WIDTH=360` will not reproduce this, because the first paint is already narrow.
- Re-run the selection functional check: after Back the highlighted row must still match `selected`, even though the cache was cleared.
