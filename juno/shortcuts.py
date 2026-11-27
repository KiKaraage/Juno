"""The Keyboard Shortcuts dialog: live commands as LumaUI-styled rows."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gtk  # noqa: E402
from luma_appkit import Card, IconOnlyButton, Inset, LayerHost  # noqa: E402

from .guide import shortcut_rows  # noqa: E402
from .widgets import column, row, text  # noqa: E402


def _keys(value: str) -> Gtk.Box:
    """The keycaps at the end of one shortcut row."""
    keys = row(4)
    keys.add_css_class("juno-shortcut-keys")
    keys.set_halign(Gtk.Align.END)
    keys.set_valign(Gtk.Align.CENTER)
    for part in (piece.strip() for piece in value.split("+")):
        if not part:
            continue
        cap = Gtk.Box(valign=Gtk.Align.CENTER)
        cap.add_css_class("juno-shortcut-key")
        cap.append(text(part, "label", muted=True))
        keys.append(cap)
    return keys


def _shortcut_row(label: str, value: str) -> Gtk.Box:
    """One command and its keys in a single quiet row."""
    line = row(12)
    line.add_css_class("juno-shortcut-row")
    name = text(label, "body")
    name.set_hexpand(True)
    line.append(name)
    line.append(_keys(value))
    return line


def _card(registry) -> tuple[Card, IconOnlyButton]:
    header = row(8)
    title = text("Keyboard Shortcuts", "title-1")
    title.set_hexpand(True)
    title.label.set_halign(Gtk.Align.START)
    title.label.set_xalign(0.0)
    header.append(title)
    close = IconOnlyButton("x", "Close")
    header.append(close)

    content = column(16)
    content.append(header)
    rows = shortcut_rows(registry)
    if rows:
        well = Inset(padding="list")
        for label, value in rows:
            well.append(_shortcut_row(label, value))
        content.append(well)
    else:
        content.append(text("No shortcuts are registered.", "body", muted=True))
    card = Card(child=content, padded=True)
    card.add_css_class("lumaui-dialog")
    return card, close


def show_shortcuts(window: Gtk.Widget, registry) -> None:
    card, close = _card(registry)
    handle = LayerHost.window_host(window).present_modal(card, initial_focus=close)
    close.connect("clicked", lambda *_: handle.close())
