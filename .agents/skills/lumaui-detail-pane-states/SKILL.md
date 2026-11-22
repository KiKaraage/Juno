---
name: lumaui-detail-pane-states
description: Give a LumaUI details pane explicit loading, error/retry and empty states instead of a blank column. Use when a selection shows no cards, a lookup can time out, or a details pane needs a Retry action.
---

# A details pane is never blank

**Trigger:** Selecting an item opens the pane but shows only a title or nothing, with no progress hint and no way to recover from a failed lookup.

## Lesson

Model the lookup as a small state machine on the window and selection: `idle | loading | error`.

- **idle**: render the normal cards; if the page produced no child at all, append `ListEmptyState("No details available.")` as a final guard.
- **loading**: `ListEmptyState("Looking up details...")` in the pane plus `Toast.progress(host, "Looking up details", count=...)`. Do a real fetch; do not fake a spinner with a sleep.
- **error**: `EmptyState("Couldn't load details", reason, lumaui_icon("circle-alert"), primary=("Retry", self.retry_details))`.

Resolve "does this item still exist in the current snapshot?" before deciding to fetch. For stale or missing records, trigger a refresh and resolve again on completion. Clear the state on place change, deselect, or when a newer refresh generation wins. Finish the progress toast on every exit path: success, error and superseded.

## Why

LumaUI provides `ListEmptyState`, `EmptyState` and `Toast.progress` for these cases. A blank pane gives no signal whether work is pending, failed or simply empty, and leaves the user with no recovery action.

## Verify

Force all three states in a debug run: a normal selection with cards, a deliberately missing record that goes from progress to error with Retry, and a page that returns no content. Check that Retry actually re-runs the lookup. For the forced-state capture method, see `lumaui-fix-verification-loop`.
