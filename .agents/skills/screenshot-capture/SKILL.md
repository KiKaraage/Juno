---
name: screenshot-capture
description: Make env-driven app screenshots deterministic and diagnose launches that write no PNG. Use when captures show stale content, a selection vanishes, a launch lands at the wrong scroll offset, a launch exits cleanly with no image, or a file is missing.
---

# A screenshot is evidence only when it is fresh and pinned

**Trigger:** A capture shows stale content, a selection disappears, a run lands mid-scroll, or a run finishes cleanly with no PNG.

Use `juno-headless-gtk-harness` for the local `run` environment, the private `dbus-run-session`, the repo-root `sys.path` rule, the offscreen snapshot traps and the grown-panel limit. The rules below cover capture determinism only.

## Make the state deterministic

1. Pin background state. If a live refresh replaces the fixture and drops a selection, add one narrow dev-only env hook, such as `JUNO_NO_REFRESH=1`, that disables polling. Normal launches keep refreshing.
2. Wait out transitions. A GTK `Stack` crossfade can still show the previous child several seconds after a place switch. In Juno a changed-place capture needed `JUNO_SHOT_DELAY=8000`; 3500 and 5000 ms still showed the old island while the sidebar already showed the new place. Same-place captures are fine at 3500 ms.
3. Create the output directory first. `texture.save_to_png(path)` fails silently if the parent does not exist.
4. Always capture stderr and bound the run. A broken render hook can hang the app; the traceback only appears when stderr is kept.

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

Run it with the same `DISPLAY`, private bus, appkit env and `JUNO_*` variables as `./run`. Keep `JUNO_SHOT`, both size variables, `JUNO_FIXTURE` and `JUNO_NO_REFRESH`. Read the PNG before judging the fix: the first section of the place must be visible.

## Force a state the fixture cannot show

A fixture with a short value proves nothing about wrap or ellipsis work. The bundled source detail is `bundled offline fixture`, so a normal Sources capture cannot show whether a long detail wraps. Force the value in a one-off script, then capture the same way `application.py` does.

## `JUNO_SELECT` matches a title or key exactly

`maybe_screenshot()` tests `wanted in (item.key, item.title)`, which is exact membership, not a substring. A message fragment matches nothing, the hook opens no detail page, and the PNG looks like a plausible list capture. Read the full message or the `repr(entry_identity(entry))` key from the fixture and pass that whole string. When a harness selects rows itself, print the match count before capturing; `matches: 0` is the failure, not a rendering problem.

## A harness may outlive the GTK loop

A window owns a non-daemon `ThreadPoolExecutor`, so a harness that saves with `screenshot()` and calls `window.close()` can leave the interpreter waiting after the main loop ends. The PNG is already on disk while the process hangs. Call `os._exit(0)` after the save, and keep the outer `timeout` so a broken render cannot consume the session.

## A grown action-center panel is not in the offscreen snapshot

Do not report a panel as visually verified from an offscreen capture. Inspect the panel's widgets directly in a local script instead, then state in the handoff that no screenshot of the open panel exists.

## Clean exit, no image: check for a second instance

`GApplication` is single-instance. A second launch forwards `activate` to the already-running process, which does not have your env vars, so the screenshot hook never runs in your process. Use the isolated `dbus-run-session` from `juno-headless-gtk-harness` instead of killing the user's window.

Check the output directory before blaming the hook, since `save_to_png` fails silently without it.

## One data source per capture

A harness that collects its own snapshot silently overrides the running app's data. The harness called `collect_via_helper()` before `app.main()`; the real window then collected again on its first refresh, so every PNG showed the app's live rows while the harness believed it had pinned something. Only the log source order differed, and that turned out to be the bug being fixed, so the captures were both plausible and wrong.

- Keep the app's data as the only source. Let the real window open on the snapshot it collects itself; never collect in the harness and then start the app on top.
- To force fixtures, pre-empt the helper (raise `RuntimeError` from `window_module.collect_via_helper`) and seed a snapshot with a distinct app id, for example `io.github.kikaraage.Juno.shot`, so the helper's own call cannot replace it.
- A saved live sample is the simplest deterministic fixture: collect once with `Collector().collect()`, write `snapshot.to_dict(redact=False)` to a JSON file, then point `JUNO_FIXTURE` at it. The real window loads that file through its normal fixture hook, so the capture still has one source and no collector runs during the screenshot. Read the fixture's `logs` to pick a `JUNO_SELECT` title.
- Check which data reached the window: the heading count and the first row's time must match what you meant to show. A seeded three-record snapshot must show three rows.

## Inside the Flatpak sandbox

- `/tmp` is private to the sandbox: `/tmp/opencode/...` exists on the host but not inside, so `os.access(dir, W_OK)` is false and `save_to_png` silently writes nothing. Write the PNG and read the harness from a `--filesystem=home` path such as `~`.
- The host helper refuses callers whose process has no `/.flatpak-info`, so a capture that needs live data must run with `flatpak run`. A plain `python3` in a private bus gets `JunoHost1.Refused ... /.flatpak-info`.
- `--command=python3` skips Juno's `GApplication`. For a harness that builds its own window, construct a separate `Adw.Application(application_id="io.github.kikaraage.Juno", flags=Gio.ApplicationFlags.NON_UNIQUE)`; the id is what the helper authenticates. `application_id=None` raises `Unable to register the application ... NameHasNoOwner` and the window never opens.

## Verify

`ls -l` the PNG and compare `md5sum` with the previous capture to know the render is fresh. Read the image and check the specific thing you changed, not just that a file exists. For colour or corner inspection, hand the image to `ffmpeg-ui-pixel-check`.
