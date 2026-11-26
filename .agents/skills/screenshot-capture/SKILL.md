---
name: screenshot-capture
description: Make env-driven app screenshots deterministic and diagnose launches that write no PNG. Use when captures show stale content, a selection vanishes, a launch lands at the wrong scroll offset, a launch exits cleanly with no image, or a file is missing.
---

# A screenshot is evidence only when it is fresh and pinned

**Trigger:** A capture shows stale content, a selection disappears, a run lands mid-scroll, or a run finishes cleanly with no PNG.

## Make the state deterministic

1. Pin background state. If a live refresh replaces the fixture and drops a selection, add one narrow dev-only env hook, such as `JUNO_NO_REFRESH=1`, that disables polling. Normal launches keep refreshing.
2. Wait out transitions. A GTK `Stack` crossfade can still show the previous child several seconds after a place switch. In Juno a changed-place capture needed `JUNO_SHOT_DELAY=8000`; 3500 and 5000 ms still showed the old island while the sidebar already showed the new place. Same-place captures are fine at 3500 ms.
3. Create the output directory first. `texture.save_to_png(path)` fails silently if the parent does not exist.
4. Always capture stderr and bound the run. A broken render hook can hang the app; the traceback only appears when stderr is kept.

```sh
runtime=$(mktemp -d /tmp/juno-shot.XXXXXX)
XDG_RUNTIME_DIR="$runtime" DISPLAY=:0 dbus-run-session -- env JUNO_SHOT=/tmp/shot.png JUNO_WIDTH=1024 \
  JUNO_HEIGHT=1100 JUNO_PLACE=logs JUNO_SHOT_DELAY=6000 timeout 50 ./run 2>&1
rm -rf "$runtime"
```

`size_from_env()` in `juno/application.py` pins the window size only when **both** `JUNO_WIDTH` and `JUNO_HEIGHT` are set. With `JUNO_WIDTH` alone the window keeps the monitor size, so a "360 px" and a "1280 px" capture come out identical (1366x768 on this host). Check the PNG dimensions before believing a width label.

## Pin the scroll offset for a same-place capture

`JUNO_PLACE=overview` selects the place but does not reset the `ScrollView` offset. A repeat capture can start mid-page, so the section being checked is off screen while the PNG still looks plausible. Wrap the hook once in a one-off harness:

```python
import juno.application as app

original = app.maybe_screenshot

def pinned(window):
    scroll = window.scrolls.get("overview")
    if scroll is not None:
        scroll.get_vadjustment().set_value(0)
    original(window)

app.maybe_screenshot = pinned
app.main()
```

Run it with the same `DISPLAY`, `dbus-run-session`, appkit env and `JUNO_*` variables as `./run`. Keep `JUNO_SHOT`, both size variables, `JUNO_FIXTURE` and `JUNO_NO_REFRESH`. Read the PNG before judging the fix: the first section of the place must be visible.

## Force a state the fixture cannot show

A fixture with a short value proves nothing about wrap or ellipsis work. The bundled source detail is `bundled offline fixture`, so a normal Sources capture cannot show whether a long detail wraps. Force the value in a one-off script, then capture the same way `application.py` does.

Three setup details that cost a run each:

- Put the **repo root** on `sys.path`, not `src/`. The `juno/` package is at the root and `src/` holds only `main.py`. Running `python3 -m juno` from the root hides this because the interpreter adds the working directory.
- GTK4 has no `Gtk.main()`. Drive the timeout with `GLib.MainLoop().run()`.
- Reuse `juno.application.screenshot(window, path)` instead of building a `Gtk.Snapshot` by hand, and keep `DISPLAY` and the appkit font env from `./run`.

Private-bus warnings about a11y and `org.freedesktop.systemd1` are noise. A `bwrap` error naming `doc/by-app` is not: see `document-portal-recovery`. Keep stderr long enough to catch a real traceback.

## A grown action-center panel is not in the offscreen snapshot

`Gtk.WidgetPaintable.new(window).snapshot()` renders the window's own widget tree. A panel grown by `ActionCenter.grow()` sets state (`center.grown == "export"`) but does not appear in the PNG. Do not report a panel as visually verified from an offscreen capture. Inspect the panel's widgets directly in a local script instead, then state in the handoff that no screenshot of the open panel exists.

## Clean exit, no image: check for a second instance

`GApplication` is single-instance. A second launch forwards `activate` to the already-running process, which does not have your env vars, so the screenshot hook never runs in your process. Use the isolated `dbus-run-session` as above instead of killing the user's window. Private-bus warnings about a11y and `org.freedesktop.systemd1` are noise for this purpose.

Check the output directory before blaming the hook, since `save_to_png` fails silently without it.

## Verify

`ls -l` the PNG and compare `md5sum` with the previous capture to know the render is fresh. Read the image and check the specific thing you changed, not just that a file exists. For colour or corner inspection, hand the image to `ffmpeg-ui-pixel-check`.
