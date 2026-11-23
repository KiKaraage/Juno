"""Juno's own content widgets.

Only content is drawn here: cards, rows and small charts. Surfaces that are
LumaUI parts (buttons, bars, insets, badges, pills, toasts, panes) are used
directly by the pages and the window shell.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Callable, Iterable, Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import (  # noqa: E402
    Card, CountBadge, Inset, ListEmptyState, Selection, StatusPill,
    TwoColumnInset, TypeLabel, apply_type, lumaui_icon,
)

from .reconcile import reconcile_plan


@dataclass(frozen=True)
class Item:
    """A selectable thing shown in a page and described in the details pane."""
    kind: str
    key: str
    title: str
    subtitle: str = ""
    meta: str = ""
    status: str = ""


def column(spacing: int = 10, **props) -> Gtk.Box:
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **props)


def row(spacing: int = 8, **props) -> Gtk.Box:
    return Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing, **props)


def text(value: str, role: str = "body", *, muted: bool = False,
         wrap: bool = False, weight: int | None = None) -> TypeLabel:
    label = TypeLabel(str(value), role=role, wrap=wrap, weight=weight)
    # A long label's minimum width is its whole string unless it can ellipsize.
    # Without that, a long fact forces every card wider than the content clamp.
    # Short labels (counts, statuses, captions) must keep their full text: in a
    # tight row ellipsizing them turns "63×" into "..." while the title takes
    # the space that should have gone to the count.
    if not wrap and len(str(value)) > 24:
        label.label.set_ellipsize(Pango.EllipsizeMode.END)
        label.label.set_tooltip_text(str(value))
    if muted:
        apply_type(label.label, role, muted=True)
    return label


def heading(value: str, count: int | None = None) -> Gtk.Box:
    line = row(8)
    line.append(text(value, "title-2"))
    if count is not None:
        badge = CountBadge(count)
        badge.set_valign(Gtk.Align.CENTER)
        line.append(badge)
    return line


def card(child: Gtk.Widget, *, padded: bool = True) -> Card:
    return Card(child=child, padded=padded)


def is_narrow() -> bool:
    """Whether the island is squeezed enough to reflow grids and tables."""
    from .window import active_window
    owner = active_window()
    return owner is not None and owner.content_narrow


def card_grid(bodies: Sequence[Gtk.Widget], *, columns: int | None = None) -> Gtk.Grid:
    """Small cards in a grid that reflows with the island's available width."""
    count = columns or (2 if is_narrow() else 3)
    grid = Gtk.Grid(column_spacing=8, row_spacing=8, hexpand=True)
    for index, body in enumerate(bodies):
        cell = body if isinstance(body, Card) else Card(child=body)
        cell.set_hexpand(True)
        grid.attach(cell, index % count, index // count, 1, 1)
    return grid


def facts(pairs: Sequence[tuple[str, object]]) -> TwoColumnInset:
    """A two-column fact grid; collapses to one column when space is tight."""
    inset = TwoColumnInset()
    narrow = is_narrow()
    if narrow:
        inset.set_columns(1)
    for name, value in pairs:
        name_label = text(name, "label", muted=True)
        name_label.label.set_size_request(112 if narrow else 132, -1)
        inset.append(name_label)
        # Wrapping keeps the minimum width down to the longest word; long
        # host/OS strings then reflow instead of widening the whole island.
        inset.append(text(_display(value), "body", wrap=True))
    return inset


def _display(value: object) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def stat_cell(name: str, value: object, *, role: str = "numeric") -> Gtk.Box:
    """The body of one stat card: a muted heading over a tabular value."""
    cell = column(4)
    label = text(name, "label", muted=True)
    label.label.set_ellipsize(Pango.EllipsizeMode.END)
    label.label.set_tooltip_text(name)
    cell.append(label)
    cell.append(text(_display(value), role))
    return cell


def fact_line(name: str, value: object, *, wide: bool = False) -> Gtk.Box:
    line = row(10)
    name_label = text(name, "label", muted=True)
    name_label.set_size_request(116 if not wide else 0, -1)
    line.append(name_label)
    value_label = text(_display(value), "body")
    value_label.set_hexpand(True)
    line.append(value_label)
    line.add_css_class("juno-fact-row")
    return line


def leader(name: str, value: str, fraction: float, *, tone: str = "accent",
           key: str = "") -> Gtk.Box:
    """One resource leaderboard row: label, track, number."""
    line = row(10)
    line.add_css_class("juno-leader")
    title = text(name, "row-title")
    title.set_hexpand(True)
    title.label.set_ellipsize(Pango.EllipsizeMode.END)
    line.append(title)
    track = Gtk.Box(css_classes=["juno-leader-track"], hexpand=True)
    fill = Gtk.Box(css_classes=["juno-leader-fill"])
    fill.set_size_request(max(2, int(120 * min(1.0, max(0.0, fraction)))), -1)
    if tone in ("good", "warn", "bad"):
        fill.add_css_class(tone)
    track.append(fill)
    line.append(track)
    line.append(text(value, "caption"))
    line.set_name(key)
    return line


def spark(values: Sequence[float], *, tone: str = "") -> Gtk.Box:
    """A tiny bar chart drawn as content: runtime 44 has no Sparkline part."""
    strip = row(3)
    strip.add_css_class("juno-bars")
    strip.set_size_request(-1, 26)
    strip.set_valign(Gtk.Align.END)
    peak = max((abs(v) for v in values), default=0) or 1
    for value in values[-28:]:
        bar = Gtk.Box(css_classes=["juno-bar"])
        if tone in ("good", "warn", "bad"):
            bar.add_css_class(tone)
        height = max(2, int(26 * abs(value) / peak))
        bar.set_size_request(4, height)
        bar.set_valign(Gtk.Align.END)
        strip.append(bar)
    return strip


def table_rows(columns: Sequence[tuple[str, int, str]],
               rows: Sequence[Sequence[object]], *, header: bool = True) -> Gtk.Box:
    """Aligned columns with per-column pixel requests and ellipsized text cells.

    Each column is ``(title, width, role)``. Numeric columns keep their full
    text and align right; text columns ellipsize against their request and keep
    the full value in a tooltip.
    """
    box = column(4)
    box.add_css_class("juno-table")

    def cells(values: Sequence[tuple[str, int, str, object]], *, head: bool) -> Gtk.Box:
        line = row(8)
        line.add_css_class("juno-table-head" if head else "juno-table-row")
        for title, width, role, value in values:
            shown = title if head else _display(value)
            label = text(shown, "caption" if head else role, muted=head)
            label.set_size_request(width, -1)
            numeric = role == "numeric"
            label.label.set_xalign(1.0 if numeric else 0.0)
            if not head and role == "row-title":
                label.label.set_ellipsize(Pango.EllipsizeMode.END)
                label.label.set_tooltip_text(shown)
            line.append(label)
        return line

    if header:
        box.append(cells([(t, w, r, "") for t, w, r in columns], head=True))
    for values in rows:
        box.append(cells([(t, w, r, v) for (t, w, r), v in zip(columns, values)],
                         head=False))
    return box


def collapsible_section(title: str, body: Gtk.Widget, *, open: bool = False,
                        count: int | None = None,
                        on_toggle: Callable[[bool], None] | None = None) -> Gtk.Box:
    """A keyboard-reachable header that reveals or hides a section body."""
    section = column(6)
    header = Gtk.ToggleButton()
    header.set_has_frame(False)
    header.set_active(open)
    header.set_name("juno-collapse-header")
    line = row(8)
    chevron = icon("chevron-down" if open else "chevron-right")
    line.append(chevron)
    line.append(text(title, "title-2"))
    if count is not None:
        badge = CountBadge(count)
        badge.set_valign(Gtk.Align.CENTER)
        line.append(badge)
    header.set_child(line)
    revealer = Gtk.Revealer(
        child=body, reveal_child=open,
        transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)

    def toggled(button: Gtk.ToggleButton) -> None:
        opened = button.get_active()
        revealer.set_reveal_child(opened)
        chevron.set_from_icon_name(lumaui_icon(
            "chevron-down" if opened else "chevron-right"))
        if on_toggle is not None:
            on_toggle(opened)

    header.connect("toggled", toggled)
    section.append(header)
    section.append(revealer)
    return section


def pill(label: str, tone: str = "") -> StatusPill:
    kind = {"good": "online", "warn": "syncing", "bad": "error",
            "off": "offline", "busy": "syncing"}.get(tone, "offline")
    return StatusPill(kind, label)


def dot(tone: str = "") -> Gtk.Box:
    item = Gtk.Box(css_classes=["juno-dot"])
    if tone:
        item.add_css_class(tone)
    item.set_valign(Gtk.Align.CENTER)
    return item


_LISTINGS: dict[str, Gtk.ListBox] = {}


def _rank_sort(a: Gtk.ListBoxRow, b: Gtk.ListBoxRow) -> int:
    left, right = getattr(a, "rank", 0), getattr(b, "rank", 0)
    return (left > right) - (left < right)


def _walk_rows(listing: Gtk.ListBox):
    child = listing.get_first_child()
    while child is not None:
        yield child
        child = child.get_next_sibling()


def clear_list_cache() -> None:
    """Drop reused lists when the window closes."""
    _LISTINGS.clear()


def _reconcile_listing(listing: Gtk.ListBox, items: Iterable[Item],
                       render: Callable[[Item], Gtk.Widget]) -> None:
    """Append only new rows and drop only vanished ones."""
    rows: dict[tuple[str, str], Gtk.ListBoxRow] = {}
    for child in list(_walk_rows(listing)):
        item = getattr(child, "item", None)
        if item is not None:
            rows.setdefault((item.kind, item.key), child)
    _reused, added, removed = reconcile_plan(
        [r.item for r in rows.values()], items)
    for ident in removed:
        listing.remove(rows[ident])
    position = 0
    for item in items:
        ident = (item.kind, item.key)
        row_widget = rows.get(ident)
        if row_widget is None:
            row_widget = Gtk.ListBoxRow(child=render(item))
            row_widget.item = item
            row_widget.rank = position
            listing.append(row_widget)
        elif row_widget.item != item:
            row_widget.set_child(render(item))
            row_widget.item = item
        row_widget.rank = position
        position += 1
    # Reordering is a rank change, not a new row: no widget is recreated.
    listing.invalidate_sort()


def select_list(items: Iterable[Item], on_activate: Callable[[Item], None],
                selected: Item | None, render: Callable[[Item], Gtk.Widget],
                *, label: str = "Results", key: str = "",
                empty_text: str = "Nothing here.") -> Gtk.Widget:
    """Rows in a rounded LumaUI well; the selected row wears the raised chip.

    A keyed list keeps its Gtk.ListBox between renders. Only new items create
    rows and only vanished items remove them, so a refresh that appends one
    log pattern does not rebuild the rest. LumaUI does not round each row or
    draw dividers: an Inset supplies the corners and Selection.apply gives the
    chosen row its own rounded chip.
    """
    items = list(items)
    listing = _LISTINGS.get(key) if key else None
    if listing is None:
        listing = Selection.apply(Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE))
        listing.set_name(label)
        listing.set_sort_func(_rank_sort)
        for position, item in enumerate(items):
            row_widget = Gtk.ListBoxRow(child=render(item))
            row_widget.item = item
            row_widget.rank = position
            listing.append(row_widget)
        listing.connect("row-activated", lambda _list, r: on_activate(r.item))
        if key:
            _LISTINGS[key] = listing
    else:
        _reconcile_listing(listing, items, render)
    if selected is not None:
        chosen = next((row for row in _walk_rows(listing)
                       if getattr(row, "item", None) is not None and
                       (row.item.kind, row.item.key) == (selected.kind, selected.key)), None)
        if chosen is not None:
            listing.select_row(chosen)
    well = Inset(padding="list")
    well.add_css_class("juno-list-well")
    if items:
        parent = listing.get_parent()
        if parent is not None and hasattr(parent, "remove"):
            parent.remove(listing)
        well.append(listing)
    else:
        well.append(ListEmptyState(empty_text))
    return well


