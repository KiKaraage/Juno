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


def facts(pairs: Sequence[tuple[str, object]]) -> TwoColumnInset:
    """A two-column fact grid; collapses to one column when space is tight."""
    inset = TwoColumnInset()
    from .window import active_window
    owner = active_window()
    narrow = owner is not None and owner.content_narrow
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


def select_list(items: Iterable[Item], on_activate: Callable[[Item], None],
                selected: Item | None, render: Callable[[Item], Gtk.Widget],
                *, label: str = "Results") -> Gtk.Widget:
    """Rows in a rounded LumaUI well; the selected row wears the raised chip.

    LumaUI does not round each row or draw dividers: an Inset groups the rows
    and the well supplies the corners, while Selection.apply gives the chosen
    row its own rounded chip. See simplyluma.com/agents/components.md (Inset).
    """
    listing = Selection.apply(Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE))
    listing.set_name(label)
    chosen = None
    count = 0
    for item in items:
        row_widget = Gtk.ListBoxRow(child=render(item))
        row_widget.item = item
        if selected and (selected.kind, selected.key) == (item.kind, item.key):
            chosen = row_widget
        listing.append(row_widget)
        count += 1
    if chosen is not None:
        listing.select_row(chosen)
    listing.connect("row-activated", lambda _list, r: on_activate(r.item))
    well = Inset(padding="list")
    well.add_css_class("juno-list-well")
    if count:
        well.append(listing)
    else:
        well.append(ListEmptyState("Nothing here."))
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
