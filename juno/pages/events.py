"""Events: folded event highlights, newest first, with severity from the journal."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
from luma_appkit import Card  # noqa: E402

from ..derive import event_identity, group_events  # noqa: E402
from ..model import EventGroup, Query, Snapshot  # noqa: E402
from ..states import (HeaderAction, classification_method_label,  # noqa: E402
                      event_repeat_label, header_subtitle, query_window_label,
                      severity_label, severity_tone)
from ..widgets import (Item, cap_footer, column, facts, format_time, heading,  # noqa: E402
                       is_narrow, pill, row, select_list, table_rows, text,
                       widen_limit)
from .base import (Page, copy_details_action, event_entries_action, note,  # noqa: E402
                   refresh_action)

OCCURRENCE_LIMIT = 50


def _selected(group: EventGroup, key: str) -> bool:
    """One filter key at a time, on the same severity and kind the rows show."""
    if key == "failures":
        return group.severity == "fail"
    if key == "warnings":
        return group.severity == "warn"
    if key == "changes":
        return group.kind == "unit"
    if key == "security":
        return group.kind in ("avc", "auth", "firewall", "privilege")
    if key == "network":
        return group.kind in ("wifi", "dns", "ntp")
    return True


class EventsPage(Page):
    key = "events"
    title = "Events"
    icon = "activity"
    filters = (("all", "Everything", "list"),
               ("failures", "Failures", "triangle-alert"),
               ("warnings", "Warnings", "circle-alert"),
               ("changes", "Unit changes", "refresh-cw"),
               ("security", "Security", "shield"),
               ("network", "Network", "wifi"))

    def __init__(self) -> None:
        self._limits: dict[str, int] = {}

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("events", snapshot)
        actions = [refresh_action(), copy_details_action(item is not None)]
        if item is not None and item.kind == "event":
            actions.append(event_entries_action())
        return subtitle, tuple(actions)

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        result = []
        for group in group_events(snapshot.timeline):
            if not _selected(group, query.filter):
                continue
            if not query.matches(group.label, group.unit, group.detail):
                continue
            title = "%s · %s" % (group.label, group.unit) if group.unit else group.label
            result.append(Item(
                "event", event_identity(group), title, group.detail,
                "%d×" % group.count if group.recurring else "",
                severity_tone(group.severity), data=group))
        return result

    @staticmethod
    def _event_row(item: Item) -> Gtk.Widget:
        """The stamp in column one, then the label with its title, then the message."""
        group = item.data
        stamp = text(format_time(group.last), "caption", muted=True)
        stamp.label.set_xalign(0.0)
        marker = pill(group.label, severity_tone(group.severity))
        marker.set_valign(Gtk.Align.CENTER)
        title = text(group.unit or group.detail, "row-title")
        repeat = event_repeat_label(group.count, group.first, group.last)

        if is_narrow():
            first = row(8)
            first.append(stamp)
            first.append(marker)
            body = column(4)
            body.add_css_class("juno-row-card")
            body.append(first)
            body.append(title)
            if group.unit:
                body.append(text(group.detail, "row-subtitle", muted=True, wrap=True))
            if repeat:
                body.append(text(repeat, "caption", muted=True))
            return body

        head = row(8)
        head.append(marker)
        head.append(title)
        words = column(2)
        words.set_hexpand(True)
        words.append(head)
        if group.unit:
            words.append(text(group.detail, "row-subtitle", muted=True, wrap=True))
        if repeat:
            words.append(text(repeat, "caption", muted=True))
        line = row(10)
        line.add_css_class("juno-row-card")
        stamp.set_size_request(64, -1)
        line.append(stamp)
        line.append(words)
        return line

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        items = self.items(snapshot, query)
        groups = [item.data for item in items if isinstance(item.data, EventGroup)]
        total = sum(group.count for group in groups)
        recurring = sum(1 for group in groups if group.recurring)

        section = column(6)
        section.append(heading("Events", len(items)))
        caption = ("%d events in this read window · newest first" % len(groups)
                   if total == len(groups) else
                   "%d reports folded into %d events · %d recurring · newest first"
                   % (total, len(groups), recurring))
        section.append(text(caption, "caption", muted=True, wrap=True))
        if query.range != "all" or query.boot_id:
            section.append(text(query_window_label(query), "caption",
                                muted=True, wrap=True))
        section.append(select_list(
            items, self._pick, self._event_row, label="Events", key="events-list",
            empty_text=note("events", snapshot)))
        page.append(Card(child=section))
        return page

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.open_detail(item)

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "event":
            body.append(text("No event on this page.", "body", muted=True))
            return body
        group = (item.data if isinstance(item.data, EventGroup) else
                 next((found for found in group_events(snapshot.timeline)
                       if event_identity(found) == item.key), None))
        if group is None:
            return body
        rows: list[tuple[str, object]] = [("Event", group.label)]
        if group.unit:
            rows.append(("Unit", group.unit))
        rows.extend([
            ("Severity", severity_label(group.severity)),
            ("Decided by", classification_method_label(group.method)),
            ("Occurrences", group.count),
            ("First seen", format_time(group.first)),
            ("Last seen", format_time(group.last)),
        ])
        body.append(Card(child=facts(rows)))
        message = column(6)
        message.append(text("Newest message", "caption", muted=True))
        message.append(text(group.detail, "body", wrap=True))
        body.append(Card(child=message))
        if group.recurring:
            body.append(self._occurrences(group))
        body.append(text(
            "Severity comes from the record's journal priority. A label that "
            "names a failure stays a failure when the emitter logged it lower.",
            "caption", muted=True, wrap=True))
        return body

    def _occurrences(self, group: EventGroup) -> Card:
        section = column(6)
        section.append(heading("Occurrences", group.count))
        limit = self._limits.get("event-occurrences", OCCURRENCE_LIMIT)
        shown = group.occurrences[:limit]
        columns = ([("Time", 64, "caption"), ("Message", 120, "row-wrap")]
                   if is_narrow() else
                   [("Time", 80, "caption"), ("Message", 320, "row-wrap")])
        section.append(table_rows(
            columns, [[format_time(stamp), message] for stamp, message in shown],
            wrap=True))
        footer = cap_footer(
            widen_limit(self._limits, "event-occurrences", limit,
                        len(group.occurrences)),
            remaining=len(group.occurrences) - len(shown))
        if footer is not None:
            section.append(footer)
        return Card(child=section)
