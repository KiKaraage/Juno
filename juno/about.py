"""Juno's About view, composed from LumaUI parts in a modal card."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gtk  # noqa: E402
from luma_appkit import Button, Card, IconOnlyButton, LayerHost, Toast  # noqa: E402

from . import APP_ID  # noqa: E402
from .build_info import display_version, local_build_date  # noqa: E402
from .clipboard import write_text  # noqa: E402
from .paths import icon_path  # noqa: E402
from .widgets import column, row, text  # noqa: E402

DESCRIPTION = "An insightful dashboard for your system & app logs"


def _spacer(height: int) -> Gtk.Box:
    return Gtk.Box(height_request=height)


def _card() -> tuple[Card, Button, IconOnlyButton]:
    header = row(0)
    header.set_halign(Gtk.Align.END)
    close = IconOnlyButton("x", "Close")
    header.append(close)

    identity = column(6)
    image = Gtk.Image.new_from_file(str(icon_path(APP_ID + ".svg")))
    image.set_pixel_size(64)
    image.set_halign(Gtk.Align.CENTER)
    identity.append(image)
    name = text("Juno", "title-1")
    name.set_halign(Gtk.Align.CENTER)
    identity.append(name)
    developer = text("KiKaraage", "body", muted=True)
    developer.set_halign(Gtk.Align.CENTER)
    identity.append(developer)
    identity.append(_spacer(8))
    version = Button(display_version(), variant="fill", size="sm")
    version.set_halign(Gtk.Align.CENTER)
    version.set_tooltip_text("Copy version")
    identity.append(version)

    details = column(4)
    description = text(DESCRIPTION, "body", wrap=True)
    description.set_halign(Gtk.Align.CENTER)
    description.label.set_xalign(0.5)
    details.append(description)
    built = text("Built " + local_build_date(), "caption", muted=True)
    built.set_halign(Gtk.Align.CENTER)
    built.label.set_xalign(0.5)
    details.append(built)

    content = column(0)
    content.append(header)
    content.append(_spacer(16))
    content.append(identity)
    content.append(_spacer(24))
    content.append(details)
    content.append(_spacer(16))
    card = Card(child=content, padded=True)
    card.add_css_class("lumaui-dialog")
    return card, version, close


def _copy_version(window: Gtk.Widget) -> None:
    if not write_text(display_version()):
        return
    host = getattr(window, "host", None)
    if host is not None:
        Toast.show(host, "Version copied", kind="done")


def show_about(window: Gtk.Widget) -> None:
    card, version, close = _card()
    handle = LayerHost.window_host(window).present_modal(card, initial_focus=close)
    version.connect("clicked", lambda *_: _copy_version(window))
    close.connect("clicked", lambda *_: handle.close())
