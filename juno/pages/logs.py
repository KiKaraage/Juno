"""Logs Analysis: a noise leaderboard grouped by the unit that emitted it."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card  # noqa: E402

from ..derive import pattern_occurrences, patterns_by_unit  # noqa: E402
from ..model import LogPattern, PatternUnit, Query, Snapshot  # noqa: E402
from ..states import (HeaderAction, cap_note, header_subtitle,  # noqa: E402
                      pattern_caption, pattern_metric_line, query_window_label)
from ..widgets import (Item, cap_footer, column, facts, format_time, heading,  # noqa: E402
                       is_narrow, leader, leader_header, leader_widths,
                       select_list, table_rows, text, widen_limit)
from .base import (Page, copy_details_action, note, refresh_action,  # noqa: E402
                   view_entries_action)

PATTERN_LIMIT = 40
UNIT_LIMIT = 8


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

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("logs", snapshot)
        actions = [refresh_action(), copy_details_action(item is not None)]
        if item is not None and item.kind == "pattern":
            actions.append(view_entries_action())
        return subtitle, tuple(actions)

    @staticmethod
    def _tone(pattern: LogPattern) -> str:
        if pattern.ratio > 0.5:
            return "bad"
        if pattern.ratio:
            return "warn"
        return "good"

    def _matches(self, pattern: LogPattern, query: Query) -> bool:
        if query.filter == "errors" and not pattern.errors:
            return False
        if query.filter == "attention" and pattern.ratio <= 0.5:
            return False
        if query.filter == "running":
            return False
        return query.matches(pattern.template, pattern.unit)

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        selected = [pattern for pattern in snapshot.patterns
                    if self._matches(pattern, query)]
        ordered = [pattern for group in patterns_by_unit(selected)
                   for pattern in group.patterns]
        return [Item("pattern", pattern.identity, pattern.template, pattern.unit,
                     "%d×" % pattern.count, self._tone(pattern), data=pattern)
                for pattern in ordered]

    @staticmethod
    def _unit_rows(units: list[PatternUnit], total: int) -> Gtk.Widget:
        shown = units[:UNIT_LIMIT]
        narrow = is_narrow()
        names = [group.unit for group in shown]
        shares = ["%d%%" % round(100 * group.count / total) if total else "0%"
                  for group in shown]
        counts = ["%d · %s" % (group.count, share)
                  if narrow else "%d" % group.count
                  for group, share in zip(shown, shares)]
        widths = leader_widths(names, counts, shares)
        body = column(2)
        if not narrow:
            body.append(leader_header(widths, title="Unit", current="Reports",
                                      peak="Share"))
        for group, count, share in zip(shown, counts, shares):
            body.append(leader(group.unit, count,
                               group.count / total if total else 0.0,
                               peak="" if narrow else share,
                               tone="bad" if group.errors else "accent",
                               key=group.unit, widths=widths))
        return body

    def _unit_section(self, units: list[PatternUnit], total: int) -> Gtk.Widget:
        section = column(6)
        section.append(heading("Noisy units", len(units)))
        if not units:
            section.append(text("No repeated messages in this range.",
                                "caption", muted=True))
            return Card(child=section)
        section.append(text("Reports and share of the window, loudest source first.",
                            "caption", muted=True, wrap=True))
        section.append(self._unit_rows(units, total))
        if len(units) > UNIT_LIMIT:
            section.append(text("Showing %d of %d units · widen the pattern list "
                                "to see the rest" % (UNIT_LIMIT, len(units)),
                                "caption", muted=True))
        return Card(child=section)

    @staticmethod
    def _pattern_row(item: Item) -> Gtk.Widget:
        """The emitting unit, then the template, then a rate line."""
        pattern = item.data
        body = column(4)
        body.add_css_class("juno-row-card")
        source = text(pattern.unit, "caption", muted=True)
        source.label.set_ellipsize(Pango.EllipsizeMode.END)
        body.append(source)
        title = text(pattern.template, "row-title", wrap=True)
        title.set_hexpand(True)
        title.label.set_lines(5)
        title.label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        title.label.set_ellipsize(Pango.EllipsizeMode.END)
        title.label.set_tooltip_text(pattern.unit + "\n" + pattern.template)
        body.append(title)
        metrics = text(pattern_metric_line(pattern.count, pattern.errors,
                                           pattern.first_seen, pattern.last_seen),
                       "caption", muted=True)
        metrics.set_halign(Gtk.Align.END)
        body.append(metrics)
        return body

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        items = self.items(snapshot, query)
        patterns = [item.data for item in items if isinstance(item.data, LogPattern)]
        occurrences = sum(pattern.count for pattern in patterns)
        top = max((pattern.count for pattern in patterns), default=0)
        units = patterns_by_unit(patterns)
        limit = self._limits.get("logs-patterns", PATTERN_LIMIT)
        shown_items = items[:limit]
        pattern_footer = cap_footer(
            cap_note(len(shown_items), len(items), "patterns"),
            widen_limit(self._limits, "logs-patterns", limit, len(items)),
            remaining=len(items) - len(shown_items))

        page.append(self._unit_section(units, occurrences))

        section = column(6)
        section.append(heading("Message patterns", len(items)))
        caption = pattern_caption(len(items), occurrences, top, len(units))
        if caption:
            section.append(text(caption, "caption", muted=True))
        if query.range != "all" or query.boot_id:
            section.append(text(query_window_label(query), "caption", muted=True))
        section.append(select_list(
            shown_items, self._pick, self._pattern_row, label="Log patterns",
            key="logs-patterns", empty_text=note("patterns", snapshot)))
        if pattern_footer is not None:
            section.append(pattern_footer)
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
        if item is None or item.kind != "pattern":
            body.append(text("No pattern on this page.", "body", muted=True))
            return body
        pattern = (item.data if isinstance(item.data, LogPattern) else
                   next((p for p in snapshot.patterns if p.identity == item.key),
                        None))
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
