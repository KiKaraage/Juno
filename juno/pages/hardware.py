"""Hardware: one section per hardware type, each listing its own records."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, CountBadge, Inset  # noqa: E402

from ..model import HardwareGroup, Query, Snapshot  # noqa: E402
from ..states import (HeaderAction, classification_method_label,  # noqa: E402
                      hardware_class, hardware_class_label,
                      hardware_device_label, hardware_scope_line,
                      hardware_scope_note, header_subtitle)
from ..widgets import (Item, column, facts, format_time, heading,  # noqa: E402
                       is_narrow, pill, row, table_rows, text)
from .base import Page, copy_details_action, note, refresh_action, show_logs_action  # noqa: E402

SECTION_MESSAGE_LIMIT = 5


def _occ_columns():
    if is_narrow():
        return [
            ("Time", 64, "caption"),
            ("Level", 48, "caption"),
            ("Message", 120, "row-wrap"),
        ]
    return [
        ("Time", 80, "caption"),
        ("Level", 56, "caption"),
        ("Message", 240, "row-wrap"),
    ]


class HardwarePage(Page):
    key = "hardware"
    title = "Hardware"
    icon = "cpu"
    filters = (("all", "Everything", "list"), ("errors", "Errors", "triangle-alert"))

    def header(self, snapshot: Snapshot, item: Item | None
                ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("hardware", snapshot)
        if not subtitle:
            subtitle = "%d devices · %d events in this boot" % (
                len(snapshot.hardware),
                sum(group.count for group in snapshot.hardware))
        actions = [refresh_action(), copy_details_action(item is not None)]
        if item is not None and item.kind == "hardware":
            actions.append(show_logs_action())
        return subtitle, tuple(actions)

    @staticmethod
    def _tone(groups: list[HardwareGroup] | HardwareGroup) -> str:
        group_list = groups if isinstance(groups, list) else [groups]
        if any(group.errors for group in group_list):
            return "bad"
        return "good"

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        filtered: list[HardwareGroup] = []
        for group in snapshot.hardware:
            if not query.matches(group.device):
                continue
            if query.filter == "errors" and not group.errors:
                continue
            filtered.append(group)
        by_kind: dict[str, list[HardwareGroup]] = {}
        for group in filtered:
            by_kind.setdefault(hardware_class(group.device), []).append(group)
        result: list[Item] = []
        for kind, members in by_kind.items():
            count = sum(group.count for group in members)
            errors = sum(group.errors for group in members)
            last = max(group.last for group in members)
            names = [group.device for group in members if group.device.lower() != kind]
            subtitle = "%d events · %d errors" % (count, errors)
            if names:
                subtitle = " · ".join(names) + " · " + subtitle
            result.append(Item(
                "hardware", kind, hardware_class_label(kind), subtitle,
                format_time(last), self._tone(members), data=members))
        result.sort(key=lambda item: item.meta, reverse=True)
        return result

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.open_detail(item)

    def _message_row(self, stamp: float, message: str, error: bool) -> Gtk.Widget:
        line = row(8)
        clock = text(format_time(stamp), "caption", muted=True)
        clock.set_size_request(64 if is_narrow() else 72, -1)
        line.append(clock)
        level = text("ERROR" if error else "INFO", "caption", muted=not error)
        level.set_size_request(40 if is_narrow() else 48, -1)
        line.append(level)
        body = text(message, "body", wrap=True)
        wrapping = body.label
        wrapping.set_ellipsize(Pango.EllipsizeMode.NONE)
        wrapping.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        wrapping.set_single_line_mode(False)
        wrapping.set_lines(-1)
        line.append(body)
        return line

    def _section(self, kind: str, groups: list[HardwareGroup]) -> Card:
        body = column(6)
        count = sum(group.count for group in groups)
        errors = sum(group.errors for group in groups)
        first = min(group.first for group in groups)
        view = Gtk.Button(label="View details")
        view.connect("clicked", lambda _button, k=kind, g=list(groups): self._pick(
            Item("hardware", k, hardware_class_label(k), "", "", "", data=g)))
        view.set_tooltip_text("View details for %s" % hardware_class_label(kind))

        head = row(8)
        title = text(hardware_class_label(kind), "title-2")
        title.label.set_ellipsize(Pango.EllipsizeMode.END)
        title.label.set_tooltip_text(hardware_class_label(kind))
        head.append(title)
        badge = CountBadge(count)
        badge.set_valign(Gtk.Align.CENTER)
        head.append(badge)
        if errors:
            error_pill = pill("%d error%s" % (errors, "" if errors == 1 else "s"), "bad")
            error_pill.set_valign(Gtk.Align.CENTER)
            head.append(error_pill)
        head.append(Gtk.Box(hexpand=True))
        head.append(view)
        body.append(head)
        names = [group.device for group in groups if group.device.lower() != kind]
        method = ("field" if all(group.method == "field" for group in groups)
                  else "heuristic")
        parts = [" · ".join(names)] if names else []
        parts.append("First seen " + format_time(first))
        parts.append("decided by " + classification_method_label(method).lower())
        body.append(text(" · ".join(parts), "caption", muted=True, wrap=True))

        occurrences = [row for group in groups for row in group.occurrences]
        occurrences.sort(key=lambda row: row[0], reverse=True)
        shown = occurrences[:SECTION_MESSAGE_LIMIT]
        table_box = column(4)
        table_box.add_css_class("juno-table")
        if shown:
            header = row(8)
            header.add_css_class("juno-table-head")
            for label, width, _role in _occ_columns():
                cap = text(label, "caption", muted=True)
                cap.set_size_request(width, -1)
                header.append(cap)
            table_box.append(header)
            for stamp, message, error in shown:
                table_box.append(self._message_row(stamp, message, error))
        well = Inset(padding="list")
        well.append(table_box)
        body.append(well)
        return Card(child=body)

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        summary = column(4)
        summary.append(heading("Devices", len(snapshot.hardware)))
        summary.append(text(hardware_scope_line(snapshot), "caption",
                            muted=True, wrap=True))
        scope_note = hardware_scope_note(snapshot)
        if scope_note:
            summary.append(text(scope_note, "caption", muted=True, wrap=True))
        if query.range != "all":
            summary.append(text(
                "Time ranges narrow log places, not the device table; it always "
                "covers one boot.", "caption", muted=True, wrap=True))
        page.append(Card(child=summary))

        by_kind: dict[str, list[HardwareGroup]] = {}
        for item in self.items(snapshot, query):
            members = item.data if isinstance(item.data, list) else []
            by_kind[item.key] = members
        if by_kind:
            ordered = sorted(by_kind.items(),
                             key=lambda pair: -max(group.last for group in pair[1]))
            for kind, members in ordered:
                page.append(self._section(kind, members))
        else:
            empty = (note("hardware", snapshot)
                     if query.filter == "all" and not query.text
                     else note("list", snapshot))
            page.append(Card(child=text(empty, "body", muted=True, wrap=True)))
        return page

    def detail_title(self, item: Item) -> str:
        return hardware_class_label(item.key)

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "hardware":
            body.append(text("No device on this page.", "body", muted=True))
            return body
        members = item.data if isinstance(item.data, list) else None
        if members is None:
            members = [entry for entry in snapshot.hardware if entry.device == item.key]
            if not members:
                members = [entry for entry in snapshot.hardware
                          if hardware_class(entry.device) == item.key]
        if not members:
            body.append(text("No longer present in this snapshot.", "body", muted=True))
            return body

        count = sum(group.count for group in members)
        errors = sum(group.errors for group in members)
        first = min(group.first for group in members)
        last = max(group.last for group in members)
        method = ("field" if all(group.method == "field" for group in members)
                  else "heuristic")

        body.append(Card(child=facts([
            ("Type", hardware_class_label(item.key)),
            ("Devices", ", ".join(group.device for group in members)),
            ("Events", count),
            ("Errors", errors),
            ("First seen", format_time(first)),
            ("Last seen", format_time(last)),
            ("Decided by", classification_method_label(method)),
        ])))

        all_occurrences = [row for group in members for row in group.occurrences]
        all_occurrences.sort(key=lambda row: row[0], reverse=True)
        section = column(6)
        section.append(heading("Records in this boot", len(all_occurrences)))
        rows = []
        for stamp, message, error in all_occurrences:
            level = "ERROR" if error else "INFO"
            rows.append([format_time(stamp), level, message])
        section.append(table_rows(_occ_columns(), rows))
        body.append(Card(child=section))
        return body
