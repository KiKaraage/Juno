"""Juno application entry point.

The window is created here; the GTK main loop and the optional screenshot hook
used during visual verification live here too.
"""
from __future__ import annotations

import os
import sys

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")

from gi.repository import Adw, GLib, Graphene, Gtk  # noqa: E402

from . import APP_ID  # noqa: E402
from .window import PAGES, JunoWindow  # noqa: E402


class JunoApp(Adw.Application):
    def __init__(self) -> None:
        GLib.set_application_name("Juno")
        super().__init__(application_id=APP_ID)
        self.window: JunoWindow | None = None

    def do_activate(self) -> None:
        if self.window is None:
            self.window = JunoWindow(self)
        size_from_env(self.window)
        self.window.present()
        maybe_screenshot(self.window)


def size_from_env(window: Gtk.Window) -> None:
    """Pin the window size for reproducible local screenshots."""
    width = os.environ.get("JUNO_WIDTH")
    height = os.environ.get("JUNO_HEIGHT")
    if width and height:
        window.set_size_request(int(width), int(height))
        window.set_default_size(int(width), int(height))


def screenshot(window: Gtk.Window, path: str) -> None:
    """Render our own window offscreen (used only for local visual checks)."""
    width, height = window.get_width(), window.get_height()
    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(window).snapshot(snapshot, width, height)
    node = snapshot.to_node()
    if node is None:
        return False
    texture = window.get_renderer().render_texture(
        node, Graphene.Rect().init(0, 0, width, height)
    )
    texture.save_to_png(path)
    return True


def maybe_screenshot(window: JunoWindow) -> None:
    path = os.environ.get("JUNO_SHOT")
    if not path:
        return
    place = os.environ.get("JUNO_PLACE")
    if place:
        window.show_place(place)
    # Dev-only: capture a scoped read without clicking through the bar panels.
    scope = os.environ.get("JUNO_RANGE")
    if scope:
        window._set_range(scope)
    boot = os.environ.get("JUNO_BOOT")
    if boot:
        window._set_boot(boot)
    pattern = os.environ.get("JUNO_PATTERN")
    if pattern:
        match = next((p for p in window.snapshot.patterns
                      if pattern in p.template), None)
        if match is not None:
            window.filter_pattern(match)
    wanted = os.environ.get("JUNO_SELECT")
    if wanted:
        page = next(p for p in PAGES if p.key == window.place)
        for item in page.items(window.snapshot):
            if wanted in (item.key, item.title):
                window.open_detail(item)
                break
    drill = os.environ.get("JUNO_DRILL")
    if drill == "logs":
        window.show_logs_for_selection()
    elif drill == "unit":
        window.show_unit_for_entry()

    def capture():
        screenshot(window, path)
        window.close()
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(int(os.environ.get("JUNO_SHOT_DELAY", "1800")), capture)


def main(argv: list[str] | None = None) -> int:
    app = JunoApp()
    launched = app.run(argv if argv is not None else sys.argv[:])
    if app.window is None and not (app.get_is_registered() and app.get_is_remote()):
        print("Juno: the application never activated, so no window was opened. "
              "Check that a session bus is reachable.", file=sys.stderr)
    return launched
