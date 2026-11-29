"""Hardware: a device table, not another record list."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card  # noqa: E402

from ..model import HardwareGroup, Query, Snapshot  # noqa: E402
from ..states import (HeaderAction, classification_method_label,  # noqa: E402
                      header_subtitle, query_window_label)
from ..widgets import (Item, column, facts, format_time, heading, is_narrow,  # noqa: E402
                       select_list, table_rows, text)
from .base import Page, copy_details_action, note, refresh_action, show_logs_action  # noqa: E402


def _hardware_columns():
    if is_narrow():
        return [
            ("Device", 96, "row-title"),
            ("Errors", 40, "caption"),
            ("Last seen", 64, "caption"),
        ]
    return [
        ("Device", 120, "row-title"),
        ("Events", 56, "numeric"),
        ("Errors", 48, "numeric"),
        ("Last seen", 72, "caption"),
    ]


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
    filters = (("all", "Everything", "list"), ("errors", "Errors", "triangle-alert"),)

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("hardware", snapshot)
        if not subtitle:
            subtitle = "%d devices · %d events in this window" % (
                len(snapshot.hardware),
                sum(group.count for group in snapshot.hardware))
        actions = [refresh_action(), copy_details_action(item is not None)]
        if item is not None and item.kind == "hardware":
            actions.append(show_logs_action())
        return subtitle, tuple(actions)

    @staticmethod
    def _tone(group: HardwareGroup) -> str:
        if group.errors:
            return "bad"
        return "good"

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        result = []
        for group in snapshot.hardware:
            if not query.matches(group.device):
                continue
            if query.filter == "errors" and not group.errors:
                continue
            if is_narrow():
                values = [group.device, str(group.errors), format_time(group.last)]
            else:
                values = [group.device, group.count, group.errors, format_time(group.last)]
            table_values = values
            result.append(Item(
                "hardware", group.device, group.device,
                "%d events · %d errors" % (group.count, group.errors),
                format_time(group.last), self._tone(group),
                data=(group, table_values)))
        return result

    @staticmethod
    def _row(item: Item) -> Gtk.Widget:
        group, values = item.data if isinstance(item.data, tuple) else (None, [])
        columns = _hardware_columns()
        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        line.add_css_class("juno-table-row")
        for (title, width, role), value in zip(columns, values):
            from ..widgets import text as t
            lab = t(str(value), "caption" if role == "caption" else
                    ("row-title" if role == "row-title" else role))
            if role == "row-title":
                lab.label.set_ellipsize(Pango.EllipsizeMode.END)
                lab.label.set_tooltip_text(str(value))
                lab.set_size_request(width, -1)
            elif role == "numeric":
                lab.label.set_xalign(1.0)
                lab.label.set_hexpand(True)
                lab.set_size_request(width, -1)
            else:
                lab.set_size_request(width, -1)
            line.append(lab)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.add_css_class("juno-row-card")
        box.append(line)
        return box

    def _table_header(self) -> Gtk.Widget:
        columns = _hardware_columns()
        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        line.add_css_class("juno-table-head")
        for title, width, role in columns:
            lab = text(title, "caption", muted=True)
            lab.set_size_request(width, -1)
            if role == "numeric":
                lab.label.set_xalign(1.0)
            line.append(lab)
        return line

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        section = column(6)
        section.append(heading("Devices", len(snapshot.hardware)))
        total = sum(group.count for group in snapshot.hardware)
        total_errors = sum(group.errors for group in snapshot.hardware)
        if snapshot.hardware:
            section.append(text(
                "%d devices · %d events · %d errors in this window" % (
                    len(snapshot.hardware), total, total_errors),
                "caption", muted=True, wrap=True))
        if query.range != "all" or query.boot_id:
            section.append(text(query_window_label(query), "caption",
                                muted=True, wrap=True))

        items = self.items(snapshot, query)
        header = self._table_header()
        listing = select_list(
            items, self._pick, self._row, label="Hardware devices",
            key="hardware-list", empty_text=note("list", snapshot),
            header=header)
        section.append(listing)
        page.append(Card(child=section))
        return page

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.open_detail(item)

    def detail_title(self, item: Item) -> str:
        return item.key

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "hardware":
            body.append(text("No device on this page.", "body", muted=True))
            return body
        group = next((entry for entry in snapshot.hardware
                      if entry.device == item.key), None)
        if group is None:
            body.append(text("No longer present in this snapshot.", "body", muted=True))
            return body

        body.append(Card(child=facts([
            ("Device", group.device),
            ("Events", group.count),
            ("Errors", group.errors),
            ("First seen", format_time(group.first)),
            ("Last seen", format_time(group.last)),
            ("Decided by", classification_method_label(group.method)),
        ])))

        section = column(6)
        section.append(heading("Recent records", len(group.occurrences)))
        rows = []
        for stamp, message, error in group.occurrences:
            level = "ERROR" if error else "INFO"
            rows.append([format_time(stamp), level, message])
        section.append(table_rows(_occ_columns(), rows))
        body.append(Card(child=section))
        return body
