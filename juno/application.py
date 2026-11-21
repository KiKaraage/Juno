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
from .window import JunoWindow  # noqa: E402


class JunoApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID)
        self.window: JunoWindow | None = None

    def do_activate(self) -> None:
        if self.window is None:
            self.window = JunoWindow(self)
        self.window.present()
        maybe_screenshot(self.window)


def screenshot(window: Gtk.Window, path: str) -> None:
    """Render our own window offscreen (used only for local visual checks)."""
    width, height = window.get_width(), window.get_height()
    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(window).snapshot(snapshot, width, height)
    texture = window.get_renderer().render_texture(
        snapshot.to_node(), Graphene.Rect().init(0, 0, width, height)
    )
    texture.save_to_png(path)


def maybe_screenshot(window: JunoWindow) -> None:
    path = os.environ.get("JUNO_SHOT")
    if not path:
        return
    width = int(os.environ.get("JUNO_WIDTH", "1024"))
    height = int(os.environ.get("JUNO_HEIGHT", "760"))
    window.set_default_size(width, height)

    def capture():
        screenshot(window, path)
        window.close()
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(int(os.environ.get("JUNO_SHOT_DELAY", "1800")), capture)


def main(argv: list[str] | None = None) -> int:
    return JunoApp().run(argv if argv is not None else sys.argv[:])
