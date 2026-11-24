---
name: phone-detail-trail
description: Put every place's selection details on a phone in-island via one shared NavigationTrail detail page, and keep the PageHeader Back glyph centred. Use when adding phone detail navigation, when selection is a dead end on a narrow window, when Back must restore a highlighted row, or when a trail Back chevron looks off-centre.
---

# One trail detail page for every place

**Trigger:** On the `phone` tier a row highlights but shows no facts; a detail subpage's back chevron reads off-centre; or a new place needs the same detail flow.

## Lesson

Build the mechanism in the window shell, not in each page:

- `select()` pushes `Place("detail", item.title, (item.kind, item.key))` onto `window.trail` whenever `self.phone`. Do not gate it on one place.
- `_trail_changed()` derives both `metric_page` and `detail_page` from `place.view`; add `detail_page` to the render key so Back re-renders.
- `_render()` wraps the island content with one `_detail_view(page)` when `detail_page` is set. That view is a `column` with `page_header(self.trail)` and `detail_body(page)`. Margins come from `_tune_margins`, so the view sets none.
- `detail_body(page)` also fills `DetailsPane`, so loading, error and empty states stay identical on both tiers.
- Back, chip dismiss, place change and a refresh that removes the selection must all pop or reset the trail. Never clear `selected` in `_trail_changed`: that is what restores the highlighted row.
- Keyed `select_list` listings keep their `Gtk.ListBox`, so returning re-selects the row from the still-present `selected` item.

Use verified parts only: `NavigationTrail`, `Place`, `PageHeader` and `DetailsPane`. Navigation stays out of the `ActionCenter`.

## The Back glyph is not centred by default

In runtime 44 and the source kit, the icon-only `lumaui-trail-back` button is 30 px wide but allocates its 20 px `GtkImage` at x=0, leaving 10 px empty on the right. Centre it in a shared header helper used by both the detail page and the full-table subpage:

```python
back.set_halign(Gtk.Align.START)
image.set_hexpand(True)
image.set_halign(Gtk.Align.CENTER)
```

The `halign` on the button is not optional. Expanding the image alone centres the glyph, but the kit button then absorbs spare width whenever the page title is short, and the square touch target becomes a wide bar. `START` keeps it 30 px. If a left-aligned title sits next to Back, keep the image expansion for centring but pin the image's *parent box* (and the button) to 30 px with `set_size_request(30, -1)`, then place the title cluster directly after the button. An expanded image inside an unpinned parent makes the button reserve roughly 75 px even though it draws 30 px, which leaves a visible gap before the title. Pinning the button alone does not help; pinning the inner box does.

Find the button by its `lumaui-trail-back` CSS class and its first `Gtk.Image`; do not reach into `PageHeader.bar.back` by attribute. The button keeps its kit size, hover states and trail signal.

## Verify

- Check geometry with `get_allocation()` after the window is mapped. With `left = image.x` and `right = button.width - image.x - image.width`, the two sides must match within a pixel. Also assert the button keeps its square kit width on a page with a short title, not only on one with a long ellipsized title.
- Exercise every place with selectable rows. Places whose rows are not selectable do not use this path; say so instead of claiming coverage.
- Emit `clicked` on the actual back button in a functional check. `Gtk.Button.activate()` does not emit `clicked` on an unmapped offscreen button.
- After Back, assert `selected` is unchanged and a cached listing's selected row still matches the item.
- Capture 360 and 500 px with `JUNO_NO_REFRESH=1` and an 8 s delay. Zoom the header to compare the glyph before and after the centring fix.
