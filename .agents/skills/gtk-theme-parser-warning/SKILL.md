---
name: gtk-theme-parser-warning
description: Decide whether a Gtk-WARNING "Theme parser error: Failed to import ... custom-accent.css" is a Juno defect or an inherited host theme, and fix only the real cases. Use when a Flatpak launch prints a theme parser warning.
---

# A theme parser warning is not a launch failure

**Trigger:** A launch prints `Gtk-WARNING: Theme parser error: gtk.css:4:1-34: Failed to import: Error opening file .../config/gtk-4.0/custom-accent.css: No such file or directory`.

## Read the warning first

It names the app's own config directory:

```
/var/home/<user>/.var/app/io.github.kikaraage.Juno/config/gtk-4.0/custom-accent.css
```

Check whether that directory or file exists at all:

```sh
ls -la ~/.var/app/io.github.kikaraage.Juno/config/gtk-4.0/ 2>&1
```

If the directory is missing, Juno never created it. GTK loads `gtk.css` from the XDG config dirs it can see, and inside the sandbox that includes paths mapped from the host theme. A host theme that `@import`s an accent file of its own produces this warning in every Flatpak that inherits the theme. Juno ships `data/juno.css` and does not write to `config/gtk-4.0/`.

## Do not

- Do not create the missing file to silence the warning. It hides an inheritance problem and adds a file Juno does not own.
- Do not blame the warning for a failure to launch. The warning is emitted during GTK startup and does not stop `do_activate`.

## Do

- Separate the two facts. Report the warning as cosmetic, then diagnose the launch separately: read the exit status, then look for the activation-time crash or the missing session bus described in `lumaui-fix-verification-loop` and `snapshot-cache-shape-compat`.
- If the file is genuinely expected and absent, confirm who should have written it before adding a writer.

## Verify

A launch that prints this warning and still builds `JunoWindow` is the cosmetic case. Prove it by constructing the window under `GLib.idle_add` inside the sandbox (`juno-headless-gtk-harness`) and showing that no exception follows the warning.