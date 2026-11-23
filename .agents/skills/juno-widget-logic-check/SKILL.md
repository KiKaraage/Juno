---
name: juno-widget-logic-check
description: Verify GTK widget logic that cannot be unit tested, using a one-off script with the run-app environment. Use when a Juno change adds checkboxes, panels or other widget state and the plain unittest suite cannot import luma_appkit.
---

# Test widget state outside the headless unit suite

**Trigger:** You added widget logic (a panel, checkboxes, a bar chip tooltip) and `python3 -m unittest discover -s tests` cannot cover it.

Plain `python3` has no `luma_appkit` on `sys.path`, so `juno/widgets.py`, `juno/window.py` and the page modules cannot be imported by the unit suite. Keep pure wording and derived values in `juno/states.py`, `juno/model.py` or `juno/derive.py` and test those normally. For the remaining widget logic, run a throwaway script with the same environment as `run-app`:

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

Assert the concrete facts: number of `Gtk.CheckButton`s, their labels and active states, toggling updates the backing dataclass, and `ActionCenter.grown` is a property, not a method. Report this as a functional check, not a screenshot check. See `screenshot-capture` for why grown panels are absent from offscreen PNGs.
