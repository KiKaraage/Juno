"""Juno's own content widgets.

Only content is drawn here: cards, rows and small charts. Surfaces that are
LumaUI parts (buttons, bars, insets, badges, pills, toasts, panes) are used
directly by the pages and the window shell.
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Sequence

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402
from luma_appkit import (  # noqa: E402
    Card, CountBadge, Inset, ListEmptyState, PageHeader, Selection, StatusPill,
    TypeLabel, apply_type, lumaui_icon,
)

from .navigation import move_index
from .reconcile import reconcile_plan
from .states import HeaderAction, widen_step


@dataclass(frozen=True)
class Item:
    """A selectable thing shown in a page and described in the details pane.

    ``data`` carries the typed record behind an item so a row can render table
    cells that are not part of the title, subtitle and meta summary. It also
    makes a change to that record refresh the reconciled row.
    """
    kind: str
    key: str
    title: str
    subtitle: str = ""
    meta: str = ""
    status: str = ""
    data: object = None


def column(spacing: int = 10, **props) -> Gtk.Box:
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **props)


def row(spacing: int = 8, **props) -> Gtk.Box:
    return Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing, **props)


def descendants(widget: Gtk.Widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from descendants(child)
        child = child.get_next_sibling()


def icon_button(icon: str, label: str, callback: Callable[[], None], *,
                tooltip: str = "", css_class: str = "",
                enabled: bool = True) -> Gtk.Button:
    """A quiet icon action, used in page headers and section headings."""
    button = Gtk.Button(
        child=Gtk.Image.new_from_icon_name(lumaui_icon(icon)),
        sensitive=enabled, tooltip_text=tooltip or label,
        valign=Gtk.Align.CENTER)
    if css_class:
        button.add_css_class(css_class)
    button.update_property([Gtk.AccessibleProperty.LABEL], [label])
    button.connect("clicked", lambda _button: callback())
    return button


def page_header(trail, *, subtitle: str = "",
                actions: Sequence[HeaderAction] = (),
                active: bool = True, title: str | None = None) -> Gtk.Widget:
    """A Messages-style page header inside the island, with the trail's Back.

    NavigationTrail still owns Back: the button keeps the kit's clicked signal,
    hover state and accessible name. The kit's bar is replaced because its
    expanding glyph reserves width before the title; our identity cluster
    expands straight after Back, so the title reads left-aligned at every tier.
    The subtitle and trailing actions come from the page, derived from the
    current snapshot and selection rather than cached in the widget. ``title``
    overrides the trail's title when a detail page names its subject differently
    from the row that opened it, such as a log record's unit.
    """
    header = PageHeader(trail)
    back = next((w for w in descendants(header)
                 if isinstance(w, Gtk.Button) and w.has_css_class("lumaui-trail-back")), None)
    bar = back.get_parent() if back is not None else None
    if back is not None:
        image = next((w for w in descendants(back) if isinstance(w, Gtk.Image)), None)
        if image is not None:
            back.set_halign(Gtk.Align.START)
            image.set_hexpand(False)
            image.set_halign(Gtk.Align.CENTER)
            image.set_margin_start(5)
            line = image.get_parent()
            if line is not None:
                line.set_halign(Gtk.Align.CENTER)
                line.set_size_request(30, -1)
        back.set_size_request(30, -1)
        if bar is not None:
            bar.remove(back)
    if bar is not None and bar.get_parent() is header:
        header.remove(bar)

    identity = column(2)
    identity.set_hexpand(True)
    identity.set_valign(Gtk.Align.CENTER)
    heading_text = title if title is not None else trail.current.title
    heading = text(heading_text, "title-1")
    heading.set_hexpand(True)
    heading.label.set_halign(Gtk.Align.START)
    heading.label.set_xalign(0.0)
    heading.label.set_ellipsize(Pango.EllipsizeMode.END)
    heading.label.set_tooltip_text(heading_text)
    identity.append(heading)
    if subtitle:
        caption = text(subtitle, "caption", muted=True)
        caption.set_hexpand(True)
        caption.label.set_halign(Gtk.Align.START)
        caption.label.set_xalign(0.0)
        caption.label.set_hexpand(True)
        caption.label.set_ellipsize(Pango.EllipsizeMode.END)
        caption.label.set_tooltip_text(subtitle)
        identity.append(caption)

    line = row(8)
    line.add_css_class("juno-page-header")
    if back is not None:
        previous = trail.places[-2] if len(trail.places) > 1 else None
        if previous is not None:
            back.set_tooltip_text("Back to " + previous.title)
        line.append(back)
    line.append(identity)
    for action in actions:
        line.append(icon_button(
            action.icon, action.label, action.callback,
            tooltip=action.tooltip, css_class="juno-header-action",
            enabled=action.enabled))
    header.append(line)

    if not active:
        for child in descendants(header):
            child.set_opacity(0)
        header.set_sensitive(False)
        header.update_state([Gtk.AccessibleState.HIDDEN], [True])
    return header


def text(value: str, role: str = "body", *, muted: bool = False,
         wrap: bool = False, weight: int | None = None) -> TypeLabel:
    label = TypeLabel(str(value), role=role, wrap=wrap, weight=weight)
    # A long label's minimum width is its whole string unless it can ellipsize.
    # Without that, a long fact forces every card wider than the content clamp.
    # Short labels (counts, statuses, captions) must keep their full text: in a
    # tight row ellipsizing them turns "63×" into "..." while the title takes
    # the space that should have gone to the count.
    if wrap:
        label.label.set_hexpand(True)
        label.label.set_halign(Gtk.Align.FILL)
    elif len(str(value)) > 24:
        label.label.set_ellipsize(Pango.EllipsizeMode.END)
        label.label.set_tooltip_text(str(value))
    if muted:
        apply_type(label.label, role, muted=True)
    return label


def rich_text(value: str, *, role: str = "body", muted: bool = False) -> TypeLabel:
    """A wrapped type label with backticked spans in the kit's monospace face."""
    parts = []
    chunks = []
    for index, chunk in enumerate(value.split("`")):
        escaped = GLib.markup_escape_text(chunk)
        parts.append('<span font_family="IBM Plex Mono">' + escaped + '</span>'
                     if index % 2 and chunk else escaped)
        chunks.append(chunk)
    plain = "".join(chunks)
    label = TypeLabel(role=role, wrap=True)
    label.set_hexpand(True)
    label.label.set_hexpand(True)
    label.label.set_halign(Gtk.Align.FILL)
    label.label.set_markup("".join(parts))
    label.label.set_wrap_mode(Pango.WrapMode.WORD)
    attributes = label.label.get_attributes()
    attributes = attributes.copy() if attributes is not None else Pango.AttrList()
    for token in re.finditer(r"\S+", plain):
        allow = Pango.attr_allow_breaks_new(False)
        allow.start_index = len(plain[:token.start()].encode("utf-8"))
        allow.end_index = len(plain[:token.end()].encode("utf-8"))
        attributes.insert(allow)
    label.label.set_attributes(attributes)
    if muted:
        apply_type(label.label, role, muted=True)
    label.update_property([Gtk.AccessibleProperty.LABEL], [plain])
    return label


