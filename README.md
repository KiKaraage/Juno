# Juno

A LumaUI dashboard and log app. Juno turns the systemd journal, unit state and cgroup counters into panels you can actually read: health, resource leaders, flapping units, repeated log templates, app footprints and boot history.

It is a standalone Flatpak built on `org.projectluma.Platform//44`, so it runs on Luma and on ordinary Linux desktops. Live data is used where available; a labelled demo snapshot keeps the UI usable everywhere else.

## Screenshot feed

`tools/screenshot_feed.py` serves the temporary local captures as a browsable feed. Run it when you want to review them:

```sh
python3 tools/screenshot_feed.py
```

Open `http://127.0.0.1:8765/`. The feed reads the system temporary folder on each request, so new captures appear after a refresh. Pass `--dir` for another folder or `--port` if 8765 is taken.

See [PLAN.md](PLAN.md) for the full build plan.

Status: **local verification**. The window, data layer and all five places are implemented and reviewed locally. Live sources are used when reachable and a labelled demo snapshot keeps every panel populated otherwise. The Flatpak build has not started yet.
