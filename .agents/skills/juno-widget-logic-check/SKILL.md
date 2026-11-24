---
name: juno-widget-logic-check
description: Verify GTK widget logic that cannot be unit tested, using a one-off script with the run environment. Use when a Juno change adds checkboxes, panels or other widget state and the plain unittest suite cannot import luma_appkit.
---

# Test widget state outside the headless unit suite

**Trigger:** You added widget logic (a panel, checkboxes, a bar chip tooltip) and `python3 -m unittest discover -s tests` cannot cover it.

Plain `python3` has no `luma_appkit` on `sys.path`, so `juno/widgets.py`, `juno/window.py` and the page modules cannot be imported by the unit suite. Keep pure wording and derived values in `juno/states.py`, `juno/model.py` or `juno/derive.py` and test those normally. For the remaining widget logic, run a throwaway script with the same environment as `run`:

```sh
DISPLAY=:0 \
LD_LIBRARY_PATH=/var/home/ki/.local/lib \
GI_TYPELIB_PATH=/var/home/ki/.local/lib/girepository-1.0 \
PYTHONPATH=/var/home/ki/repo/juno:/var/home/ki/repo/luma/src/luma-platform/appkit:/var/home/ki/repo/juno/src \
LUMA_FONT_DIRS=/var/home/ki/repo/luma/src/luma-platform/appkit/fonts \
LUMA_FONT_NAME="Figtree 11" python3 /tmp/opencode/check_widget.py
```

Construct `Adw.Application(application_id="io.github.kikaraage.Juno.check")` and `JunoWindow(app)` directly. GTK prints `GApplication::startup` and menubar CRITICALs in this harness; they are harness noise, not app defects. Walk children with `get_first_child()` / `get_next_sibling()`, since GTK4 has no `get_n_children()`.

Harness details that cost time to rediscover:

- To count `Gtk.ListBox` rows, walk direct children. `descendants()` also yields every cell and breaks the count.
- A `TypeLabel` has `get_size_request()`, not `get_width_request()`; index the returned tuple for the width request.
- To simulate a tier change, set `window._drawn_tier = "phone"` and call `clear_list_cache()`. The window does both in `_render()` when `content_narrow` flips; a harness that skips the clear keeps wide cached rows.
- Do not name an `Adw.Application` subclass method `run`. It shadows `Application.run(argv)`, so a callback passed to `GLib.timeout_add` receives the wrong argument. Name it `_run_bench` or similar.
- `widget.translate_coordinates(dest, 0, 0)` returns two values in this binding, though older docs show three. Handle both shapes instead of unpacking three.
- `Gtk.Widget.do_snapshot(window, snapshot)` is not callable the way the vfunc name suggests. For an offscreen render use `Gtk.WidgetPaintable`; see `luma-scroll-lag-diagnosis` for the settle and warm-up it needs.
- The host GTK binding has no `Gtk.Widget.toggle_css_class()`. Use a pair of `add_css_class()` / `remove_css_class()` calls; `toggle_css_class()` fails at runtime with `AttributeError` even though newer GTK docs list it.
- `Gtk.Button.clicked()` is absent in this binding; `do_clicked()` is not a usable replacement. Activate a button with `button.emit("clicked")` instead.
- To exercise `SidebarToggle` drawer behaviour, present the window and pump `GLib.MainContext.default()` until it is idle. Without a root window, `window_width()` is zero and the sidebar never moves into the drawer. `Gtk.events_pending()` and `Gtk.main_iteration()` are also absent here.

Assert the concrete facts: number of `Gtk.CheckButton`s, their labels and active states, toggling updates the backing dataclass, and `ActionCenter.grown` is a property, not a method. Report this as a functional check, not a screenshot check. See `screenshot-capture` for why grown panels are absent from offscreen PNGs.
