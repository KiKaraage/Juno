---
name: juno-widget-logic-check
description: Verify GTK widget logic that cannot be unit tested, using a one-off script with the run environment. Use when a Juno change adds checkboxes, panels or other widget state and the plain unittest suite cannot import luma_appkit.
---

# Test widget state outside the headless unit suite

**Trigger:** You added widget logic (a panel, checkboxes, a bar chip tooltip) and `python3 -m unittest discover -s tests` cannot cover it.

Use the environment, private bus, widget inspection rules and offscreen snapshot rules in `juno-headless-gtk-harness`. That skill sets up the one-off `run` environment needed to import `luma_appkit` and construct `JunoWindow`; the checks below assume it.

Keep pure wording and derived values in `juno/states.py`, `juno/model.py` or `juno/derive.py` and test those with the unit suite. Only the widget logic belongs in this harness.

Construct `Adw.Application(application_id="io.github.kikaraage.Juno.check")` and `JunoWindow(app)` directly, then assert the concrete facts: number of `Gtk.CheckButton`s, their labels and active states, toggling updates the backing dataclass, and `ActionCenter.grown` is a property, not a method. Report this as a functional check, not a screenshot check. See `screenshot-capture` for why grown panels are absent from offscreen PNGs.
