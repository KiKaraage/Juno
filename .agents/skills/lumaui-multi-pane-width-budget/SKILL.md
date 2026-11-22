---
name: lumaui-multi-pane-width-budget
description: Keep a three-column LumaUI layout (sidebar, content, details) from cropping at narrow desktop widths. Use when content clips when a details pane opens, or when responsive behavior is keyed only to width tiers.
---

# Budget the chrome, then reflow or yield

**Trigger:** Sidebar, island and details pane are all visible; the content area clips horizontally instead of shrinking.

## Lesson

Compute the actual width available to the island instead of trusting a tier flag:

```python
available = window_width
if sidebar_is_actually_shown:
    available -= sidebar_width
if details_open:
    available -= details_width
narrow = available < CONTENT_THRESHOLD
```

Use roughly 720 px as the content threshold for a readable measure. Then do two things:

1. **Reflow** when narrow: collapse two-column fact grids to one, reduce page margins, and let value labels wrap or ellipsize.
2. **Yield** chrome when even that is not enough. Below roughly `sidebar + details + threshold` (about 1280 px), auto-hide the sidebar while a selection is open and restore it when the selection closes. Guard the auto-hide with a flag so a manual toggle is not immediately undone.

Keep the drawer breakpoint separate: on phone widths the sidebar is already a drawer, so there is nothing to yield.

## Why

A tier only says compact or regular; it does not know whether the details pane is open. Content that responds to allocation survives both a user toggling the sidebar and a details pane opening. Clipping is usually a sign that a child has an oversized minimum width, see `lumaui-label-width`.

## Verify

Screenshot with sidebar and details both forced open at the smallest desktop width. Cards must reflow and text must ellipsize, with no horizontal cropping. For forced-state capture mechanics, see `lumaui-fix-verification-loop`.
