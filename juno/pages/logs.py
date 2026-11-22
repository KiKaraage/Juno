"""Logs: a noise leaderboard and an event timeline, not an endless stream."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, CountBadge, Inset, ListEmptyState  # noqa: E402

from ..model import LogEntry, LogPattern, Snapshot  # noqa: E402
from ..widgets import (Item, column, fact_line, facts, format_time, heading,  # noqa: E402
                       item_row, pill, row, select_list, text)
from ..states import pattern_caption  # noqa: E402
from .base import Page, busy, matches, note  # noqa: E402


class LogsPage(Page):
    key = "logs"
    title = "Logs Analysis"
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

    @staticmethod
    def _entry_row(entry: LogEntry) -> Gtk.Widget:
        """One line of the log-entry timeline: time, level, unit, message."""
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
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        items = self.items(snapshot, query, filter)
        entries = [e for e in snapshot.logs
                   if not query or matches(query, e.message, e.unit, e.identifier)]
        if filter == "errors":
            entries = [e for e in entries if e.error]
        top = max((int(item.meta[:-1]) for item in items
                   if item.meta.endswith("×")), default=0)

        section = column(6)
        section.append(heading("Message patterns", len(items)))
        caption = pattern_caption(len(items), len(entries), top)
        if caption:
            section.append(text(caption, "caption", muted=True))
        section.append(select_list(items, self._pick, selected, item_row,
                                   label="Log patterns", key="logs-patterns",
                                   empty_text=note("patterns", snapshot)))
        page.append(Card(child=section))

        live = column(6)
        entries_heading = heading("Log entries", len(entries))
        if busy():
            entries_heading.append(pill("Refreshing", "busy"))
        if any(s.sampled for s in snapshot.sources
               if s.name in ("journalctl", "*.log files")):
            sampled_pill = pill("Sampled", "warn")
            sampled_pill.set_valign(Gtk.Align.CENTER)
            entries_heading.append(sampled_pill)
        live.append(entries_heading)
        live.append(text("Newest first, from a bounded read window.",
                         "caption", muted=True))
        well = Inset(padding="list")
        for entry in entries[:24]:
            well.append(self._entry_row(entry))
        if not entries:
            well.append(ListEmptyState(note("entries", snapshot)))
        live.append(well)
        page.append(Card(child=live))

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
