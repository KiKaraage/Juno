---
name: juno-headless-gtk-harness
description: Run one-off GTK4 and JunoWindow scripts with the local appkit environment, a private D-Bus session and reliable offscreen snapshots. Use before importing luma_appkit outside the Flatpak, when a widget script cannot see a display, or when an offscreen snapshot returns no node or renders stale content.
---

# Build the harness once, then reuse it

**Trigger:** A one-off script needs to import `luma_appkit` or construct `JunoWindow` outside the Flatpak, or an offscreen capture renders nothing, hangs, or differs from the live window.

## Environment

Plain `python3` has no `luma_appkit` on `sys.path`, so `juno/widgets.py`, `juno/window.py` and the page modules cannot be imported by the unit suite. Keep pure wording and derived values in `juno/states.py`, `juno/model.py` or `juno/derive.py` and test those normally. For the remaining widget logic, save a throwaway script in a temporary folder (`$harness` below) and run it with the same environment as `run`:

```sh
DISPLAY=:0 \
LD_LIBRARY_PATH=/var/home/ki/.local/lib \
GI_TYPELIB_PATH=/var/home/ki/.local/lib/girepository-1.0 \
PYTHONPATH=/var/home/ki/repo/juno:/var/home/ki/repo/luma/src/luma-platform/appkit:/var/home/ki/repo/juno/src \
LUMA_FONT_DIRS=/var/home/ki/repo/luma/src/luma-platform/appkit/fonts \
LUMA_FONT_NAME="Figtree 11" python3 "$harness/check_widget.py"
```

Put the **repo root** on `sys.path`, not `src/`. The `juno/` package is at the root and `src/` holds only `main.py`. Running `python3 -m juno` from the root hides this because the interpreter adds the working directory. For the installed Flatpak half, put `/app/share/io.github.kikaraage.Juno` on `PYTHONPATH` instead.

Construct `Adw.Application(application_id="io.github.kikaraage.Juno.check")` and `JunoWindow(app)` directly. GTK prints `GApplication::startup` and menubar CRITICALs in this harness; they are harness noise, not app defects. GTK4 has no `Gtk.main()`; drive timeouts with `GLib.MainLoop().run()`.

Do not name an `Adw.Application` subclass method `run`. It shadows `Application.run(argv)`, so a callback passed to `GLib.timeout_add` receives the wrong argument. Name it `_run_bench` or similar.

## Private bus

Use an isolated session so a second launch cannot forward `activate` to a user's live window and so a private document portal cannot unmount the host doc mount:

```sh
runtime=$(mktemp -d /tmp/juno-shot.XXXXXX)
XDG_RUNTIME_DIR="$runtime" DISPLAY=:0 dbus-run-session -- env ... python3 script.py
rm -rf "$runtime"
```

Private-bus warnings about a11y and `org.freedesktop.systemd1` are noise. A `bwrap` error naming `doc/by-app` is not: see `document-portal-recovery`.

## Widget inspection

- Walk `Gtk.ListBox` rows with `get_first_child()` / `get_next_sibling()`. `descendants()` also yields every cell and breaks the count.
- `TypeLabel` has `get_size_request()`, not `get_width_request()`; index the returned tuple for the width request.
- `widget.translate_coordinates(dest, 0, 0)` returns two values in this binding, though older docs show three. Handle both shapes.
- The host GTK binding has no `Gtk.Widget.toggle_css_class()`. Use a pair of `add_css_class()` / `remove_css_class()` calls.
- To simulate a tier change, set `window._drawn_tier = "phone"` and call `clear_list_cache()`. The window does both in `_render()` when `content_narrow` flips; a harness that skips the clear keeps wide cached rows. See `juno-keyed-listings`.
- Hardware sections are `Card` widgets, not `select_list` rows. They open detail via a regular `Gtk.Button(label="View details")` on the right edge of a heading row that carries title, `CountBadge` and optional `StatusPill` on the left. The table of occurrences lives inside an `Inset(padding="list")` well containing a `juno-table` box with a caption header row. No `GestureClick` on message rows; only the heading button opens detail. See `juno-selectable-table-rows` for the `select_list` counterpart.

## Offscreen snapshots

`Gtk.Widget.do_snapshot(window, snapshot)` is not callable the way the vfunc name suggests. Use `Gtk.WidgetPaintable.new(window).snapshot()` followed by `snapshot.to_node()`.

- `to_node()` returns **no node** when no frame has been presented. `adjustment.set_value()` invalidates the paintable, so each tick needs a bounded settle: a nested `GLib.MainLoop` released by `GLib.timeout_add(settle_ms, loop.quit)`. Do not use `while Gtk.events_pending(): Gtk.main_iteration()`, because each redraw queues another frame and the loop never exits.
- `Gtk.Widget.add_tick_callback()` never fires in this headless `dbus-run-session` setup. Do not build a harness around frame callbacks.
- Warm up with one render before sampling and only append a sample when `to_node()` produced a node. Report the successful `rendered` count, and label a run with partial renders `unmeasured`. One lucky full run is a single observation, not a baseline.
- `GSK_RENDERER=cairo` makes offscreen snapshots much more reliable in the Flatpak than the default `VulkanRenderer`. Use the same renderer on both sides and record its name.
- A large live tree, such as the uncapped Inventory at roughly 8 000 descendant widgets, returns no render node on either renderer. Report row and widget counts separately and name the timing unmeasured.
- Add a watchdog timeout that prints an `unmeasured` line and quits, so a stuck harness cannot silently consume a session.
- `Gtk.WidgetPaintable` renders the window's own widget tree. State set by `ActionCenter.grow()` does not appear in the PNG. Inspect grown panels directly in a script and say in the handoff that no screenshot of the open panel exists.
- Reuse `juno.application.screenshot(window, path)` instead of building a `Gtk.Snapshot` by hand, and keep `DISPLAY` and the appkit font env from `./run`.

## Verify

Confirm the app id is the `.check` one, that no `luma_appkit` import error appears, and that a mapped window produces a PNG or a render node before trusting the harness output. Keep harnesses in temporary folders; they are ephemeral, not unit-suite files.
