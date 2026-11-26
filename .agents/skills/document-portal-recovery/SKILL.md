---
name: document-portal-recovery
description: Restore the Flatpak document portal FUSE mount and keep private D-Bus sessions from unmounting it. Use when bwrap reports a missing /run/user/1000/doc/by-app/<app-id> path and breaks Flatpak launches.
---

# A private D-Bus session can unmount every Flatpak's document directory

**Trigger:** `flatpak run`, `luma lint` or another installed app fails before it starts with `bwrap: Can't find source path /run/user/1000/doc/by-app/<app-id>: No such file or directory`.

## Lesson

Flatpak binds `by-app/<app-id>` from the document portal FUSE mount at `$XDG_RUNTIME_DIR/doc` into the sandbox. When that mount is gone, all apps fail at once. A second `xdg-document-portal` started on a `dbus-run-session` bus with the shared runtime dir runs `fusermount3 -u -z` on the host mount and removes it when the private session exits ([flatpak/xdg-desktop-portal#2140](https://github.com/flatpak/xdg-desktop-portal/issues/2140)). The host service can still report `active (running)`, because a lazy unmount does not wake it on libfuse 3.17.

Do not create `by-app/<app-id>` with `mkdir -p`. That writes a stale directory to tmpfs below the missing mount and hides the failure without restoring document access.

## Verify

1. `findmnt -rn -T "$XDG_RUNTIME_DIR/doc" -o FSTYPE` prints `fuse.portal` when healthy; `tmpfs` means the mount is gone.
2. Restart with `systemctl --user restart xdg-document-portal.service`, confirm the mount returns, then rerun the failed command.
3. Give each private session its own runtime dir: `runtime=$(mktemp -d /tmp/juno-bus.XXXXXX); XDG_RUNTIME_DIR="$runtime" dbus-run-session -- <command>; rm -rf "$runtime"`. An alternative is `bwrap --bind / / --dev-bind /dev /dev --die-with-parent -- dbus-run-session -- <command>`.
