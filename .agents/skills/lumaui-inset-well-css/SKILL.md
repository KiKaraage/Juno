---
name: lumaui-inset-well-css
description: Build and style LumaUI list wells with Inset, Selection and scoped CSS. Use when list rows look square, show dividers, the selected chip has square corners, or a rounded well shows a lighter square-cornered patch.
---

# Construct the well first, then scope the CSS

**Trigger:** A content list looks wrong: square corners, hairline dividers, a selected row that does not match other selections, or a lighter rectangle showing through a rounded Inset.

## Structure

LumaUI does not round each row or separate rows with lines. Put rows inside `Inset(padding="list")`; the recessed well supplies the corners and grouping. `Selection.apply(...)` gives the chosen row the raised chip. Keep the same well for the empty state with `ListEmptyState`.

```python
listing = Selection.apply(Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE))
for item in items:
    listing.append(Gtk.ListBoxRow(child=render(item)))
well = Inset(padding="list")
well.add_css_class("my-list-well")
well.append(listing if count else ListEmptyState("Nothing here."))
return well
```

Do not add `border`, `border-radius` or `box-shadow` to rows to imitate the chip. Those belong to the kit and follow its light, dark and high-contrast tokens.

## CSS artifact: the child paints over the well

Adwaita gives `Gtk.ListBox` its own background. That rectangle covers the recessed well and shows square corners. Rows inherit its colour; changing row colours only affects hover and selected states.

```css
.my-list-well > list { background: transparent; }
.my-list-well > list > row {
  border-bottom: 0;
  border-radius: var(--lumaui-details-row-radius);
}
.my-list-well > list > row:focus-visible { outline-offset: -2px; }
```

Rules:

- Make the child list transparent. Do not fix the patch by recolouring rows.
- Remove dividers only on your own list with a scoped selector, never by restyling a LumaUI part globally.
- If a row radius is needed, use the kit token `var(--lumaui-details-row-radius)`. Never hard-code a pixel value; a literal radius drifts from the kit and breaks the chip geometry.
- Leave hover and selection colours to LumaUI states.

Read `data/juno.css` and the real `.juno-list-well` rules before adding new CSS. The transparent child and token radius may already be present.

## Verify

Capture a selected and an unselected row. The well should have the rounded corners, the selected row a raised chip, and no hairlines. Use `ffmpeg-ui-pixel-check` to sample one pixel on a row and one on the well padding; they should match when nothing is selected.
