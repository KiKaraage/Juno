"""Overview: identity, health, resource leaders, connectivity and boot."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, PageHeader, ProgressLine  # noqa: E402

from ..model import Resource, Snapshot  # noqa: E402
from ..widgets import (Item, card_grid, column, fact_line, fact_table, facts,  # noqa: E402
                       format_bytes, format_duration, format_ns, format_seconds,
                       format_time,
                       heading, is_narrow, leader, leader_header,
                       leader_widths, pill, row, select_list, show_more, spark,
                       stat_cell, text)
from .base import Page, matches, note  # noqa: E402

LEADER_LIMIT = 5

LEADER_METRICS = (
    ("cpu-since-boot", "CPU since boot", lambda r: r.cpu_total_ns, format_ns,
     lambda r: r.cpu_peak_ns),
    ("memory", "Memory", lambda r: r.memory_current, format_bytes,
     lambda r: r.memory_peak),
    ("io-read", "IO read", lambda r: r.io_read_bytes, format_bytes,
     lambda r: r.io_read_peak_bytes),
    ("tasks", "Tasks", lambda r: r.tasks, str,
     lambda r: r.tasks_peak),
)


class OverviewPage(Page):
    key = "overview"
    title = "Overview"
    icon = "layout-dashboard"
    filters = (("all", "Everything", "list"),
               ("attention", "Needs attention", "circle-alert"),
               ("running", "Active", "check"),
               ("errors", "Failing units", "triangle-alert"))

    def items(self, snapshot: Snapshot, query: str = "", filter: str = "all") -> list[Item]:
        result = []
        for resource in snapshot.resources:
            item = Item("unit", resource.unit, resource.unit, resource.slice,
                        format_ns(resource.cpu_total_ns), self._tone(resource))
            if not self._keep(item, filter, resource, snapshot):
                continue
            if matches(query, item.title, item.subtitle, item.meta):
                result.append(item)
        return result[:12]

    @staticmethod
    def _tone(resource: Resource) -> str:
        if resource.memory_peak and resource.memory_current > resource.memory_peak * 0.9:
            return "warn"
        return "good"

    @staticmethod
    def _keep(item: Item, filter: str, resource: Resource,
              snapshot: Snapshot) -> bool:
        if filter == "attention":
            return item.status == "warn"
        if filter == "running":
            return resource.tasks > 0
        if filter == "errors":
            unit = next((u for u in snapshot.units if u.name == resource.unit), None)
            return bool(unit and (unit.failing or unit.restarting))
        return True

    def render(self, snapshot: Snapshot, query: str, filter: str,
               selected: Item | None) -> Gtk.Widget:
        from ..window import active_window
        window = active_window()
        if window is not None and window.detail_page:
            return self._detail_page(snapshot, selected)
        metric_key = window.metric_page if window is not None else None
        if metric_key:
            return self._table_page(snapshot, query, metric_key, selected)

        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        page.append(self._boot(snapshot))
        page.append(self._health(snapshot))
        page.append(self._health_signals(snapshot))

        for key, title, metric, label, peak_of in LEADER_METRICS:
            ranked = sorted(snapshot.resources, key=metric, reverse=True)
            if not ranked:
                continue
            matching = [r for r in ranked if matches(query, r.unit, r.slice)]
            top = matching[:LEADER_LIMIT]
            peak = max((metric(r) for r in matching), default=0) or 1
            remaining = len(matching) - len(top)
            action = (show_more("Show %d more" % remaining,
                                lambda k=key: self._open_table(k), at_end=True)
                      if remaining else None)
            section = column(6)
            section.append(heading(title, len(matching), action=action))
            values = {r.unit: metric(r) for r in top}
            peaks = {r.unit: max(peak_of(r), metric(r)) for r in top}
            shown = [label(values[r.unit]) for r in top]
            peak_labels = [label(peaks[r.unit]) for r in top]
            widths = leader_widths([r.unit for r in top], shown, peak_labels)
            section.append(select_list(
                [Item("unit", r.unit, r.unit, r.slice, label(values[r.unit]))
                 for r in top],
                self._pick, selected,
                lambda item: self._leader_row(
                    item, values.get(item.key, 0) / peak,
                    label(values.get(item.key, 0)),
                    label(peaks.get(item.key, 0)), key, widths),
                key=key, empty_text=note("list", snapshot),
                header=leader_header(widths) if top else None))
            page.append(Card(child=section))

        page.append(self._identity(snapshot))
        page.append(self._connectivity(snapshot))
        return page

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.select(item)

    @staticmethod
    def _leader_row(item: Item, fraction: float, value: str, peak: str,
                    key: str, widths: tuple[int, int, int]) -> Gtk.Widget:
        line = leader(item.title, value, fraction, peak=peak, key=key,
                      widths=widths)
        line.add_css_class("juno-row-card")
        return line

    @staticmethod
    def _open_table(key: str) -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.open_metric_page(key)

    def _detail_page(self, snapshot: Snapshot, selected: Item | None) -> Gtk.Widget:
        """The phone detail view: the same facts and header as the other subpages."""
        from ..window import active_window
        window = active_window()
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)
        if window is None:
            page.append(self.details(snapshot, selected))
            return page
        page.append(PageHeader(window.trail))
        page.append(window.detail_body(self))
        return page

    @classmethod
    def _table_page(cls, snapshot: Snapshot, query: str, key: str,
                    selected: Item | None) -> Gtk.Widget:
        definition = next((m for m in LEADER_METRICS if m[0] == key), None)
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)
        from ..window import active_window
        window = active_window()
        header = PageHeader(window.trail) if window is not None else Gtk.Box()
        page.append(header)
        if definition is None:
            page.append(text("Unknown table.", "body", muted=True))
            return page
        _key, title, metric, label, peak_of = definition
        ranked = sorted(snapshot.resources, key=metric, reverse=True)
        matching = [r for r in ranked if matches(query, r.unit, r.slice)]
        peak = max((metric(r) for r in matching), default=0) or 1
        header.set_meta(["%d rows" % len(matching)])
        section = column(6)
        section.append(heading(title, len(matching)))
        if matching:
            values = {r.unit: metric(r) for r in matching}
            peaks = {r.unit: max(peak_of(r), metric(r)) for r in matching}
            shown = [label(values[r.unit]) for r in matching]
            peak_labels = [label(peaks[r.unit]) for r in matching]
            widths = leader_widths([r.unit for r in matching], shown, peak_labels)
            section.append(select_list(
                [Item("unit", r.unit, r.unit, r.slice, label(values[r.unit]))
                 for r in matching],
                cls._pick, selected,
                lambda item: cls._leader_row(
                    item, values.get(item.key, 0) / peak,
                    label(values.get(item.key, 0)),
                    label(peaks.get(item.key, 0)), key, widths),
                key="table-" + key, empty_text=note("list", snapshot),
                header=leader_header(widths)))
        else:
            section.append(select_list([], cls._pick, selected,
                                       lambda item: Gtk.Box(),
                                       key="table-" + key,
                                       empty_text=note("list", snapshot)))
        page.append(Card(child=section))
        return page

    @staticmethod
    def _identity(snapshot: Snapshot) -> Gtk.Widget:
        ident = snapshot.identity
        section = column(6)
        section.append(heading("Identity & posture"))
        section.append(fact_table([
            ("Host", ident.hostname or "—"),
            ("Operating system", " ".join(x for x in (ident.os_name, ident.os_version) if x) or "—"),
            ("Kernel", ident.kernel),
            ("Architecture", ident.architecture),
            ("CPUs online", ident.cpus or "—"),
            ("Physical memory", format_bytes(ident.memory_bytes) if ident.memory_bytes else "—"),
            ("Hardware", ident.hardware),
            ("Firmware date", ident.firmware_date),
            ("Virtualization", ident.virtualization or "None"),
            ("Uptime", format_seconds(ident.uptime_seconds) if ident.uptime_seconds else "—"),
            ("Boot ID", snapshot.boot_id),
        ]))
        return Card(child=section)

    @staticmethod
    def _health(snapshot: Snapshot) -> Gtk.Widget:
        health = snapshot.health
        section = column(8)
        title = row(8)
        title.append(text("Health", "title-2"))
        badge = pill(health.label, health.level)
        badge.set_valign(Gtk.Align.CENTER)
        title.append(badge)
        section.append(title)
        if health.reasons:
            section.append(text("Why: " + " · ".join(health.reasons),
                                "caption", muted=True, wrap=True))
        else:
            section.append(text("No failing signal in this snapshot.",
                                "caption", muted=True))
        section.append(fact_line("System state", health.system_state))
        total = health.units_total or 1
        caption = row(8)
        name = text("Active units", "caption", muted=True)
        name.set_size_request(110, -1)
        caption.append(name)
        caption.append(Gtk.Box(hexpand=True))
        ratio = "%d of %d" % (health.units_active, health.units_total)
        caption.append(text(ratio + " · %d%%" % round(100 * health.units_active / total),
                            "body" if is_narrow() else "numeric"))
        section.append(caption)
        tone = {"good": "good", "warn": "warning", "bad": "danger"}.get(
            health.level, "neutral")
        bar = ProgressLine(health.units_active / total,
                           label="Active units " + ratio, tone=tone)
        section.append(bar)
        return Card(child=section)

    @staticmethod
    def _health_signals(snapshot: Snapshot) -> Gtk.Widget:
        health = snapshot.health
        return card_grid([
            stat_cell("Failed units", health.units_failed),
            stat_cell("Jobs queued", health.jobs_queued),
            stat_cell("Manager reloads", health.reloads),
            stat_cell("Restarts", health.restarts),
            stat_cell("Units with errno", health.status_errno_units),
            stat_cell("Recent error rate", "%.1f/min" % health.error_log_rate),
        ])

    @staticmethod
    def _connectivity(snapshot: Snapshot) -> Gtk.Widget:
        conn = snapshot.connectivity
        section = column(6)
        label = heading("Connectivity")
        if conn.available:
            label.append(pill("Available", "good"))
        section.append(label)
        section.append(facts([
            ("Wi-Fi", conn.ssid or "—"),
            ("Access point", conn.access_point or "—"),
            ("DNS", ", ".join(conn.dns) if conn.dns else "—"),
            ("DNS fallback", conn.dns_fallback or "—"),
            ("Tailscale", conn.tailscale or "—"),
            ("DERP relay", conn.derp or "—"),
            ("Clock", conn.ntp or "—"),
            ("Rate limited", conn.rate_limited),
        ]))
        return Card(child=section)

    @staticmethod
    def _boot(snapshot: Snapshot) -> Gtk.Widget:
        section = column(10)
        section.append(heading("Boot performance"))
        cells = []
        for info in snapshot.boots[:2]:
            duration = info.time_to_graphical
            cells.append(stat_cell("Time to graphical",
                                   format_duration(duration) if duration else "—"))
            for name, when in info.slowest[:4]:
                cells.append(stat_cell(name, "at " + format_time(when)))
        if cells:
            if is_narrow():
                section.append(OverviewPage._boot_rows(snapshot))
            else:
                section.append(card_grid(cells[:1]))
                section.append(text("Slowest units, time of day", "caption", muted=True))
                section.append(card_grid(cells[1:]))
        else:
            section.append(text("No boot metrics in this snapshot.", "body", muted=True))
        if any(info.clock_stepped and info.time_to_graphical is None
               for info in snapshot.boots[:2]):
            section.append(text("Clock changed during boot; boot timing unavailable.",
                                "body", muted=True))
        return Card(child=section)

    @staticmethod
    def _boot_rows(snapshot: Snapshot) -> Gtk.Widget:
        box = column(2)
        for info in snapshot.boots[:2]:
            duration = info.time_to_graphical
            line = row(8)
            label = text("Time to graphical", "label", muted=True)
            label.set_hexpand(True)
            label.label.set_ellipsize(Pango.EllipsizeMode.END)
            line.append(label)
            line.append(text(format_duration(duration) if duration else "—", "body"))
            line.add_css_class("juno-fact-row")
            box.append(line)
            separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL,
                                      margin_top=6, margin_bottom=6)
            box.append(separator)
            for name, when in info.slowest[:4]:
                line = row(8)
                label = text(name, "label", muted=True)
                label.set_hexpand(True)
                label.label.set_ellipsize(Pango.EllipsizeMode.END)
                label.label.set_tooltip_text(name)
                line.append(label)
                line.append(text(format_time(when), "body"))
                line.add_css_class("juno-fact-row")
                box.append(line)
        return box

    def details(self, snapshot: Snapshot, selected: Item | None) -> Gtk.Widget:
        body = column(10)
        if selected is None or selected.kind != "unit":
            body.append(text("Select a resource leader to see its facts.", "body", muted=True))
            return body
        resource = next((r for r in snapshot.resources if r.unit == selected.key), None)
        unit = next((u for u in snapshot.units if u.name == selected.key), None)
        body.append(text(selected.title, "title-2", wrap=True))
        body.append(Card(child=facts([
            ("Slice", resource.slice if resource else "—"),
            ("CPU total", format_ns(resource.cpu_total_ns) if resource else "—"),
            ("CPU user", format_ns(resource.cpu_user_ns) if resource else "—"),
            ("CPU system", format_ns(resource.cpu_system_ns) if resource else "—"),
            ("Memory current", format_bytes(resource.memory_current) if resource else "—"),
            ("Memory peak", format_bytes(resource.memory_peak) if resource else "—"),
            ("IO read", format_bytes(resource.io_read_bytes) if resource else "—"),
            ("Tasks", resource.tasks if resource else "—"),
            ("State", unit.active_state if unit else "—"),
            ("Restarts", unit.n_restarts if unit else "—"),
        ])))
        if resource and resource.cpu_samples:
            values = [s.value for s in resource.cpu_samples]
            strip = column(4)
            strip.append(text("CPU samples (cumulative)", "label", muted=True))
            strip.append(spark(values))
            body.append(Card(child=strip))
        return body
