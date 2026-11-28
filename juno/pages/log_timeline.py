"""Logs Timeline: raw records in a bounded, ranged read window."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, Disclosure  # noqa: E402

from ..derive import classify_entry, entry_matches, unit_for_entry  # noqa: E402
from ..model import (LogEntry, Query, ReadWindow, Snapshot, entry_copy_text,  # noqa: E402
                     entry_identity, find_entry, format_full_time)
from ..states import (HeaderAction, cap_note, classification_method_label,  # noqa: E402
                      header_subtitle, load_more_step, predicate_label,
                      query_window_label)
from ..widgets import (Item, cap_footer, column, facts, format_time, heading,  # noqa: E402
                       is_narrow, page_more, pill, row, select_list, text)
from .base import (Page, busy, copy_details_action, note, refresh_action,  # noqa: E402
                   unit_details_action)

# One load reads a screenful, not a sample of the journal: Load more asks the
# sources for another page, and the window grows with the rows it shows.
TIMELINE_PAGE = 250

TIME_WIDTH = 64
LEVEL_WIDTH = 56
UNIT_WIDTH = 150


def load_more_window(shown: int) -> ReadWindow:
    """A window large enough to supply the rows a page has asked to show."""
    return ReadWindow(limit=max(1, shown))


# Captured fields the summary card presents under a registered name, so the
# captured-fields card does not repeat them. The seqnum pair and the boot
# metadata ride along on every journal read even though the field allow-list
# does not name them.
REPEATED_FIELDS = ("MESSAGE", "_SYSTEMD_UNIT", "_SYSTEMD_USER_UNIT", "USER_UNIT",
                   "SYSLOG_IDENTIFIER", "_BOOT_ID", "__CURSOR",
                   "_PID", "__SEQNUM", "__SEQNUM_ID")


def summary_facts(entry: LogEntry) -> list[tuple[str, object]]:
    """The record's registered facts, in reading order.

    A captured field the page registers (the PID or a seqnum) becomes a
    named row; when the source did not capture it, no row appears, because
    a dash would claim a value the source never supplied.
    """
    fields = entry.fields
    rows: list[tuple[str, object]] = [
        ("Time", format_full_time(entry.t)),
        ("Level", entry.level),
        ("Unit", entry.unit),
        ("User unit", entry.user_unit),
        ("Identifier", entry.identifier),
    ]
    if fields.get("_PID"):
        rows.append(("PID", fields["_PID"]))
    rows.extend((("Boot ID", entry.boot_id), ("Cursor", entry.cursor)))
    if fields.get("__SEQNUM"):
        rows.append(("Sequence Number", fields["__SEQNUM"]))
    if fields.get("__SEQNUM_ID"):
        rows.append(("Sequence Number ID", fields["__SEQNUM_ID"]))
    return rows


def captured_fields(entry: LogEntry) -> list[tuple[str, str]]:
    """The captured fields without the ones the summary card already shows."""
    return [(name, value) for name, value in sorted(entry.fields.items())
            if name not in REPEATED_FIELDS]


def _column_label(value: str, width: int) -> "Gtk.Widget":
    label = text(value, "caption", muted=True)
    label.set_size_request(width, -1)
    label.set_valign(Gtk.Align.START)
    label.label.set_xalign(0.0)
    return label


class LogsTimelinePage(Page):
    key = "logs-timeline"
    title = "Logs Timeline"
    icon = "history"
    filters = (("all", "Everything", "list"),
               ("info", "Info", "info"),
               ("warn", "Warning", "triangle-alert"),
               ("errors", "Error", "circle-alert"))

    def __init__(self) -> None:
        self._limits: dict[str, int] = {}

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("logs-timeline", snapshot)
        actions = [refresh_action(), copy_details_action(item is not None)]
        if item is not None and item.kind == "entry":
            entry = find_entry(snapshot.logs, item.key)
            if entry is not None:
                subtitle = "%s · %s" % (format_full_time(entry.t), entry.level)
            if unit_for_entry(entry, snapshot.units) is not None:
                actions.append(unit_details_action())
        return subtitle, tuple(actions)

    @classmethod
    def _filtered(cls, snapshot: Snapshot,
                  query: Query = Query()) -> list[LogEntry]:
        return [entry for entry in snapshot.logs if entry_matches(entry, query)]

    @staticmethod
    def entry_item(entry: LogEntry) -> Item:
        return Item("entry", repr(entry_identity(entry)), entry.message, entry.unit,
                    format_time(entry.t), entry.tone, data=entry)

    @staticmethod
    def detail_title(item: Item) -> str:
        """The unit names the record; the message belongs in the body."""
        entry = item.data if isinstance(item.data, LogEntry) else None
        if entry is None:
            return item.title
        return entry.unit or entry.identifier or "system"

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        return [self.entry_item(entry) for entry in self._filtered(snapshot, query)]

    @staticmethod
    def _entry_row(entry: LogEntry) -> Gtk.Widget:
        """A wrapped record row under same-width columns as the table header.

        The message wraps instead of ellipsizing: a record cut after its first
        words hides the reason the log was opened. The facts stay in one fixed
        column each so the list reads as a table at every width; the phone tier
        drops the unit column so the message keeps the room.
        """
        line = row(10)
        line.add_css_class("juno-log-entry")
        line.append(_column_label(format_time(entry.t), TIME_WIDTH))
        flag = text(entry.level, "label", muted=(entry.priority > 4))
        flag.set_size_request(LEVEL_WIDTH, -1)
        flag.set_valign(Gtk.Align.START)
        flag.label.set_xalign(0.0)
        flag.add_css_class("juno-log-level")
        flag.add_css_class(entry.tone)
        line.append(flag)
        if not is_narrow():
            line.append(_column_label(entry.unit or entry.identifier or "system",
                                      UNIT_WIDTH))
        message = text(entry.message, "body", wrap=True)
        message.set_hexpand(True)
        message.label.set_xalign(0.0)
        message.label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        line.append(message)
        return line

    @staticmethod
    def _entry_header() -> Gtk.Widget:
        """Column titles aligned with the cells of every record row."""
        line = row(10)
        line.add_css_class("juno-log-entry")
        line.add_css_class("juno-table-head")
        line.append(_column_label("Time", TIME_WIDTH))
        line.append(_column_label("Level", LEVEL_WIDTH))
        if not is_narrow():
            line.append(_column_label("Unit", UNIT_WIDTH))
        line.append(_column_label("Message", 0))
        return line

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.open_detail(item)

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        entries = self._filtered(snapshot, query)
        items = [self.entry_item(entry) for entry in entries]
        limit = self._limits.get("logs-timeline-entries", TIMELINE_PAGE)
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
        if query.range != "all" or query.boot_id:
            section.append(text(query_window_label(query), "caption", muted=True))
        if query.predicates:
            section.append(text("Filtered by " + predicate_label(query),
                                "caption", muted=True))
        section.append(select_list(
            shown, self._pick, render_item, label="Log entries",
            key="logs-timeline-entries", empty_text=note("entries", snapshot),
            header=self._entry_header()))
        if len(items) > len(shown):
            footer = cap_footer(
                cap_note(len(shown), len(items)),
                page_more(self._limits, "logs-timeline-entries", limit,
                          load_more_step(len(shown), len(items), TIMELINE_PAGE),
                          self._read_more),
                remaining=min(TIMELINE_PAGE, len(items) - len(shown)))
            section.append(footer)
        page.append(Card(child=section))
        return page

    @staticmethod
    def _read_more(shown: int) -> None:
        """Read the window that the next page of rows needs, not just its slice."""
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.rerender_and_read(load_more_window(shown))

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "entry":
            body.append(text("No record on this page.", "body", muted=True))
            return body
        entry = find_entry(snapshot.logs, item.key)
        if entry is None:
            body.append(text("This record is no longer in the read window.",
                             "body", muted=True))
            return body
        message = column(6)
        message.append(text("Message", "label", muted=True))
        message.append(text(entry.message, "body", wrap=True))
        body.append(Card(child=message))
        body.append(Card(child=facts(summary_facts(entry))))
        labels = classify_entry(entry)
        if labels:
            body.append(Card(child=facts([
                ("%s classification" % item.category.title(),
                 "%s · %s" % (item.label, classification_method_label(item.method)))
                for item in labels
            ])))
        captured = captured_fields(entry)
        if captured:
            body.append(Card(child=facts(captured)))
        body.append(Disclosure(
            "Raw record", content=text(entry_copy_text(entry), "caption", wrap=True)))
        return body
