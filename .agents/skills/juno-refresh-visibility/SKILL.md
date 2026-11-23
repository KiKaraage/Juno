---
name: juno-refresh-visibility
description: Keep a place's render key and Snapshot.visible_equal scope in step so a refresh or a control change is never skipped. Use when adding a place, adding a range or view control, or when a place does not update and no "Updated" toast appears.
---

# Render key and visible_equal must cover the same truth

**Trigger:** A new place never repaints on refresh, a control changes but the content stays put, or the window reports that nothing changed even though a provider returned new data.

## Lesson

`JunoWindow._render()` skips work only when both halves agree: the render key is unchanged and `snapshot.visible_equal(previous, scope=place)` is true. Maintain both:

- Put every control that changes what the place shows into the render key. The range preset lives there because it is window state, not a snapshot field.
- Add the place key to the scope map in `Snapshot.visible_equal()` with the snapshot fields that place actually renders. An unknown key falls through to an empty field tuple, and `all()` over an empty tuple is true. That silently skips every refresh on the new place.
- Keep the sidebar counts in `visible_equal()` unchanged. They are shared by every scope, so a count change already forces a repaint.

A symptom to expect from a missing scope: log entries arrive, pattern counts stay the same, and Logs Timeline keeps showing the old list. The counts tuple does not include logs, so only the scope field list can detect that change.

## Verify

- Add a model test with two snapshots that differ in exactly one field used by the place, and assert `visible_equal(other, scope=place)` is false.
- Assert an unrelated field change in another scope still compares equal, so the fix does not widen every scope.
- For a control change, check the render key contains it; a snapshot-only test cannot cover window state.
- Run a live refresh with `JUNO_PLACE` set to the place and confirm the content and the "Updated" toast both appear.
