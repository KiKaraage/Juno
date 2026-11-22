---
name: lumaui-part-api-gotchas
description: Read the LumaUI part module before trusting a keyword argument's visual meaning. Use when a LumaUI part looks right in code but not on screen, or when labels, controls and filter lists behave differently than their names suggest.
---

# A tempting keyword is not always a visible behaviour

**Trigger:** A LumaUI part offers a plausible kwarg (`label=`, `filters=`, `set_control_visible()`) and you assume what it draws.

## Lesson

Check the part's module in the kit source before relying on it:

- `ProgressLine(fraction, label=...)`: the label is accessibility only (`_speak()`), not visible text. Add a separate `TypeLabel(..., "caption")` if the number must be read.
- `SidebarFoot(filters=...)`: the filter list is fixed at construction and drives its own `filter_registry()`. To make filters per place, rebuild the foot when the place changes and validate the active filter key.
- `SidebarToggle.set_control_visible(False)` also hides the title-row menu button on a phone. Leave it enabled and put the toggle in `set_leading()`; navigation belongs top left, never in the bar.
- `BarChip` in a narrow bar with the details pane open ellipsizes its label to "...". Keep the short identity in the chip and the full title in the details pane.

## Pitfall

Assuming semantics from the argument name produces a hidden count, a phone with no visible navigation, or a filter that means nothing on the current place. None of these show up in a code diff.

## Verify

Read the part's module (`rows_progress.py`, `structure_sidebar.py`, `action_center.py`), then screenshot the narrowest width and the details-pane-open width.
