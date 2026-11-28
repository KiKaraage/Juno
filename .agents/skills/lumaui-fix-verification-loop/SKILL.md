---
name: lumaui-fix-verification-loop
description: Verify visual UI fixes with env-driven screenshots at multiple widths plus forced states, then run contract tests. Use after changing layout, responsive behavior or component structure in a LumaUI/GTK app.
---

# Verify a visual fix where it fails, not where it works

**Trigger:** You changed layout, clamp, sidebar, list rows or details behavior and are about to report the fix.

## Order of work

1. Capture the failure geometry. The max-width bug appeared only at a wide window; a clipped first row appeared in the phone drawer and at desktop; a hidden details state needed a forced error. Capture smallest width, largest width and the specific toggled or forced state.
2. Force states that are hard to reach. For loading, error and selection layouts, a tiny debug subclass that sets the state and calls `_render()` before capture is faster than clicking through a live app.
3. Read the image. Confirm the change landed. A clamp fix looked correct in code but a later `set_child()` had replaced it, and only a screenshot exposed it.
4. Run the contract checks. For Luma apps: `luma lint`, `luma inspect` with `errors: []`, `luma test`, plus the unit suite. Static contracts do not catch visual clipping and screenshots do not catch semantic regressions. If `flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 lint` fails before any check with `bwrap: Can't find source path /run/user/1000/doc/by-app/<app-id>`, the document portal FUSE mount is gone, not the app. Restart `xdg-document-portal.service` and rerun. Do not create `by-app/<app-id>` with `mkdir -p`: that only hides the missing mount. See `document-portal-recovery`, and give private `dbus-run-session` launches a separate `XDG_RUNTIME_DIR`.

5. Launch the installed Flatpak once and read its exit status. Treat exit 0 as unverified, not as success. A `GApplication` exits 0 when `do_activate` never runs, so a broken first render and a missing session bus both look like a clean quit with no window. `juno.application.main()` prints `Juno: the application never activated` for the bus case; anything else needs a traceback, so run the window build inside the sandbox with `flatpak run --command=python3 ... -X faulthandler -c <script>` and construct `JunoWindow` under `GLib.idle_add`. A harness needs its own `Adw.Application` with Juno's app id and `NON_UNIQUE`, not `application_id=None`: the id is what the host helper authenticates, and a nameless application cannot register. Write the PNG under `~`, because the sandbox `/tmp` is private. See `screenshot-capture` "Inside the Flatpak sandbox".

## Delegate to the specific skills

Use these for the mechanics instead of repeating them here:

- `juno-headless-gtk-harness`: one-off run environment, private bus, widget inspection and offscreen snapshot rules.
- `screenshot-capture`: pin refresh state, run in a private bus, create the output directory, capture stderr and confirm the PNG is fresh.
- `ffmpeg-ui-pixel-check`: zoom a region and sample raw RGB when a colour or corner is in doubt.
- `lumaui-label-width`: clamp replacement, minimum width and short-label wrap.
- `lumaui-multi-pane-width-budget`: chrome budget and sidebar yield.
- `lumaui-inset-well-css`: list wells, dividers and the transparent-child artifact.
- `lumaui-detail-pane-states`: loading, error, retry and empty states.
- `docs/decisions.md` Runtime and parts: part kwargs that do not draw what their names suggest.

## Pitfall

Do not report a UI fix complete on the strength of a code diff or a single screenshot. Both the clamp bug and the sidebar inset bug survived an initial pass that looked right.