def bullet(value: str, *, role: str = "body") -> Gtk.Box:
    """One wrapped bullet point: a quiet marker and a body label."""
    line = row(8)
    marker = text("•", role, muted=True)
    marker.set_valign(Gtk.Align.START)
    line.append(marker)
    body = rich_text(value, role=role)
    body.set_hexpand(True)
    body.set_valign(Gtk.Align.START)
    line.append(body)
    return line


def aligned_caption(value: str, *, muted: bool = False) -> TypeLabel:
    """A caption whose text sits against the right edge of its column."""
    label = text(value, "caption", muted=muted)
    label.set_hexpand(True)
    label.label.set_hexpand(True)
    label.label.set_xalign(1.0)
    return label


def heading(value: str, count: int | None = None, *,
            action: Gtk.Widget | None = None) -> Gtk.Box:
    line = row(8)
    title = text(value, "title-2")
    title.label.set_ellipsize(Pango.EllipsizeMode.END)
    title.label.set_tooltip_text(value)
    line.append(title)
    if count is not None:
        badge = CountBadge(count)
        badge.set_valign(Gtk.Align.CENTER)
        line.append(badge)
    if action is not None:
        line.append(Gtk.Box(hexpand=True))
        line.append(action)
    return line


def card(child: Gtk.Widget, *, padded: bool = True) -> Card:
    return Card(child=child, padded=padded)


