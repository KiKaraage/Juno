---
name: flatpak-host-helper
description: Wire live host data into a sandboxed Flatpak with one session-bus talk-name and a bounded, resource-limited host helper. Use when a Flatpak cannot reach journal/systemd/cgroup, when broad filesystem or system-bus permissions are proposed, or when a D-Bus helper never gets activated.
---

# One talk-name, one bounded snapshot

**Trigger:** an installed Flatpak shows every provider unavailable; a direct
bind is refused because Flatpak reserves `/usr`; someone proposes
`--filesystem=host` or the host system bus to fix it.

## Lesson

- Measure reach first with `flatpak run` overrides, one permission at a time.
  Record what each one opens and what stays closed.
- Mirror luma-monitor: the client grants only `--talk-name=<helper bus name>`.
  Keep the base `finish-args`; add no filesystem or system-bus permission.
- Put the wire format in the app package so both sides share it. Return one
  JSON snapshot with a schema and a byte ceiling. Run the app's own pure
  collector on the host so parsing exists in one place. No host paths or
  commands cross the bus.
- Validate the caller by uid/pid, `.flatpak-info` app id and live instance;
  cache verified unique names and drop them on `NameOwnerChanged`. Say plainly
  that this is not deployment-signature verification.
- Install a D-Bus activation file and a systemd user unit with `MemoryMax`,
  `TasksMax`, `CPUWeight`, `NoNewPrivileges`, `RestrictAddressFamilies` and
  `RestrictSUIDSGID`; run `systemctl --user daemon-reload` once.
- Call the method directly. Never gate on `NameHasOwner`: D-Bus activation
  starts the helper only when the method is called, so an availability check
  on a fresh bus always says no.
- On failure, fall back to the local collector and add an `Unavailable`
  `SourceStatus` carrying the error. The place must still render honestly.

## Verify

- An unsigned native caller must be refused with `<bus>.Refused`.
- The Flatpak caller must get a live snapshot with real counts; every place
  must render with no Python error. Capture the Sources place with the helper
  active and confirm the helper status is shown.
- Remove the activation file and re-capture: the app must fall back to
  `demo`/`partial` with the helper marked `Unavailable` and no failure toast.
- Record the exact commands, the counts observed, and what stayed unmeasured
  (IPC cost, concurrency, rotation, signature verification).
