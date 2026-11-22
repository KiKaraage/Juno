---
name: screenshot-capture
description: Make env-driven app screenshots deterministic and diagnose launches that write no PNG. Use when captures show stale content, a selection vanishes, a launch exits cleanly with no image, or a file is missing.
---

# A screenshot is evidence only when it is fresh and pinned

**Trigger:** A capture shows stale content, a selection disappears, or a run finishes cleanly with no PNG.

## Make the state deterministic

1. Pin background state. If a live refresh replaces the fixture and drops a selection, add one narrow dev-only env hook, such as `JUNO_NO_REFRESH=1`, that disables polling. Normal launches keep refreshing.
2. Wait out transitions. A GTK `Stack` crossfade can still show the previous child several seconds after a place switch. Use a longer delay for a changed-place capture.
3. Create the output directory first. `texture.save_to_png(path)` fails silently if the parent does not exist.
4. Always capture stderr and bound the run. A broken render hook can hang the app; the traceback only appears when stderr is kept.

```sh
DISPLAY=:0 dbus-run-session -- env JUNO_SHOT=/tmp/shot.png JUNO_WIDTH=1024 \
  JUNO_PLACE=logs JUNO_SHOT_DELAY=6000 timeout 50 ./run-app 2>&1
```

## Clean exit, no image: check for a second instance

`GApplication` is single-instance. A second launch forwards `activate` to the already-running process, which does not have your env vars, so the screenshot hook never runs in your process. Use `dbus-run-session` as above instead of killing the user's window. Private-bus warnings about portals, a11y and `org.freedesktop.systemd1` are noise for this purpose.

Check the output directory before blaming the hook, since `save_to_png` fails silently without it.

## Verify

`ls -l` the PNG and compare `md5sum` with the previous capture to know the render is fresh. Read the image and check the specific thing you changed, not just that a file exists. For colour or corner inspection, hand the image to `ffmpeg-ui-pixel-check`.