def item_row(item: Item) -> Gtk.Box:
    line = row(10)
    line.add_css_class("juno-row-card")
    line.append(dot(item.status))
    words = column(2)
    title = text(item.title, "row-title")
    title.set_hexpand(True)
    title.label.set_ellipsize(Pango.EllipsizeMode.END)
    words.append(title)
    if item.subtitle:
        subtitle = text(item.subtitle, "row-subtitle", muted=True)
        subtitle.set_hexpand(True)
        subtitle.label.set_ellipsize(Pango.EllipsizeMode.END)
        words.append(subtitle)
    words.set_hexpand(True)
    line.append(words)
    if item.meta:
        line.append(text(item.meta, "caption", muted=True))
    return line


def icon(name: str) -> Gtk.Image:
    image = Gtk.Image.new_from_icon_name(lumaui_icon(name))
    image.set_valign(Gtk.Align.CENTER)
    return image


def format_bytes(value: int | float) -> str:
    number = float(value or 0)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(number) < 1024 or unit == "TiB":
            return "%d %s" % (number, unit) if unit == "B" else "%.1f %s" % (number, unit)
        number /= 1024
    return "0 B"


def format_ns(nanoseconds: int | float) -> str:
    seconds = float(nanoseconds or 0) / 1_000_000_000
    return format_seconds(seconds)


def format_seconds(seconds: float) -> str:
    value = float(seconds or 0)
    if value < 1:
        return "%d ms" % int(value * 1000)
    if value < 60:
        return "%.1f s" % value
    if value < 3600:
        return "%d:%02d" % (int(value // 60), int(value % 60))
    return "%dh %dmin" % (int(value // 3600), int((value % 3600) // 60))


def format_time(timestamp: float) -> str:
    if not timestamp:
        return "—"
    return datetime.datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")
