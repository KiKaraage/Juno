"""Help: the written guide as its own place, below Sources."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gtk  # noqa: E402
from luma_appkit import Card  # noqa: E402

from ..guide import HELP_TOPICS  # noqa: E402
from ..model import Query, Snapshot  # noqa: E402
from ..widgets import Item, bullet, column, text  # noqa: E402
from .base import Page  # noqa: E402


class HelpPage(Page):
    key = "help"
    title = "Help"
    icon = "circle-help"
    filters = ()

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        return []

    def render(self, snapshot: Snapshot, query: Query,
               selected: Item | None) -> Gtk.Widget:
        page = column(14)
        intro = column(8)
        intro.append(text("How Juno works", "title-1"))
        intro.append(text(
            "Short answers about journal records, fields, systemd report, ranges, permissions, search and export in Juno.",
            "body", muted=True, wrap=True))
        page.append(intro)
        for title, points in HELP_TOPICS:
            section = column(8)
            section.append(text(title, "title-2"))
            for point in points:
                section.append(bullet(point))
            page.append(Card(child=section))
        return page

    def details(self, snapshot: Snapshot, selected: Item | None) -> Gtk.Widget:
        return text("Help has no selectable records.", "body", muted=True)
