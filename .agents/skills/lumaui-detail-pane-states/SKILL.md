---
name: lumaui-detail-pane-states
description: Give a detail page explicit loading, error/retry and empty states instead of a blank column. Use when a detail page shows no cards, a lookup can time out, or a detail page needs a Retry action.
---

# A detail page is never blank

**Trigger:** Opening a detail page shows only a header or nothing, with no progress hint and no way to recover from a failed lookup.

## Lesson

Model the lookup as a small state machine on the window and the detail subject: `idle | loading | error`.

- **idle**: render the normal cards; if the page produced no child at all, append `ListEmptyState("No details available.")` as a final guard.
- **loading**: `ListEmptyState("Looking up details…")` in the page body plus `Toast.progress(host, "Looking up details", count=...)`. Do a real fetch; do not fake a spinner with a sleep.
- **error**: `EmptyState("Couldn't load details", reason, lumaui_icon("circle-alert"), primary=("Retry", self.retry_details))`.

Resolve "does this item still exist in the current snapshot?" before deciding to fetch. For stale or missing records, trigger a refresh and resolve again on completion. Clear the state on place change, a trail Back that leaves the detail view, or when a newer refresh generation wins. Finish the progress toast on every exit path: success, error and superseded.

The same body builder serves every tier: `_detail_body(page)` feeds the one in-island detail page. There is no `DetailsPane` to keep in sync.

## Why

LumaUI provides `ListEmptyState`, `EmptyState` and `Toast.progress` for these cases. A blank page gives no signal whether work is pending, failed or simply empty, and leaves the user with no recovery action.

## Verify

Force all three states in a debug run: a normal detail page with cards, a deliberately missing record that goes from progress to error with Retry, and a page that returns no content. Check that Retry actually re-runs the lookup and that leaving the page clears the subject. For the forced-state capture method, see `lumaui-fix-verification-loop`.
