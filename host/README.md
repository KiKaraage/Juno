# Juno host helper

The Flatpak has no host access by default. This optional session service runs
Juno's own pure data layer on the host and returns one bounded snapshot, so the
app can show live data without new filesystem or system-bus permissions.

## Install

```sh
./host/juno-host --install
```

That writes `io.github.kikaraage.JunoHost1.service` to
`$XDG_DATA_HOME/dbus-1/services` (default `~/.local/share`) and a resource-limited
`juno-host.service` to `$XDG_CONFIG_HOME/systemd/user` (default `~/.config`).
Run `systemctl --user daemon-reload` once after installing. D-Bus starts the
helper on the first `Collect` call and it exits after 60 seconds idle. The
`Exec` line points at this checkout, so keep it at a stable path.

The unit follows luma-monitor's host service: `MemoryMax=256M`, `TasksMax=16`,
`CPUWeight=50`, `NoNewPrivileges=yes`, `RestrictAddressFamilies=AF_UNIX` and
`RestrictSUIDSGID=yes`.

The Flatpak needs only one permission to reach it:

```
--talk-name=io.github.kikaraage.JunoHost1
```

## Interface

One method, `Collect() -> s`, returning a JSON snapshot capped at 16 MB and
validated against the `juno-snapshot-1` schema. Host paths and commands never
cross the bus. Requests are single-flight; a sample newer than two seconds is
reused. Collection failures come back as `io.github.kikaraage.JunoHost1.Refused`.

## Caller check

`authenticate()` reads the D-Bus sender's uid and pid, requires a non-root
caller of the same user, and reads `.flatpak-info` from that process's root.
It requires `Application.name = io.github.kikaraage.Juno` and a live instance
entry under `/run/user/<uid>/.flatpak/<instance>/info`. Verified unique names
are cached until `NameOwnerChanged` removes them.

This checks the app identity and live instance, not the deployment signature.
A platform-level signed-deployment check is stronger and remains out of scope
here; a different locally installed app with the same app id could pass.

## What was verified

With the helper installed and a session bus, an unsigned native caller is
refused with `io.github.kikaraage.JunoHost1.Refused`, while the installed Juno
Flatpak started with `--talk-name=io.github.kikaraage.JunoHost1` receives a
live snapshot. The exact client probe is `tests/host_helper_runtime.py`.

Not covered here: deployment signature verification, journal rotation or
boot-ID change during a helper sample, and concurrent callers beyond the
single-flight guard.
