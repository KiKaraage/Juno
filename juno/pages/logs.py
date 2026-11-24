"""Logs: a noise leaderboard and an event timeline, not an endless stream."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, ListEmptyState  # noqa: E402

from ..derive import pattern_occurrences  # noqa: E402
from ..model import LogPattern, Query, Snapshot  # noqa: E402
from ..widgets import (Item, cap_footer, column, facts, format_time, heading,  # noqa: E402
                       is_narrow, pill, row, select_list, table_rows, text,
                       widen_limit)
from ..states import (HeaderAction, cap_note, header_subtitle, pattern_caption,  # noqa: E402
                      pattern_metric_line, query_window_label)
from .base import (Page, busy, copy_details_action, note, refresh_action,  # noqa: E402
                   view_entries_action)

PATTERN_LIMIT = 40
EVENT_LIMIT = 16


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

    def __init__(self) -> None:
        self._limits: dict[str, int] = {}

    def header(self, snapshot: Snapshot, selected: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("logs", snapshot)
        actions = [refresh_action(), copy_details_action(selected is not None)]
        if selected is not None and selected.kind == "pattern":
            actions.append(view_entries_action())
        return subtitle, tuple(actions)

    @staticmethod
    def _tone(pattern: LogPattern) -> str:
        if pattern.ratio > 0.5:
            return "bad"
        if pattern.ratio:
            return "warn"
        return "good"

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        result = []
        for pattern in snapshot.patterns:
            if query.filter == "errors" and not pattern.errors:
                continue
            if query.filter == "attention" and pattern.ratio <= 0.5:
                continue
            if query.filter == "running":
                continue
            if not query.matches(pattern.template, pattern.unit):
                continue
            result.append(Item("pattern", pattern.template, pattern.template,
                               pattern.unit, "%d×" % pattern.count,
                               self._tone(pattern), data=pattern))
        return result

    @staticmethod
    def _pattern_row(pattern: LogPattern) -> Gtk.Widget:
        """A left-aligned template above a right-aligned, caption-sized metric line."""
        body = column(4)
        body.add_css_class("juno-row-card")
        title = text(pattern.template, "row-title", wrap=True)
        title.set_hexpand(True)
        title.label.set_lines(5)
        title.label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        title.label.set_ellipsize(Pango.EllipsizeMode.END)
        title.label.set_tooltip_text(pattern.unit + "\n" + pattern.template)
        body.append(title)
        metrics = text(pattern_metric_line(pattern.count, pattern.errors),
                       "caption", muted=True)
        metrics.set_halign(Gtk.Align.END)
        body.append(metrics)
        return body

    def render(self, snapshot: Snapshot, query: Query,
               selected: Item | None) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        items = self.items(snapshot, query)
        patterns = [item.data for item in items if isinstance(item.data, LogPattern)]
        occurrences = sum(pattern.count for pattern in patterns)
        top = max((pattern.count for pattern in patterns), default=0)
        limit = self._limits.get("logs-patterns", PATTERN_LIMIT)
        shown_items = items[:limit]
        pattern_footer = cap_footer(
            cap_note(len(shown_items), len(items), "patterns"),
            widen_limit(self._limits, "logs-patterns", limit, len(items)),
            remaining=len(items) - len(shown_items))

        def render_item(item: Item) -> Gtk.Widget:
            if isinstance(item.data, LogPattern):
                return self._pattern_row(item.data)
            return text(item.title, "body")

        section = column(6)
        section.append(heading("Message patterns", len(items)))
        caption = pattern_caption(len(items), occurrences, top)
        if caption:
            section.append(text(caption, "caption", muted=True))
        if query.range != "all" or query.boot_id:
            section.append(text(query_window_label(query), "caption", muted=True))
        section.append(select_list(
            shown_items, self._pick, selected, render_item, label="Log patterns",
            key="logs-patterns", empty_text=note("patterns", snapshot)))
        if pattern_footer is not None:
            section.append(pattern_footer)
        page.append(Card(child=section))

        matching_events = [event for event in snapshot.timeline
                           if query.matches(event.label, event.unit, event.detail)]
        event_limit = self._limits.get("logs-events", EVENT_LIMIT)
        shown_events = matching_events[:event_limit]
        event_footer = cap_footer(
            cap_note(len(shown_events), len(matching_events), "events"),
            widen_limit(self._limits, "logs-events", event_limit,
                        len(matching_events)),
            remaining=len(matching_events) - len(shown_events))
        timeline = column(6)
        highlights_heading = heading("Event highlights", len(matching_events))
        if busy():
            highlights_heading.append(pill("Refreshing", "busy"))
        timeline.append(highlights_heading)
        if query.range != "all" or query.boot_id:
            timeline.append(text(query_window_label(query), "caption", muted=True))
        events = column(6)
        for event in shown_events:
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
        if event_footer is not None:
            timeline.append(event_footer)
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
        stable = pattern.key_method == "id" and bool(pattern.key)
        body.append(Card(child=facts([
            ("Unit", pattern.unit),
            ("Grouped by", "MESSAGE_ID" if stable else "Message template"),
            *([("Message ID", pattern.key)] if stable else []),
            ("Occurrences", pattern.count),
            ("Errors", pattern.errors),
            ("Error ratio", "%.0f%%" % (pattern.ratio * 100)),
            ("First seen", format_time(pattern.first_seen)),
            ("Last seen", format_time(pattern.last_seen)),
        ])))
        body.append(text(
            "A supplied message ID keeps translated and renumbered variants "
            "in one group." if stable else
            "No message ID was supplied, so the message text is the grouping key.",
            "caption", muted=True, wrap=True))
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
