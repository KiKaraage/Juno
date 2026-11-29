---
name: lumaui-action-bar-overflow
description: Keep a LumaUI ActionCenter row inside its island at compact desktop widths. Use when bar buttons clip at both ends, when a row of labelled actions overflows a narrow window, or when a key moved under the More menu stops working.
---

# The bar only auto-overflows on a phone

**Trigger:** A floating action bar clips at the window or island edges at a compact width, but looks fine on a phone and on a wide desktop.

## Why

`ActionCenter._fit()` returns early unless `_phone` is true, and `_phone` is set from the host width with `PHONE_MAX_WIDTH = 559`. Between 560 px and about 900 px the kit does not move any action into ⋯. If a row of labelled `BarAction`s needs more than the island width, GTK allocates each button less than its minimum and the first and last buttons fall outside the island.

## Fix

1. Gate the bar's action list on the app's own narrow predicate, not on the kit's tier: in Juno, `content_narrow` (`phone or content_width < 720`).
2. Keep the frequent keys in the row and move the occasional ones into the `more` list passed to `show_bar(..., more=...)`. In Juno that is Refresh, Filter, Range, Boot and Pause in the row; Export and Copy summary under ⋯.
3. A `BarAction` with `panel=` that is listed in `more` is inert: `panel_list()` only reads `row.on_activate`. Give the moved key an `on_activate`, for example `BarAction("download", label, on_activate=lambda: center.grow("export", panel))`.
4. Do not reintroduce a second bar for a selection. Item actions belong in the detail page header; the only chip left in the bar is the filter-predicate chip, and its dismiss clears predicates. Never set a predicate when opening a detail — only when View entries drills down.
5. The cap footer for bounded lists is a centred Show more button only (`cap_footer(widen_limit(...), remaining=...)` → `show_more(..., at_end=True, halign=CENTER)`), no `Showing N of M` note.

## Verify

Measure, do not guess: print `host.get_width()`, `center.get_width()` and each row child's `measure(HORIZONTAL, -1)`. Before the fix the center is wider than the host; after it is comfortably narrower. Capture at the failing compact width (for example 700), at 360 and at 1180 to confirm the wide bar is unchanged. Open ⋯ in a script and assert the moved rows are present and that activating the export row sets `center.grown == "export"`; a grown panel does not appear in an offscreen PNG. Then run the unit suite and `luma lint`, `inspect`, `test`. For predicate chips, capture `JUNO_PLACE=logs JUNO_SELECT=SERVICE_STOP` and assert the bottom bar has no `Pattern:` / `Unit:` chip; capture after View entries and assert there is one.