def is_narrow() -> bool:
    """Whether the island is squeezed enough to reflow grids and tables."""
    from .window import active_window
    owner = active_window()
    return owner is not None and owner.content_narrow


GRID_THREE_COLUMN_MIN = 640


def card_grid_columns() -> int:
    """Use the island's real width, not the tier, for the grid column count."""
    from .window import active_window
    owner = active_window()
    if owner is None:
        return 2 if is_narrow() else 3
    return 3 if owner.content_width >= GRID_THREE_COLUMN_MIN else 2


def card_grid(bodies: Sequence[Gtk.Widget], *, columns: int | None = None) -> Gtk.Grid:
    """Small cards in a grid that reflows with the island's available width."""
    count = columns if columns is not None else card_grid_columns()
    grid = Gtk.Grid(column_spacing=8, row_spacing=8, hexpand=True)
    for index, body in enumerate(bodies):
        cell = body if isinstance(body, Card) else Card(child=body)
        cell.set_hexpand(True)
        grid.attach(cell, index % count, index // count, 1, 1)
    return grid


def facts(pairs: Sequence[tuple[str, object]]) -> Inset:
    """A fact well: names hold one narrow column, values take the rest.

    TwoColumnInset hands both of its slots half the width, so short names
    left dead space while long values cramped into the other half. A name
    here is as wide as the strip's longest name and its value takes every
    remaining pixel; the narrow tier stacks each name over its value.
    """
    inset = Inset(padding="list")
    if is_narrow():
        for name, value in pairs:
            stack = column(2)
            stack.append(text(name, "label", muted=True))
            stack.append(_fact_value(value))
            inset.append(stack)
        return inset
    grid = Gtk.Grid(column_spacing=10, row_spacing=4)
    for index, (name, value) in enumerate(pairs):
        name_label = text(name, "label", muted=True)
        # A name keeps its whole text as the column minimum: ellipsizing it
        # would let the column shrink under the longest name and truncate it.
        name_label.label.set_ellipsize(Pango.EllipsizeMode.NONE)
        name_label.set_valign(Gtk.Align.START)
        grid.attach(name_label, 0, index, 1, 1)
        grid.attach(_fact_value(value), 1, index, 1, 1)
    inset.append(grid)
    return inset


def _fact_value(value: object) -> TypeLabel:
    # Wrapping keeps the minimum width down to the longest word; long
    # host/OS strings then reflow instead of widening the whole island.
    value_label = text(_display(value), "body", wrap=True)
    value_label.set_hexpand(True)
    value_label.set_valign(Gtk.Align.START)
    return value_label


def fact_table(pairs: Sequence[tuple[str, object]], *, name_width: int = 132) -> Gtk.Box:
    """A fact grid with a narrow name column and one wide, ellipsized value column."""
    box = column(4)
    box.add_css_class("juno-table")
    width = 104 if is_narrow() else name_width
    for name, value in pairs:
        line = row(8)
        label = text(name, "label", muted=True)
        label.set_size_request(width, -1)
        label.label.set_ellipsize(Pango.EllipsizeMode.END)
        line.append(label)
        shown = _display(value)
        body = text(shown, "body")
        body.set_hexpand(True)
        body.label.set_ellipsize(Pango.EllipsizeMode.END)
        body.label.set_tooltip_text(shown)
        line.append(body)
        box.append(line)
    return box


def _display(value: object) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def stat_cell(name: str, value: object, *, role: str = "numeric",
              tooltip: str = "") -> Gtk.Box:
    """The body of one stat card: a muted heading over a tabular value."""
    cell = column(4)
    label = text(name, "label", muted=True)
    label.label.set_ellipsize(Pango.EllipsizeMode.END)
    label.label.set_tooltip_text(name)
    cell.append(label)
    shown = _display(value)
    body = text(shown, "body" if is_narrow() and role == "numeric" else role)
    if is_narrow():
        body.label.set_ellipsize(Pango.EllipsizeMode.END)
        body.label.set_tooltip_text(shown)
    cell.append(body)
    if tooltip:
        cell.set_tooltip_text(tooltip)
        label.label.set_tooltip_text(tooltip)
        body.label.set_tooltip_text(tooltip)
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


_MEASURE_LABEL = Gtk.Label()


def text_width(value: object) -> int:
    """Pixel width of one short cell, used to size an adaptive column."""
    _MEASURE_LABEL.set_label(str(value))
    return _MEASURE_LABEL.get_layout().get_pixel_size()[0] + 8


def leader_widths(names: Sequence[str], values: Sequence[str],
                  peaks: Sequence[str]) -> tuple[int, int, int]:
    """Title, value and peak column widths for one bounded leader list."""
    narrow = is_narrow()
    title_cap = 64 if narrow else 400
    value_cap = 72 if narrow else 400
    title = min(max((text_width(name) for name in names), default=0), title_cap)
    value = min(max(text_width("Current"),
                    max((text_width(v) for v in values), default=0)), value_cap)
    peak = min(max(text_width("Peak"),
                   max((text_width(p) for p in peaks), default=0)), value_cap)
    return (max(title, 48), value, peak)


def _leader_track_width() -> int:
    return 44 if is_narrow() else 120


def _leader_spacing() -> int:
    return 6 if is_narrow() else 10


def leader(name: str, value: str, fraction: float, *, peak: str = "",
           tone: str = "accent", key: str = "",
           widths: tuple[int, int, int] | None = None,
           leading: Gtk.Widget | None = None) -> Gtk.Box:
    """One leader row: label, relative bar, current value and peak value.

    The track expands into the row's free space and the fill is a fraction of
    that allocated width. A fixed-width track left the free space to a spacer,
    so bars looked short and the value columns sat far from the bar. The full
    track is the card's peak, so the fill reaches the end only for the largest
    row. The grey remainder is a difference, not missing progress.
    """
    narrow = is_narrow()
    line = row(_leader_spacing())
    line.add_css_class("juno-leader")
    title = text(name, "row-title")
    title.label.set_ellipsize(Pango.EllipsizeMode.END)
    track = Gtk.ProgressBar()
    track.set_fraction(min(1.0, max(0.0, fraction)))
    track.set_size_request(_leader_track_width(), -1)
    track.set_hexpand(True)
    track.set_valign(Gtk.Align.CENTER)
    track.add_css_class("juno-leader-track")
    if tone in ("good", "warn", "bad"):
        track.add_css_class(tone)
    line.append(track)
    value_label = aligned_caption(value)
    peak_label = aligned_caption(peak, muted=True) if peak else None
    if widths is not None:
        value_label.set_size_request(widths[1], -1)
        if peak_label is not None:
            peak_label.set_size_request(widths[2], -1)
    line.append(value_label)
    if peak_label is not None:
        line.append(peak_label)
    if narrow:
        title.set_hexpand(True)
        title_row = row(6)
        if leading is not None:
            leading.set_valign(Gtk.Align.CENTER)
            title_row.append(leading)
        title_row.append(title)
        body = column(2)
        body.add_css_class("juno-leader")
        body.append(title_row)
        body.append(line)
        body.set_name(key)
        return body
    if widths is not None:
        title.set_size_request(widths[0], -1)
        title.label.set_max_width_chars(max(6, widths[0] // 9))
    if leading is not None:
        leading.set_valign(Gtk.Align.CENTER)
        line.prepend(leading)
    line.prepend(title)
    line.set_name(key)
    return line


def leader_header(widths: tuple[int, int, int], *, title: str = "Process Name",
                  current: str = "Current", peak: str = "Peak") -> Gtk.Widget:
    """Column titles aligned with a leader list's value and peak columns."""
    line = row(_leader_spacing())
    line.add_css_class("juno-leader")
    line.add_css_class("juno-row-card")
    title_label = text(title, "caption", muted=True)
    title_label.set_size_request(widths[0], -1)
    line.append(title_label)
    track_spacer = Gtk.Box()
    track_spacer.set_size_request(_leader_track_width(), -1)
    line.append(track_spacer)
    line.append(Gtk.Box(hexpand=True))
    if current:
        current_label = aligned_caption(current, muted=True)
        current_label.set_size_request(widths[1], -1)
        line.append(current_label)
    if peak:
        peak_label = aligned_caption(peak, muted=True)
        peak_label.set_size_request(widths[2], -1)
        line.append(peak_label)
    return line


def show_more(label: str, on_click: Callable[[], None], *,
              at_end: bool = False) -> Gtk.Button:
    """A plain button for widening a bounded list, as luma-monitor uses."""
    button = Gtk.Button(label=label, height_request=30,
                        halign=(Gtk.Align.CENTER if at_end else Gtk.Align.START),
                        margin_top=0 if at_end else 6)
    button.connect("clicked", lambda _button: on_click())
    return button


def widen_limit(limits: dict[str, int], key: str, current: int, total: int,
                factor: int = 4) -> Callable[[], None]:
    """A callback that grows one keyed list limit and re-renders the island."""
    def widen() -> None:
        from .window import active_window
        limits[key] = widen_step(current, total, factor)
        window = active_window()
        if window is not None:
            GLib.idle_add(window.rerender)
    return widen


def page_more(limits: dict[str, int], key: str, limit: int, step: int,
              on_grow: Callable[[int], None]) -> Callable[[], None]:
    """Grow one keyed list by a page, then read the window that page needs.

    A list that can only show what one read returned cannot widen past it, so
    the page is read from the sources instead of being sliced from memory.
    """
    def grow() -> None:
        limits[key] = max(limit, step)
        on_grow(limits[key])
    return grow


def cap_footer(on_widen: Callable[[], None], *,
               remaining: int | None = None) -> Gtk.Widget | None:
    """A centred control to widen a bounded list, with no cap line above it."""
    if remaining is not None and remaining <= 0:
        return None
    label = "Show %d more" % remaining if remaining is not None else "Show more"
    return show_more(label, on_widen, at_end=True)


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


def table_line(columns: Sequence[tuple[str, int, str]],
               values: Sequence[object], *, head: bool = False,
               wrap: bool = False) -> Gtk.Box:
        """One aligned row of a table, also usable as a selectable list item.

        Each column is ``(title, width, role)``. Numeric columns keep their full
        text and align right; a column whose role is ``row-wrap`` expands and
        wraps on word and char boundaries, so a Message column takes several
        lines instead of one truncated line. Ordinary ``row-title`` cells still
        ellipsize with a tooltip. A wrapped cell reports a zero minimum natural
        width (width_chars=0, max_width_chars=0) so Pango can reflow inside the
        ``Adw.Clamp`` instead of demanding its full unbroken string as a minimum
        (the ``lumaui-label-width`` case).
        """
        line = row(8)
        line.add_css_class("juno-table-head" if head else "juno-table-row")
        for (title, width, role), value in zip(columns, values):
            shown = title if head else _display(value)
            label = text(shown, "caption" if head else
                         ("row-title" if role in ("row-title", "row-wrap") else role),
                         muted=head)
            numeric = role == "numeric"
            if numeric:
                label.label.set_hexpand(True)
            label.label.set_xalign(1.0 if numeric else 0.0)
            if role == "row-wrap" and not head:
                label.set_hexpand(True)
                label.set_halign(Gtk.Align.FILL)
                wrapping = label.label
                wrapping.set_hexpand(True)
                wrapping.set_halign(Gtk.Align.FILL)
                wrapping.set_ellipsize(Pango.EllipsizeMode.NONE)
                wrapping.set_wrap(True)
                wrapping.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
                wrapping.set_single_line_mode(False)
                wrapping.set_lines(-1)
                wrapping.set_max_width_chars(0)
                wrapping.set_width_chars(0)
                wrapping.set_xalign(0.0)
                label.label.set_tooltip_text(shown)
            elif not head and role in ("row-title", "row-wrap"):
                label.set_size_request(width, -1)
                label.label.set_tooltip_text(shown)
                label.label.set_ellipsize(Pango.EllipsizeMode.END)
            else:
                label.set_size_request(width, -1)
                if not head and role in ("row-title", "row-wrap"):
                    label.label.set_tooltip_text(shown)
                    label.label.set_ellipsize(Pango.EllipsizeMode.END)
            line.append(label)
        return line


def table_rows(columns: Sequence[tuple[str, int, str]],
               rows: Sequence[Sequence[object]], *, header: bool = True,
               wrap: bool = False) -> Gtk.Box:
    """A header and aligned rows, built from the same line as selectable rows."""
    box = column(4)
    box.add_css_class("juno-table")
    box.set_hexpand(True)
    if header:
        box.append(table_line(columns, ("",) * len(columns), head=True))
    for values in rows:
        box.append(table_line(columns, values, wrap=wrap))
    return box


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
_LIST_WELLS: dict[str, Inset] = {}


def _rank_sort(a: Gtk.ListBoxRow, b: Gtk.ListBoxRow) -> int:
    left, right = getattr(a, "rank", 0), getattr(b, "rank", 0)
    return (left > right) - (left < right)


def _walk_children(widget: Gtk.Widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        child = child.get_next_sibling()


def _walk_rows(listing: Gtk.ListBox):
    yield from _walk_children(listing)


def clear_list_cache() -> None:
    """Drop reused lists and wells when a tier changes or the window closes."""
    _LISTINGS.clear()
    _LIST_WELLS.clear()


def _item_row_widget(item: Item, render: Callable[[Item], Gtk.Widget]) -> Gtk.ListBoxRow:
    widget = Gtk.ListBoxRow(child=render(item))
    widget.item = item
    widget.rank = 0
    widget.set_focusable(True)
    return widget


def _key_navigate(listing: Gtk.ListBox, on_activate: Callable[[Item], None]) -> None:
    """Arrow keys move the selected row; Enter opens its details."""
    def pressed(_controller, keyval: int, _code: int, _state) -> bool:
        rows = [widget for widget in _walk_rows(listing)
                if getattr(widget, "item", None) is not None]
        if not rows:
            return False
        selected = listing.get_selected_row()
        index = rows.index(selected) if selected in rows else -1
        if keyval in (Gdk.KEY_Down, Gdk.KEY_Up):
            step = 1 if keyval == Gdk.KEY_Down else -1
            target = move_index(index, step, len(rows))
            if target >= 0:
                listing.select_row(rows[target])
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and index >= 0:
            on_activate(rows[index].item)
            return True
        return False

    controller = Gtk.EventControllerKey()
    controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    controller.connect("key-pressed", pressed)
    listing.add_controller(controller)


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
            row_widget = _item_row_widget(item, render)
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
                render: Callable[[Item], Gtk.Widget],
                *, label: str = "Results", key: str = "",
                empty_text: str = "Nothing here.",
                header: Gtk.Widget | None = None) -> Gtk.Widget:
    """Rows in a rounded LumaUI well that open a detail page on activation.

    A keyed list keeps both its Gtk.ListBox and its Inset well between renders.
    Only new items create rows and only vanished items remove them, so a refresh
    that appends one log pattern does not rebuild the rest. Keeping the list in
    the same well also avoids reparenting the list on every render, which keeps
    its allocated geometry and row widgets stable across refreshes.
    LumaUI does not round each row or draw dividers: an Inset supplies the
    corners and Selection.apply gives the keyboard cursor its own rounded chip.
    """
    items = list(items)
    listing = _LISTINGS.get(key) if key else None
    if listing is None:
        listing = Selection.apply(Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE))
        listing.set_name(label)
        listing.set_sort_func(_rank_sort)
        for position, item in enumerate(items):
            row_widget = _item_row_widget(item, render)
            row_widget.rank = position
            listing.append(row_widget)
        listing.connect("row-activated", lambda _list, r: on_activate(r.item))
        _key_navigate(listing, on_activate)
        listing.set_focusable(True)
        if header is not None:
            head = Gtk.ListBoxRow(selectable=False, activatable=False)
            head.juno_header = True
            head.rank = -1
            head.set_focusable(False)
            head.set_child(header)
            listing.prepend(head)
        if key:
            _LISTINGS[key] = listing
    else:
        _reconcile_listing(listing, items, render)
    listing.select_row(None)
    well = _LIST_WELLS.get(key) if key else None
    if well is None:
        well = Inset(padding="list")
        well.add_css_class("juno-list-well")
        if key:
            _LIST_WELLS[key] = well
    parent = well.get_parent()
    if parent is not None and hasattr(parent, "remove"):
        parent.remove(well)
    current = next(iter(_walk_children(well)), None)
    if items:
        if current is not listing:
            if current is not None:
                well.remove(current)
            parent = listing.get_parent()
            if parent is not None and parent is not well:
                parent.remove(listing)
            well.append(listing)
    elif isinstance(current, ListEmptyState):
        current.set_label(empty_text)
    else:
        if current is not None:
            well.remove(current)
        well.append(ListEmptyState(empty_text))
    return well


def app_icon_from_item(item: Item, *, size: int = 20) -> Gtk.Widget | None:
    try:
        data = getattr(item, "data", None)
        icon_value = getattr(data, "icon", "") if data is not None else ""
        app_id = getattr(data, "app_id", "") if data is not None else item.key
        from .icons import app_icon_image
        image = app_icon_image(icon_value or "", app_id or item.key, size=size)
        if image is not None:
            image.set_pixel_size(size)
            image.set_valign(Gtk.Align.CENTER)
            return image
    except Exception:
        pass
    return None


def item_row(item: Item) -> Gtk.Box:
    line = row(10)
    line.add_css_class("juno-row-card")
    line.append(dot(item.status))
    icon_widget = app_icon_from_item(item, size=20) if getattr(item, "kind", "") == "app" else None
    if icon_widget is not None:
        line.append(icon_widget)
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


def format_duration(seconds: float) -> str:
    """A measured duration with explicit units, unlike a clock time."""
    value = float(seconds or 0)
    if value < 60:
        return "%d s" % int(value)
    minutes = int(value // 60)
    rest = int(value % 60)
    if minutes < 60:
        return "%d min %d s" % (minutes, rest)
    return "%d h %d min" % (minutes // 60, minutes % 60)


def format_count(seconds: float) -> str:
    """A compact measured count, with one decimal for seconds under a minute."""
    value = float(seconds or 0)
    if value >= 60:
        return format_duration(value)
    rounded = round(value, 1)
    if rounded == int(rounded):
        return "%d s" % int(rounded)
    return "%.1f s" % rounded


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
