---
name: lumaui-about-modal
description: Build an About view as a LumaUI modal card instead of Adw.AboutDialog. Use when adding an About or info dialog to a Juno-like app where the stock libadwaita dialog looks out of place.
---

# Compose the modal, do not ship a libadwaita look-alike

**Trigger:** an app needs an About surface with app identity and build metadata. `Adw.AboutDialog` is available but ignores LumaUI's parts, cards and type roles.

## Lesson

- Runtime 44 exports `LayerHost`; there is no LumaUI About or Dialog part. Apps put custom content in a `Card` and call `LayerHost.window_host(window).present_modal(card, initial_focus=close)`.
- The modal is a centred card over a scrim, and a bottom drawer at phone width. Esc backs out, Tab stays inside and focus returns. Do not build a separate close system or reimplement the scrim.
- Supply the header yourself: a right-aligned row with a quiet `IconOnlyButton("x", "Close")` and no title text. There is no dialog-header part in runtime 44. Keep the close quiet so it blends like the window's own title-row control.
- For a clickable version, compose a secondary `Button` with the version as its label, and leave space between the author and the button. `CountBadge`, `CategoryPill` and `StatusPill` are not interactive. Add the `lumaui-dialog` CSS class to the card.
- Keep build metadata out of the app shell. A generated, gitignored build stamp module holds the commit and timestamp; a single reader module formats the display version.
- Wire the surface as a dotted `Command` in `CommandRegistry`, for example `juno.about`, so it appears in the identity menu and stays in sync with keyboard commands.

## Verify

- `LayerHost` and every part used are exported by installed runtime 44, not only by the source tree.
- The card opens, Esc closes it, and the close button returns focus.
- The generated stamp carries a real commit in a Flatpak build and falls back to `unknown` when absent.
