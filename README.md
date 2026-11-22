# Juno

A LumaUI dashboard and log app. Juno turns the systemd journal, unit state and
cgroup counters into panels you can actually read: health, resource leaders,
flapping units, repeated log templates, app footprints and boot history.

It is a standalone Flatpak built on `org.projectluma.Platform//44`, so it runs
on Luma and on ordinary Linux desktops. Live data is used where available; a
labelled demo snapshot keeps the UI usable everywhere else.

See [PLAN.md](PLAN.md) for the full build plan.

Status: **local verification** — the window, data layer and all five places are
implemented and reviewed locally. Live sources are used when reachable and a
labelled demo snapshot keeps every panel populated otherwise. The Flatpak build
has not started yet.
