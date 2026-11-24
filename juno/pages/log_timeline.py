"""Logs Timeline: raw records in a bounded, ranged read window."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card  # noqa: E402

from ..model import (VIEW_METHODS, LogEntry, Query, Snapshot, classify_entry,  # noqa: E402
                     entry_copy_text, entry_identity, entry_matches, find_entry,
                     format_full_time)
from ..states import (HeaderAction, cap_note, header_subtitle,  # noqa: E402
                      predicate_caption, query_window_label, view_label)
from ..widgets import (Item, cap_footer, collapsible_section, column, facts,  # noqa: E402
                       format_time, heading, pill, row, select_list, text, widen_limit)
from .base import Page, busy, copy_details_action, note, refresh_action  # noqa: E402

TIMELINE_CAP = 24


class LogsTimelinePage(Page):
    key = "logs-timeline"
    title = "Logs Timeline"
    icon = "history"
    filters = (("all", "Everything", "list"),
               ("errors", "Errors", "triangle-alert"))

    def __init__(self) -> None:
        self._limits: dict[str, int] = {}

    def header(self, snapshot: Snapshot, selected: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("logs-timeline", snapshot)
        return subtitle, (refresh_action(), copy_details_action(selected is not None))

    @classmethod
    def _filtered(cls, snapshot: Snapshot,
                  query: Query = Query()) -> list[LogEntry]:
        return [entry for entry in snapshot.logs if entry_matches(entry, query)]

    @staticmethod
    def entry_item(entry: LogEntry) -> Item:
        return Item("entry", repr(entry_identity(entry)), entry.message, entry.unit,
                    format_time(entry.t), entry.tone)

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        return [self.entry_item(entry) for entry in self._filtered(snapshot, query)]

    @staticmethod
    def _entry_row(entry: LogEntry) -> Gtk.Widget:
        line = row(10)
        line.add_css_class("juno-log-entry")
        line.append(text(format_time(entry.t), "caption", muted=True))
        flag = text(entry.level, "label", muted=(entry.priority > 4))
        flag.label.set_size_request(40, -1)
        flag.add_css_class("juno-log-level")
        flag.add_css_class(entry.tone)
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

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.select(item)

    def render(self, snapshot: Snapshot, query: Query,
               selected: Item | None) -> Gtk.Widget:
        entries = self._filtered(snapshot, query)
        items = [self.entry_item(entry) for entry in entries]
        limit = self._limits.get("logs-timeline-entries", TIMELINE_CAP)
        shown = items[:limit]
        by_key = {item.key: entry for item, entry in zip(items, entries)}

        def render_item(item: Item) -> Gtk.Widget:
            entry = by_key.get(item.key)
            return self._entry_row(entry) if entry is not None else text(item.title, "body")

        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        section = column(6)
        heading_line = heading("Logs Timeline", len(items))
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
        active = predicate_caption(query)
        if active:
            section.append(text(active, "caption", muted=True))
        if query.view != "all":
            section.append(text("View: %s · %d entries in this window" %
                                (view_label(query.view), len(items)),
                                "caption", muted=True))
        if query.range != "all" or query.boot_id:
            section.append(text(query_window_label(query), "caption", muted=True))
        section.append(select_list(
            shown, self._pick, selected, render_item, label="Log entries",
            key="logs-timeline-entries", empty_text=note("entries", snapshot)))
        footer = cap_footer(
            cap_note(len(shown), len(items)),
            widen_limit(self._limits, "logs-timeline-entries", limit, len(items)),
            remaining=len(items) - len(shown))
        if footer is not None:
            section.append(footer)
        page.append(Card(child=section))
        return page

    def details(self, snapshot: Snapshot, selected: Item | None) -> Gtk.Widget:
        body = column(10)
        if selected is None or selected.kind != "entry":
            body.append(text("Select a timeline record to see its facts.", "body", muted=True))
            return body
        entry = find_entry(snapshot.logs, selected.key)
        if entry is None:
            body.append(text("This record is no longer in the read window.",
                             "body", muted=True))
            return body
        body.append(text(entry.message, "title-2", wrap=True))
        body.append(Card(child=facts([
            ("Time", format_full_time(entry.t)),
            ("Level", entry.level),
            ("Unit", entry.unit),
            ("User unit", entry.user_unit),
            ("Identifier", entry.identifier),
            ("Boot ID", entry.boot_id),
            ("Cursor", entry.cursor),
        ])))
        if entry.fields:
            body.append(Card(child=facts(sorted(entry.fields.items()))))
        classified = classify_entry(entry)
        if classified.views:
            named = ", ".join(
                "%s (%s)" % (view_label(view),
                             VIEW_METHODS["text" if view in classified.heuristic else "field"])
                for view in classified.views)
            body.append(text("Views: " + named, "caption", muted=True, wrap=True))
        body.append(collapsible_section(
            "Raw record", text(entry_copy_text(entry), "caption", wrap=True), open=False))
        return body
