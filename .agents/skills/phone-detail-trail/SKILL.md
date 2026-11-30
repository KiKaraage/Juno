---
name: phone-detail-trail
description: Show every place's item details on one shared NavigationTrail detail page at every tier, with no row selection or bar chip, and keep the PageHeader Back glyph centred. Use when adding detail navigation, when a detail page shows a blank lookup, when a row or bar keeps a stale selected state, or when a trail Back chevron looks off-centre.
---

# One trail detail page for every place and tier

**Trigger:** A row opens a side pane or a bar chip instead of a page; a detail subpage's back chevron reads off-centre; Back leaves a stale subject behind; or a new place needs the same detail flow.

## Lesson

Build the mechanism in the window shell, not in each page:

- `open_detail(item)` pushes `Place("detail", item.title, (item.kind, item.key))` onto `window.trail` on every tier. Do not gate it on `self.phone` or on one place.
- Keep one `detail_item` subject for the page body, header actions, copy and drill-down. Do not give it a second life as a row highlight or an `ActionCenter` chip.
- `_trail_changed()` derives `metric_page` and `detail_page` from `place.view`, and clears `detail_item` whenever the trail is not on a detail view. Both `detail_page` and the subject belong in the render key.
- `_render()` uses one `_detail_view(page)` when `detail_page` is set: a `column` with `page_header(self.trail, subtitle=..., actions=...)` and `_detail_body(page)`. Margins come from `_tune_margins`, so the view sets none.
- Move per-item actions into `Page.header(snapshot, item)`. The bar stays about the place. The only `BarChip` left names filter predicates.
- `select_list()` calls `listing.select_row(None)` on every render so neither opening nor closing a detail page leaves a highlighted row. Keyboard Up/Down still uses GTK's row selection as a transient cursor.
- Opening a detail page must not set a query predicate. `open_detail(item)` pushes `Place("detail", ...)` and carries `detail_item` only. Setting `self.query = self._pattern_query(pattern)` on open creates a `template`/`unit` predicate that the bottom `ActionCenter` shows as a `BarChip` (`Pattern: ...` in the bar), which then reappears on every page and lingers when switching places (the bug in the `SERVICE_STOP` screenshot). Only `show_pattern_entries()` / `show_event_entries()` in the detail header's View entries action should set the predicate and navigate to `logs-timeline`. The detail itself is predicate-free.
- The trail's Back clears the subject through `_trail_changed()`. A refresh that removes the subject must also pop the trail.
- Reuse the `idle | loading | error` lookup states in `_detail_body()` on every tier. Keep Retry in the `EmptyState` and finish the progress toast on every exit path.
- `Gtk.ScrolledWindow` keeps its vertical adjustment when the island's child changes. Save the offset on entry to a `detail` or `metric` subpage, set the new content to the top, and restore the saved offset on Back with an idle retry that waits for the list allocation. A place change clears the saved offset. Without this, a tall detail page opens deep in its content.

Use verified parts only: `NavigationTrail`, `Place`, `PageHeader` and `EmptyState`. Navigation stays out of the `ActionCenter`. `DetailsPane` is retired; do not reintroduce it.

## The Back glyph is not centred by default

In runtime 44 and the source kit, the icon-only `lumaui-trail-back` button is 30 px wide but allocates its 20 px `GtkImage` at x=0, leaving 10 px empty on the right. Centre it in a shared header helper used by both the detail page and the full-table subpage:

```python
back.set_halign(Gtk.Align.START)
image.set_hexpand(False)
image.set_halign(Gtk.Align.CENTER)
image.set_margin_start(5)
line = image.get_parent()
line.set_halign(Gtk.Align.CENTER)
line.set_size_request(30, -1)
back.set_size_request(30, -1)
```

The `halign` on the button is not optional. Expanding the image alone centres the glyph, but the kit button then absorbs spare width whenever the page title is short, and the square touch target becomes a wide bar. `START` keeps it 30 px. If a left-aligned title sits next to Back, keep the centring but pin the image's *parent box* (and the button) to 30 px, then place the title cluster directly after the button. An expanded image inside an unpinned parent makes the button reserve roughly 75 px even though it draws 30 px, which leaves a visible gap before the title. Pinning the button alone does not help; pinning the inner box does.

Find the button by its `lumaui-trail-back` CSS class and its first `Gtk.Image`; do not reach into `PageHeader.bar.back` by attribute. The button keeps its kit size, hover states and trail signal.

## Verify

- Check geometry with `get_allocation()` after the window is mapped. With `left = image.x` and `right = button.width - image.x - image.width`, the two sides must match within a pixel. Also assert the button keeps its square kit width on a page with a short title, not only on one with a long ellipsized title.
- Exercise every place with selectable rows at both `phone` and `regular` tiers. A place can also open detail from a `Card` heading action (Hardware does): a regular `Gtk.Button(label="View details")` on the right edge via `heading(action=)` or a custom `row()` with title, `CountBadge`, `StatusPill` on the left and the button on the right. In that case the rows themselves are not selectable and the card's gesture controller was removed; only the heading button opens the detail. Say so instead of claiming `select_list` coverage.
- In a headless `JunoWindow` check, assert after activation that `detail_page` and `detail_item` are set, no item row is selected, the bar has no item chip or item action, and the header has the enabled item actions.
- Emit `clicked` on the actual back button in a functional check. `Gtk.Button.activate()` does not emit `clicked` on an unmapped offscreen button.
- After Back, assert `detail_page` and `detail_item` are both clear. A stale subject is a defect: `_trail_changed()` must clear it.
- Reproduce the scroll symptom with a tall detail body and a list scrolled to its bottom: assert the detail page opens at offset zero and Back returns to the saved offset. A short detail page that fits the viewport masks the bug, so make the repro taller than the island.
- Capture 360 and 1280 px with `JUNO_NO_REFRESH=1`, `JUNO_PLACE` and `JUNO_SELECT`, and an 8 s delay. Zoom the header to compare the glyph before and after the centring fix.
