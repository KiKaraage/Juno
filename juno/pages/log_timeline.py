"""Logs Timeline: raw records in a bounded, ranged read window."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, Inset, ListEmptyState  # noqa: E402

from ..model import LogEntry, Snapshot  # noqa: E402
from ..widgets import Item, column, format_time, heading, pill, row, text  # noqa: E402
from .base import Page, busy, matches, note  # noqa: E402


class LogsTimelinePage(Page):
    key = "logs-timeline"
    title = "Logs Timeline"
    icon = "history"
    filters = (("all", "Everything", "list"),
               ("errors", "Errors", "triangle-alert"))

    def items(self, snapshot: Snapshot, query: str = "", filter: str = "all") -> list[Item]:
        result = []
        for entry in snapshot.logs:
            if filter == "errors" and not entry.error:
                continue
            if not matches(query, entry.message, entry.unit, entry.identifier):
                continue
            key = entry.cursor or "%s:%s:%s" % (entry.unit, entry.t, entry.message[:24])
            result.append(Item("entry", key, entry.message, entry.unit,
                               format_time(entry.t),
                               "bad" if entry.error else "good"))
        return result

    @staticmethod
    def _entry_row(entry: LogEntry) -> Gtk.Widget:
        line = row(10)
        line.add_css_class("juno-log-entry")
        line.append(text(format_time(entry.t), "caption", muted=True))
        level = "ERROR" if entry.priority <= 3 else "WARN" if entry.priority <= 4 else "INFO"
        tone = "bad" if entry.priority <= 3 else "warn" if entry.priority <= 4 else "good"
        flag = text(level, "label", muted=(entry.priority > 4))
        flag.label.set_size_request(40, -1)
        flag.add_css_class("juno-log-level")
        flag.add_css_class(tone)
        line.append(flag)
        unit = text(entry.unit or entry.identifier or "system", "caption", muted=True)
        unit.label.set_size_request(120, -1)
        line.append(unit)
        message = text(entry.message, "body")
        message.set_hexpand(True)
        message.label.set_ellipsize(Pango.EllipsizeMode.END)
        message.label.set_tooltip_text(entry.message)
        line.append(message)
        return line

    def render(self, snapshot: Snapshot, query: str, filter: str,
               selected: Item | None) -> Gtk.Widget:
        entries = [e for e in snapshot.logs
                   if not query or matches(query, e.message, e.unit, e.identifier)]
        if filter == "errors":
            entries = [e for e in entries if e.error]

        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        section = column(6)
        heading_line = heading("Logs Timeline", len(entries))
        if busy():
            heading_line.append(pill("Refreshing", "busy"))
        if any(s.sampled for s in snapshot.sources
               if s.name in ("journalctl", "*.log files")):
            sampled = pill("Sampled", "warn")
            sampled.set_valign(Gtk.Align.CENTER)
            heading_line.append(sampled)
        section.append(heading_line)
        section.append(text("Newest first, from a bounded read window.",
                            "caption", muted=True))
        well = Inset(padding="list")
        for entry in entries[:24]:
            well.append(self._entry_row(entry))
        if not entries:
            well.append(ListEmptyState(note("entries", snapshot)))
        section.append(well)
        page.append(Card(child=section))
        return page

    def details(self, snapshot: Snapshot, selected: Item | None) -> Gtk.Widget:
        body = column(10)
        body.append(text("Select a timeline record to see its facts.", "body", muted=True))
        return body
