"""Overview: identity, health, resource leaders, connectivity and boot."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, ProgressLine  # noqa: E402

from ..derive import merge_network  # noqa: E402
from ..model import (Query, Resource, Snapshot, failure_detail,  # noqa: E402
                     format_full_time)
from ..states import HeaderAction, header_subtitle  # noqa: E402
from ..widgets import (Item, card_grid, column, fact_line,  # noqa: E402
                       fact_table, facts, format_bytes, format_count, format_ns,
                       format_seconds, heading, icon_button,
                       is_narrow, leader, leader_header, leader_widths,
                       page_header, pill, row, select_list, show_more, spark,
                       stat_cell, text)
from .base import Page, copy_details_action, note, refresh_action  # noqa: E402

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

FAILURE_UNIT_LIMIT = 5
ACTIVE_UNITS_TONE = "accent"


def _copy_health() -> None:
    from ..window import active_window
    window = active_window()
    if window is not None:
        window.copy_health()


class OverviewPage(Page):
    key = "overview"
    title = "Overview"
    icon = "layout-dashboard"
    filters = (("all", "Everything", "list"),
               ("attention", "Needs attention", "circle-alert"),
               ("running", "Active", "check"),
               ("errors", "Failing units", "triangle-alert"))

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("overview", snapshot)
        return subtitle, (refresh_action(), copy_details_action(item is not None))

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        result = []
        for resource in snapshot.resources:
            item = Item("unit", resource.unit, resource.unit, resource.slice,
                        format_ns(resource.cpu_total_ns), self._tone(resource))
            if not self._keep(item, query.filter, resource, snapshot):
                continue
            if query.matches(item.title, item.subtitle, item.meta):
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

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        from ..window import active_window
        window = active_window()
        metric_key = window.metric_page if window is not None else None
        if metric_key:
            return self._table_page(snapshot, query, metric_key)

        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        page.append(self._health(snapshot))
        page.append(self._health_signals(snapshot))

        for key, title, metric, label, peak_of in LEADER_METRICS:
            ranked = sorted(snapshot.resources, key=metric, reverse=True)
            if not ranked:
                continue
            matching = [r for r in ranked if query.matches(r.unit, r.slice)]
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
                self._pick,
                lambda item: self._leader_row(
                    item, values.get(item.key, 0) / peak,
                    label(values.get(item.key, 0)),
                    label(peaks.get(item.key, 0)), key, widths),
                key=key, empty_text=note("list", snapshot),
                header=leader_header(widths) if top else None))
            page.append(Card(child=section))

        page.append(self._identity(snapshot))
        page.append(self._boot(snapshot))
        page.append(self._boot_transitions(snapshot))
        page.append(self._connectivity(snapshot))
        return page

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.open_detail(item)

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

    def _table_page(self, snapshot: Snapshot, query: Query,
                    key: str) -> Gtk.Widget:
        definition = next((m for m in LEADER_METRICS if m[0] == key), None)
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)
        from ..window import active_window
        window = active_window()
        subtitle, actions = self.header(snapshot, None)
        header = (page_header(window.trail, subtitle=subtitle, actions=actions)
                  if window is not None else Gtk.Box())
        page.append(header)
        if definition is None:
            page.append(text("Unknown table.", "body", muted=True))
            return page
        _key, title, metric, label, peak_of = definition
        ranked = sorted(snapshot.resources, key=metric, reverse=True)
        matching = [r for r in ranked if query.matches(r.unit, r.slice)]
        peak = max((metric(r) for r in matching), default=0) or 1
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
                self._pick,
                lambda item: self._leader_row(
                    item, values.get(item.key, 0) / peak,
                    label(values.get(item.key, 0)),
                    label(peaks.get(item.key, 0)), key, widths),
                key="table-" + key, empty_text=note("list", snapshot),
                header=leader_header(widths)))
        else:
            section.append(select_list([], self._pick,
                                       lambda item: Gtk.Box(),
                                       key="table-" + key,
                                       empty_text=note("list", snapshot)))
        page.append(Card(child=section))
        return page

    @staticmethod
    def _identity(snapshot: Snapshot) -> Gtk.Widget:
        ident = snapshot.identity
        section = column(6)
        section.append(heading("About the system"))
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
        if health.degraded:
            title.append(Gtk.Box(hexpand=True))
            title.append(icon_button(
                "copy", "Copy health details", _copy_health,
                tooltip="Copy health details for sharing",
                css_class="juno-section-action"))
        section.append(title)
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
        bar = ProgressLine(health.units_active / total,
                           label="Active units " + ratio,
                           tone=ACTIVE_UNITS_TONE)
        section.append(bar)
        section.append(fact_line("System state", health.system_state))
        if health.system_state.lower() == "degraded" and health.failed_unit_names:
            names_label = text("Failing units (per-unit state)", "label", muted=True)
            names_label.label.set_tooltip_text(
                "Named by UnitActiveState=failed or a nonzero StatusErrno "
                "in the per-unit report.")
            section.append(names_label)
            for name in health.failed_unit_names[:FAILURE_UNIT_LIMIT]:
                narrow = is_narrow()
                line = column(2) if narrow else row(8)
                label = text(name, "body")
                label.set_valign(Gtk.Align.START)
                if not narrow:
                    label.set_size_request(132, -1)
                label.label.set_ellipsize(Pango.EllipsizeMode.END)
                label.label.set_tooltip_text(name)
                line.append(label)
                detail_text = failure_detail(name, snapshot)
                detail = text(detail_text, "caption", muted=True, wrap=True)
                detail.set_hexpand(True)
                detail.set_valign(Gtk.Align.START)
                detail.label.set_lines(3)
                detail.label.set_ellipsize(Pango.EllipsizeMode.END)
                detail.label.set_tooltip_text(detail_text)
                line.append(detail)
                section.append(line)
            extra = len(health.failed_unit_names) - FAILURE_UNIT_LIMIT
            if extra > 0:
                section.append(text("+%d more" % extra, "caption", muted=True))
        return Card(child=section)

    @staticmethod
    def _health_signals(snapshot: Snapshot) -> Gtk.Widget:
        health = snapshot.health
        section = column(6)
        section.append(heading("Signals"))
        section.append(card_grid([
            stat_cell("Failed units (state totals)", health.units_failed,
                      tooltip="UnitsByStateTotal with state=failed in the manager "
                              "report. This count can differ from the per-unit "
                              "failing-unit list in Health."),
            stat_cell("Jobs queued", health.jobs_queued,
                      tooltip="Jobs waiting in the systemd manager queue. A queue "
                              "that stays non-zero can mean a unit is stuck or "
                              "waiting on a dependency."),
            stat_cell("Manager reloads", health.reloads,
                      tooltip="How many times systemd reloaded its configuration "
                              "since boot. Frequent reloads point to repeated "
                              "configuration changes."),
            stat_cell("Restarts since booting", health.restarts),
            stat_cell("Units with error codes", health.status_errno_units,
                      tooltip="Units with a nonzero systemd status errno."),
            stat_cell("Recent error rate", "%.1f/min" % health.error_log_rate),
        ]))
        return Card(child=section)

    @staticmethod
    def _connectivity(snapshot: Snapshot) -> Gtk.Widget:
        conn = merge_network(snapshot.connectivity, snapshot.network)
        section = column(6)
        label = heading("Connectivity")
        if conn.available:
            label.append(pill("Available", "good"))
        section.append(label)
        rows = [
            ("Wi-Fi", conn.ssid),
            ("Access point", conn.access_point),
            ("Ethernet", conn.ethernet),
            ("DNS", ", ".join(conn.dns)),
            ("DNS fallback", conn.dns_fallback),
            ("Tailscale", conn.tailscale),
            ("DERP relay", conn.derp),
            ("Clock", conn.ntp),
            ("Rate limited", "Yes" if conn.rate_limited else "No"),
        ]
        section.append(fact_table([(name, value) for name, value in rows if value]))
        return Card(child=section)

    @staticmethod
    def _boot(snapshot: Snapshot) -> Gtk.Widget:
        section = column(6)
        section.append(heading("Boot performance"))
        boot_id = snapshot.boot_id or (snapshot.boots[0].boot_id if snapshot.boots else "")
        rows: list[tuple[str, object]] = [("Boot ID", boot_id)]
        for info in snapshot.boots[:2]:
            rows.append(("Boot start", format_full_time(info.kernel_start)))
            rows.append(("Graphical finish", format_full_time(info.graphical)))
            if info.start_is_recent(snapshot.taken):
                duration = info.time_to_graphical
                if duration is not None:
                    rows.append(("Time to graphical", format_count(duration)))
            for row in info.slowest[:4]:
                if len(row) != 3:
                    continue
                name, start, finish = row
                rows.append((name, "%s, from %s after boot start"
                             % (format_count(finish - start),
                                format_count(start))))
        if len(rows) > 1:
            section.append(fact_table(rows))
        else:
            section.append(text("No boot metrics in this snapshot.", "body", muted=True))
        if any(info.clock_stepped and info.time_to_graphical is None
               for info in snapshot.boots[:2]):
            section.append(text("Clock changed during boot; boot timing unavailable.",
                                "body", muted=True))
        return Card(child=section)

    @staticmethod
    def _boot_transitions(snapshot: Snapshot) -> Gtk.Widget:
        section = column(6)
        section.append(heading("Latest unit transitions"))
        caption = text("Started after graphical finish, most recent first. These "
                       "never affect boot duration.", "caption",
                       muted=True, wrap=True)
        section.append(caption)
        steps = snapshot.boots[0].steps if snapshot.boots else []
        rows = [(row[0], "%s after boot start" % format_count(row[2]))
                for row in steps[:4] if len(row) == 3]
        if rows:
            section.append(fact_table(rows))
        else:
            section.append(text("No unit started after graphical finish in this "
                                "snapshot.", "body", muted=True))
        return Card(child=section)

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "unit":
            body.append(text("No resource on this page.", "body", muted=True))
            return body
        resource = next((r for r in snapshot.resources if r.unit == item.key), None)
        unit = next((u for u in snapshot.units if u.name == item.key), None)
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
