"""Units: inventory, state matrix and the flapping tracker."""
from __future__ import annotations

from collections import Counter

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, Disclosure, Inset, ListEmptyState  # noqa: E402

from ..derive import LIFECYCLE_BUCKETS, classify_units  # noqa: E402
from ..model import Query, Snapshot, Unit  # noqa: E402
from ..states import HeaderAction, header_subtitle  # noqa: E402
from ..widgets import (Item, cap_footer, card_grid,  # noqa: E402
                       column, dot, facts, format_time, heading, item_row, pill, row,
                       select_list, stat_cell, table_rows, text, widen_limit)
from .base import (Page, copy_details_action, note, refresh_action,  # noqa: E402
                   show_logs_action)

INVENTORY_LIMIT = 32


class UnitsPage(Page):
    key = "units"
    title = "Units"
    icon = "server"
    filters = (("all", "Everything", "list"),
               ("attention", "Needs attention", "circle-alert"),
               ("running", "Active", "check"),
               ("errors", "Failed", "triangle-alert"))

    def __init__(self) -> None:
        self._bucket_open: dict[str, bool] = {}
        self._limits: dict[str, int] = {}

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("units", snapshot)
        actions = [refresh_action(), copy_details_action(item is not None)]
        if item is not None and item.kind == "unit":
            actions.append(show_logs_action())
        return subtitle, tuple(actions)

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

    def filtered_units(self, snapshot: Snapshot,
                       query: Query = Query()) -> list[Unit]:
        result = []
        for unit in snapshot.units:
            if not self._keep(unit, query.filter):
                continue
            if not query.matches(unit.name, unit.description, unit.active_state,
                                 unit.load_state, unit.enabled):
                continue
            result.append(unit)
        return result

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        return [Item("unit", unit.scope + ":" + unit.name, unit.name,
                     unit.description, unit.active_state, self._tone(unit))
                for unit in self.filtered_units(snapshot, query)]

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        counts = Counter(u.active_state or "unknown" for u in snapshot.units)
        top = counts.most_common(8)
        matrix = column(10)
        matrix.append(heading("State matrix"))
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
            section = column(6)
            section.append(heading("Flapping tracker", len(flapping)))
            section.append(text("Restarts and state changes in the last hour.",
                                "caption", muted=True))
            top = sorted(flapping, key=lambda u: (-u.n_restarts, u.name))[:8]
            inset = Inset(padding="list")
            inner = column(6)
            for unit in top:
                app_row = column(6)
                app_row.set_margin_top(4)
                app_row.set_margin_bottom(4)

                top_line = row(10)
                top_line.append(dot(self._tone(unit)))
                name_label = text(unit.name, "row-title")
                name_label.set_hexpand(True)
                name_label.label.set_ellipsize(Pango.EllipsizeMode.END)
                name_label.label.set_tooltip_text(unit.name)
                top_line.append(name_label)
                count_label = text(
                    "%d restart%s \u00b7 %d change%s/h" % (
                        unit.n_restarts, "" if unit.n_restarts == 1 else "s",
                        unit.changes_last_hour, "" if unit.changes_last_hour == 1 else "s"),
                    "caption", muted=True)
                top_line.append(count_label)
                top_line.set_hexpand(True)
                app_row.append(top_line)

                second = text(
                    "%s \u00b7 Last change %s" % (unit.name, format_time(unit.state_change_ts)),
                    "caption", muted=True)
                second.set_hexpand(True)
                second.label.set_ellipsize(Pango.EllipsizeMode.END)
                second.set_margin_start(18)
                app_row.append(second)

                entries = self._unit_log_entries(unit, snapshot.logs)
                for le in entries[:5]:
                    snippet = (le.message or "").strip().replace("\n", " ")
                    if len(snippet) > 160:
                        snippet = snippet[:157] + "..."
                    log_line = text(snippet, "caption", muted=True)
                    log_line.set_hexpand(True)
                    log_line.label.set_ellipsize(Pango.EllipsizeMode.END)
                    log_line.set_margin_start(18)
                    app_row.append(log_line)
                if len(entries) > 5:
                    more = text("+%d more" % (len(entries) - 5), "caption", muted=True)
                    more.set_margin_start(18)
                    app_row.append(more)

                button = Gtk.Button()
                button.add_css_class("juno-app-log-row")
                button.set_child(app_row)
                button.connect("clicked", lambda _b, u=unit: self._open_unit(u))
                inner.append(button)
            inset.append(inner)
            section.append(inset)
            if len(flapping) > 8:
                section.append(text(
                    "Showing 8 of %d flapping units" % len(flapping),
                    "caption", muted=True))
            page.append(Card(child=section))

        units = self.filtered_units(snapshot, query)
        grouped = classify_units(units)
        for key, title in LIFECYCLE_BUCKETS:
            bucket = grouped[key]
            list_key = "units-" + key
            limit = self._limits.get(list_key, INVENTORY_LIMIT)
            shown = bucket[:limit]
            listing = select_list(
                [Item("unit", u.scope + ":" + u.name, u.name, u.description,
                      u.active_state, self._tone(u)) for u in shown],
                self._pick, item_row, label=title,
                key="units-" + key, empty_text=note("list", snapshot))
            body = column(6)
            body.append(listing)
            footer = cap_footer(
                widen_limit(self._limits, list_key, limit, len(bucket)),
                remaining=len(bucket) - len(shown))
            if footer is not None:
                body.append(footer)
            if key == "active":
                section = column(6)
                label = heading(title, len(bucket))
                if snapshot.mode != "live":
                    label.append(pill(snapshot.mode.title(),
                                      "warn" if snapshot.mode == "partial" else "off"))
                section.append(label)
                section.append(body)
                page.append(Card(child=section))
                continue
            page.append(Disclosure(
                "%s (%d)" % (title, len(bucket)),
                content=body, form="card",
                expanded=self._bucket_open.get(key, False),
                on_toggled=lambda opened, k=key: self._bucket_open.__setitem__(k, opened)))
        return page

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.open_detail(item)

    @staticmethod
    def _unit_log_entries(unit: Unit, logs, limit: int = 200):
        name = (unit.name or "").lower()
        matched = []
        for entry in logs:
            u = (entry.unit or "").lower()
            ident = (entry.identifier or "").lower()
            uu = (entry.user_unit or "").lower()
            if name and (name in u or name in uu or name in ident):
                matched.append(entry)
        matched.sort(key=lambda e: -e.t)
        return matched[:limit]

    @staticmethod
    def _open_unit(unit: Unit) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            item = Item("unit", unit.scope + ":" + unit.name, unit.name,
                        unit.description, unit.active_state,
                        UnitsPage._tone(unit))
            window.open_detail(item)

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "unit":
            body.append(text("No unit on this page.", "body", muted=True))
            return body
        name = item.key.split(":", 1)[-1]
        unit = next((u for u in snapshot.units
                     if u.name == name and item.key == u.scope + ":" + u.name), None)
        if unit is None:
            try:
                from ..window import active_window as _aw
                win = _aw()
                lg = win.last_good if win is not None else None
                if lg is not None:
                    name2 = item.key.split(":", 1)[-1]
                    unit = next((u for u in lg.units
                                 if u.name == name2 and item.key == u.scope + ":" + u.name), None)
                    if unit is not None:
                        body.append(text("Showing last saved details; live source transiently empty.",
                                        "caption", muted=True, wrap=True))
            except Exception:
                unit = None
        if unit is None:
            body.append(text("No longer present in this snapshot.", "body", muted=True))
            return body
        sec_facts = [
            ("Scope", unit.scope),
            ("Active state", unit.active_state),
            ("Sub state", unit.sub_state or "—"),
            ("Load state", unit.load_state),
            ("Enablement", unit.enabled),
            ("Description", unit.description),
            ("Restarts", unit.n_restarts),
            ("Status errno", unit.status_errno),
            ("State changed", format_time(unit.state_change_ts)),
            ("Active since", format_time(unit.active_ts)),
            ("Changes this hour", unit.changes_last_hour),
            ("Flapping", unit.flapping),
        ]
        if unit.security_score is not None or unit.security_label:
            sec_facts.append(("Security exposure",
                              "%s%s" % (
                                  ("%.1f" % unit.security_score) if unit.security_score is not None else "—",
                                  " (%s)" % unit.security_label if unit.security_label else "")))
        body.append(Card(child=facts(sec_facts)))

        if unit.security_label:
            tone = {"SAFE": "good", "OK": "good", "MEDIUM": "warn",
                    "EXPOSED": "warn", "UNSAFE": "bad"}.get(unit.security_label.upper(), "off")
            label = unit.security_label.upper()
            score = "%.1f" % unit.security_score if unit.security_score is not None else ""
            sec_col = column(6)
            sec_row = row(8)
            from ..widgets import pill as _pill
            sec_row.append(text("Hardening", "label", muted=True))
            sec_row.append(_pill(label, tone))
            if score:
                sec_row.append(text(score, "body"))
            sec_col.append(sec_row)
            sec_col.append(text("From systemd-analyze security. Lower is better. SAFE 0-1, OK 1-4, MEDIUM 4-7, EXPOSED 7-9, UNSAFE 9-10.",
                                "caption", muted=True, wrap=True))
            body.append(Card(child=sec_col))

        entries = self._unit_log_entries(unit, snapshot.logs, limit=500)
        if entries:
            log_section = column(6)
            log_section.append(heading("Logs", len(entries)))
            cols = [("Time", 72, "caption"), ("Level", 48, "caption"),
                    ("Message", 240, "row-wrap")]
            rows = []
            for e in entries:
                level = "ERROR" if e.error else "INFO"
                rows.append([format_time(e.t), level, e.message[:300]])
            log_section.append(table_rows(cols, rows))
            body.append(Card(child=log_section))
        else:
            empty = column(4)
            empty.append(heading("Logs", 0))
            empty.append(text(
                "No log records matched this unit in the current read window.",
                "caption", muted=True, wrap=True))
            body.append(Card(child=empty))

        return body
