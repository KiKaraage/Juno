"""Logs: a noise leaderboard and an event timeline, not an endless stream."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
from luma_appkit import Card, CountBadge  # noqa: E402

from ..model import LogPattern, Snapshot  # noqa: E402
from ..widgets import (Item, column, fact_line, facts, format_time, heading,  # noqa: E402
                       item_row, pill, row, select_list, text)
from .base import Page, matches  # noqa: E402


class LogsPage(Page):
    key = "logs"
    title = "Logs"
    icon = "file-text"
    filters = (("all", "Everything", "list"),
               ("errors", "Errors", "triangle-alert"),
               ("attention", "High error rate", "circle-alert"))

    @staticmethod
    def _tone(pattern: LogPattern) -> str:
        if pattern.ratio > 0.5:
            return "bad"
        if pattern.ratio:
            return "warn"
        return "good"

    def items(self, snapshot: Snapshot, query: str = "", filter: str = "all") -> list[Item]:
        result = []
        for pattern in snapshot.patterns:
            if filter == "errors" and not pattern.errors:
                continue
            if filter == "attention" and pattern.ratio <= 0.5:
                continue
            if filter == "running":
                continue
            if not matches(query, pattern.template, pattern.unit):
                continue
            result.append(Item("pattern", pattern.template, pattern.template,
                               pattern.unit, "%d×" % pattern.count, self._tone(pattern)))
        return result

    def render(self, snapshot: Snapshot, query: str, filter: str,
               selected: Item | None) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        section = column(6)
        label = heading("Log noise", len(snapshot.patterns))
        label.append(text("Repeated templates become cards.", "caption", muted=True))
        section.append(label)
        items = self.items(snapshot, query, filter)
        section.append(select_list(items, self._pick, selected, item_row,
                                   label="Log patterns"))
        page.append(Card(child=section))

        timeline = column(6)
        timeline.append(heading("Event timeline", len(snapshot.timeline)))
        events = column(6)
        for event in snapshot.timeline[:16]:
            if query and not matches(query, event.label, event.unit, event.detail):
                continue
            line = row(10)
            line.append(text(format_time(event.t), "caption", muted=True))
            marker = pill(event.kind.title(), "bad" if event.kind in ("avc", "oom") else
                          "warn" if event.kind in ("dns", "unit") else "good")
            marker.set_valign(Gtk.Align.CENTER)
            line.append(marker)
            words = column(2)
            words.append(text(event.label, "row-title"))
            if event.detail:
                words.append(text(event.detail, "row-subtitle", muted=True, wrap=True))
            line.append(words)
            events.append(line)
        if not events.get_first_child():
            events.append(text("No events in this snapshot.", "body", muted=True))
        timeline.append(events)
        page.append(Card(child=timeline))
        return page

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.select(item)

    def details(self, snapshot: Snapshot, selected: Item | None) -> Gtk.Widget:
        body = column(10)
        if selected is None or selected.kind != "pattern":
            body.append(text("Select a repeated message to see its shape.", "body", muted=True))
            return body
        pattern = next((p for p in snapshot.patterns if p.template == selected.key), None)
        body.append(text(selected.title, "title-2", wrap=True))
        if pattern is None:
            return body
        body.append(Card(child=facts([
            ("Unit", pattern.unit),
            ("Occurrences", pattern.count),
            ("Errors", pattern.errors),
            ("Error ratio", "%.0f%%" % (pattern.ratio * 100)),
            ("First seen", format_time(pattern.first_seen)),
            ("Last seen", format_time(pattern.last_seen)),
        ])))
        sample = column(4)
        sample.append(text("Sample", "label", muted=True))
        sample.append(text(pattern.sample, "caption", wrap=True))
        body.append(Card(child=sample))
        return body
