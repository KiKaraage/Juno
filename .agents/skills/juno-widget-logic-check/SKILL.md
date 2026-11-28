---
name: juno-widget-logic-check
description: Verify GTK widget logic that cannot be unit tested, using a one-off script with the run environment. Use when a Juno change adds checkboxes, panels or other widget state and the plain unittest suite cannot import luma_appkit.
---

# Test widget state outside the headless unit suite

**Trigger:** You added widget logic (a panel, checkboxes, a bar chip tooltip) and `python3 -m unittest discover -s tests` cannot cover it.

Use the environment, private bus, widget inspection rules and offscreen snapshot rules in `juno-headless-gtk-harness`. That skill sets up the one-off `run` environment needed to import `luma_appkit` and construct `JunoWindow`; the checks below assume it.

Keep pure wording and derived values in `juno/states.py`, `juno/model.py` or `juno/derive.py` and test those with the unit suite. Only the widget logic belongs in this harness.

Construct `Adw.Application(application_id="io.github.kikaraage.Juno.check")` and `JunoWindow(app)` directly, then assert the concrete facts: number of `Gtk.CheckButton`s, their labels and active states, toggling updates the backing dataclass, and `ActionCenter.grown` is a property, not a method. Report this as a functional check, not a screenshot check. See `screenshot-capture` for why grown panels are absent from offscreen PNGs.

## A source-contract test cannot prove a widget call

A `unittest` that greps `juno/widgets.py` for `Gtk.Grid(column_spacing=10)` passes while `Gtk.Grid.attach()` still raises `TypeError: attach() takes exactly 6 arguments (4 given)` on the first render, because attach needs `(child, column, row, width, height)`. The detail page then stays blank and the capture looks like a navigation bug. Construct the widget in the harness, or add a narrow assertion for the full call shape, whenever a change touches a widget constructor or a vfunc signature.

## Record a grown panel's rows

`ActionCenter.grow()` state never appears in an offscreen PNG. To check which row is marked current, replace `juno.window.PanelRow` with a subclass that appends `(label, current)` before calling `super().__init__`, then call the panel builder and print the records. This proves the panel built and which filter it marked, without a screenshot.
