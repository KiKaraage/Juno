"""Logs: a noise leaderboard and an event timeline, not an endless stream."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
from luma_appkit import Card, ListEmptyState  # noqa: E402

from ..derive import pattern_occurrences  # noqa: E402
from ..model import LogPattern, Snapshot  # noqa: E402
from ..widgets import (Item, column, facts, format_time, heading,  # noqa: E402
                       is_narrow, pill, row, select_list, table_line, table_rows, text)
from ..states import HeaderAction, cap_note, header_subtitle, pattern_caption  # noqa: E402
from .base import Page, busy, copy_details_action, matches, note, refresh_action  # noqa: E402


def _pattern_columns() -> list[tuple[str, int, str]]:
    """Pattern table columns; time columns move to details on a narrow island."""
    if is_narrow():
        return [("Message pattern", 130, "row-title"), ("Count", 48, "numeric"),
                ("Errors", 48, "numeric"), ("Ratio", 48, "numeric")]
    return [("Message pattern", 260, "row-title"), ("Count", 56, "numeric"),
            ("Errors", 56, "numeric"), ("Ratio", 56, "numeric"),
            ("First", 72, "caption"), ("Last", 72, "caption")]


def _occurrence_columns() -> list[tuple[str, int, str]]:
    if is_narrow():
        return [("Time", 64, "caption"), ("Level", 48, "caption"),
                ("Unit", 84, "row-title"), ("Message", 120, "row-title")]
    return [("Time", 80, "caption"), ("Level", 56, "caption"),
            ("Unit", 160, "row-title"), ("Message", 240, "row-title")]


class LogsPage(Page):
    key = "logs"
    title = "Logs Analysis"
    icon = "file-text"
    filters = (("all", "Everything", "list"),
               ("errors", "Errors", "triangle-alert"),
               ("attention", "High error rate", "circle-alert"))

    def header(self, snapshot: Snapshot, selected: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("logs", snapshot)
        return subtitle, (refresh_action(), copy_details_action(selected is not None))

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
                               pattern.unit, "%d×" % pattern.count,
                               self._tone(pattern), data=pattern))
        return result

    @staticmethod
    def _pattern_row(pattern: LogPattern) -> Gtk.Widget:
        line = table_line(_pattern_columns(),
                          [pattern.template, pattern.count, pattern.errors,
                           "%.0f%%" % (pattern.ratio * 100),
                           format_time(pattern.first_seen), format_time(pattern.last_seen)])
        title = line.get_first_child()
        if title is not None:
            title.set_tooltip_text(pattern.unit + "\n" + pattern.template)
        return line

    def render(self, snapshot: Snapshot, query: str, filter: str,
               selected: Item | None) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        items = self.items(snapshot, query, filter)
        patterns = [item.data for item in items if isinstance(item.data, LogPattern)]
        occurrences = sum(pattern.count for pattern in patterns)
        top = max((pattern.count for pattern in patterns), default=0)

        def render_item(item: Item) -> Gtk.Widget:
            if isinstance(item.data, LogPattern):
                return self._pattern_row(item.data)
            return text(item.title, "body")

        section = column(6)
        section.append(heading("Message patterns", len(items)))
        caption = pattern_caption(len(items), occurrences, top)
        if caption:
            section.append(text(caption, "caption", muted=True))
        section.append(select_list(
            items, self._pick, selected, render_item, label="Log patterns",
            key="logs-patterns",
            header=table_line(_pattern_columns(),
                              ("",) * len(_pattern_columns()), head=True),
            empty_text=note("patterns", snapshot)))
        page.append(Card(child=section))

        timeline = column(6)
        highlights_heading = heading("Event highlights", len(snapshot.timeline))
        if busy():
            highlights_heading.append(pill("Refreshing", "busy"))
        timeline.append(highlights_heading)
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
            events.append(ListEmptyState(note("timeline", snapshot)))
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
        pattern = (selected.data if isinstance(selected.data, LogPattern) else
                   next((p for p in snapshot.patterns if p.template == selected.key), None))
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
        shown, total = pattern_occurrences(pattern, snapshot.logs)
        section = column(6)
        section.append(heading("Occurrences in this window", total))
        if shown:
            section.append(table_rows(_occurrence_columns(), [
                [format_time(entry.t), entry.level, entry.unit, entry.message]
                for entry in shown]))
        else:
            section.append(text("No occurrences in the current read window.",
                                "body", muted=True))
        cap = cap_note(len(shown), total, "occurrences")
        if cap:
            section.append(text(cap, "caption", muted=True))
        body.append(Card(child=section))
        return body
