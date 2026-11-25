"""Clipboard writes for Juno's copy actions."""
from __future__ import annotations

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GObject  # noqa: E402


def write_text(value: str, display: Gdk.Display | None = None) -> bool:
    """Put text on the clipboard; return False when there is no display.

    GdkClipboard.set_text() is no longer introspectable in GTK 4, so Python
    must set a GValue through GdkClipboard.set().
    """
    display = display if display is not None else Gdk.Display.get_default()
    if display is None:
        return False
    content = GObject.Value()
    content.init(GObject.TYPE_STRING)
    content.set_string(value)
    display.get_clipboard().set(content)
    return True
