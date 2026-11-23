"""Overview: identity, health, resource leaders, connectivity and boot."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
from luma_appkit import Card, ProgressLine  # noqa: E402

from ..model import Resource, Snapshot  # noqa: E402
from ..widgets import (Item, card_grid, column, fact_line, facts,  # noqa: E402
                       format_bytes, format_ns, format_seconds, format_time,
                       heading, leader, pill, row, select_list, spark,
                       stat_cell, text)
from .base import Page, matches, note  # noqa: E402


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
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        page.append(self._boot(snapshot))
        page.append(self._health(snapshot))
        page.append(self._health_signals(snapshot))

        for title, metric, label in (
            ("CPU since boot", lambda r: r.cpu_total_ns, format_ns),
            ("Memory peak", lambda r: r.memory_peak, format_bytes),
            ("IO read", lambda r: r.io_read_bytes, format_bytes),
            ("Tasks", lambda r: r.tasks, str),
        ):
            top = sorted(snapshot.resources, key=metric, reverse=True)[:5]
            if not top:
                continue
            peak = max(metric(r) for r in top) or 1
            section = column(6)
            section.append(heading(title, len(top)))
            show = [r for r in top if matches(query, r.unit, r.slice)]
            values = {r.unit: metric(r) for r in show}
            section.append(select_list(
                [Item("unit", r.unit, r.unit, r.slice, label(values[r.unit])) for r in show],
                self._pick, selected,
                lambda item: self._leader_row(
                    item, values.get(item.key, 0) / peak, label(values.get(item.key, 0))),
                key="overview-" + title.lower().replace(" ", "-"),
                empty_text=note("list", snapshot)))
            page.append(Card(child=section))

        page.append(self._connectivity(snapshot))
        page.append(self._identity(snapshot))
        return page

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.select(item)

    @staticmethod
    def _leader_row(item: Item, fraction: float, meta: str) -> Gtk.Widget:
        line = leader(item.title, meta, fraction)
        line.add_css_class("juno-row-card")
        return line

    @staticmethod
    def _identity(snapshot: Snapshot) -> Gtk.Widget:
        ident = snapshot.identity
        section = column(6)
        section.append(heading("Identity & posture"))
        section.append(facts([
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
        ]))
        section.append(fact_line("Boot ID", snapshot.boot_id))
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
            section.append(text(" · ".join(health.reasons), "caption", muted=True, wrap=True))
        section.append(fact_line("System state", health.system_state))
        total = health.units_total or 1
        bar = ProgressLine(health.units_active / total,
                           label="%d active of %d" % (health.units_active,
                                                      health.units_total), tone="good")
        section.append(bar)
        # ProgressLine's label is accessibility-only; show the number too.
        section.append(text("%d active of %d" % (health.units_active,
                                                 health.units_total), "caption", muted=True))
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
                                   format_seconds(duration) if duration else "—"))
            for name, when in info.slowest[:4]:
                cells.append(stat_cell(name, "at " + format_time(when)))
        if cells:
            section.append(card_grid(cells))
        else:
            section.append(text("No boot metrics in this snapshot.", "body", muted=True))
        if any(info.clock_stepped and info.time_to_graphical is None
               for info in snapshot.boots[:2]):
            section.append(text("Clock changed during boot; boot timing unavailable.",
                                "body", muted=True))
        return Card(child=section)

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
