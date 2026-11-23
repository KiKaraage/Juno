"""Units: inventory, state matrix and the flapping tracker."""
from __future__ import annotations

from collections import Counter

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, ListEmptyState  # noqa: E402

from ..model import Snapshot, Unit  # noqa: E402
from ..widgets import (Item, card_grid, column, fact_line, facts, format_time,  # noqa: E402
                       heading, is_narrow, item_row, pill, row, select_list,
                       stat_cell, table_rows, text)
from .base import Page, matches, note  # noqa: E402


class UnitsPage(Page):
    key = "units"
    title = "Units"
    icon = "server"
    filters = (("all", "Everything", "list"),
               ("attention", "Needs attention", "circle-alert"),
               ("running", "Active", "check"),
               ("errors", "Failed", "triangle-alert"))

    @staticmethod
    def _tone(unit: Unit) -> str:
        if unit.failing:
            return "bad"
        if unit.restarting:
            return "warn"
        if unit.active_state == "active":
            return "good"
        return "off"

    @staticmethod
    def _keep(unit: Unit, filter: str) -> bool:
        if filter == "attention":
            return unit.failing or unit.restarting
        if filter == "running":
            return unit.active_state == "active"
        if filter == "errors":
            return unit.failing
        return True

    def items(self, snapshot: Snapshot, query: str = "", filter: str = "all") -> list[Item]:
        result = []
        for unit in snapshot.units:
            if not self._keep(unit, filter):
                continue
            if not matches(query, unit.name, unit.description, unit.active_state,
                           unit.load_state, unit.enabled):
                continue
            result.append(Item("unit", unit.scope + ":" + unit.name, unit.name,
                               unit.description, unit.active_state, self._tone(unit)))
        return result

    def render(self, snapshot: Snapshot, query: str, filter: str,
               selected: Item | None) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        counts = Counter(u.active_state or "unknown" for u in snapshot.units)
        top = counts.most_common(8)
        matrix = column(10)
        matrix.append(heading("State matrix", len(snapshot.units)))
        if len(counts) > len(top):
            matrix.append(text("Top %d of %d states" % (len(top), len(counts)),
                               "caption", muted=True))
        if top:
            matrix.append(card_grid([stat_cell(state, count) for state, count in top]))
        else:
            matrix.append(ListEmptyState("No units reported by this host."))
        page.append(Card(child=matrix))

        flapping = [u for u in snapshot.units if u.restarting]
        if flapping:
            section = column(10)
            section.append(heading("Flapping tracker", len(flapping)))
            section.append(text("Restarts and state changes in the last hour.",
                                "caption", muted=True))
            top = sorted(flapping, key=lambda u: (-u.n_restarts, u.name))[:8]
            if is_narrow():
                for unit in top:
                    section.append(self._flapping_compact(unit))
            else:
                section.append(table_rows(
                    [("Unit", 240, "row-title"), ("Restarts", 70, "numeric"),
                     ("Changes/h", 80, "numeric"), ("Last change", 96, "caption")],
                    [[u.name, u.n_restarts, u.changes_last_hour,
                      format_time(u.state_change_ts)] for u in top]))
            page.append(Card(child=section))

        items = self.items(snapshot, query, filter)
        section = column(6)
        label = heading("Inventory", len(items))
        if snapshot.mode != "live":
            label.append(pill(snapshot.mode.title(), "warn" if snapshot.mode == "partial" else "off"))
        section.append(label)
        section.append(select_list(items, self._pick, selected, item_row, label="Units",
                                   key="units-inventory", empty_text=note("list", snapshot)))
        page.append(Card(child=section))
        return page

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.select(item)

    @staticmethod
    def _flapping_compact(unit: Unit) -> Gtk.Widget:
        """Two lines when the island is too narrow for four table columns."""
        body = column(2)
        body.add_css_class("juno-table-row")
        top = row(6)
        name = text(unit.name, "row-title")
        name.label.set_ellipsize(Pango.EllipsizeMode.END)
        name.label.set_tooltip_text(unit.name)
        top.append(name)
        top.append(text(format_time(unit.state_change_ts), "caption", muted=True))
        body.append(top)
        body.append(text("%d restarts · %d changes/h" %
                         (unit.n_restarts, unit.changes_last_hour), "caption", muted=True))
        return body

    def details(self, snapshot: Snapshot, selected: Item | None) -> Gtk.Widget:
        body = column(10)
        if selected is None or selected.kind != "unit":
            body.append(text("Select a unit to see its state and history.", "body", muted=True))
            return body
        name = selected.key.split(":", 1)[-1]
        unit = next((u for u in snapshot.units
                     if u.name == name and selected.key == u.scope + ":" + u.name), None)
        body.append(text(selected.title, "title-2", wrap=True))
        if unit is None:
            body.append(text("No longer present in this snapshot.", "body", muted=True))
            return body
        body.append(Card(child=facts([
            ("Scope", unit.scope),
            ("Active state", unit.active_state),
            ("Sub state", "—"),
            ("Load state", unit.load_state),
            ("Enablement", unit.enabled),
            ("Description", unit.description),
            ("Restarts", unit.n_restarts),
            ("Status errno", unit.status_errno),
            ("State changed", format_time(unit.state_change_ts)),
            ("Active since", format_time(unit.active_ts)),
            ("Changes this hour", unit.changes_last_hour),
            ("Flapping", unit.flapping),
        ])))
        return body
