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


def phase_bar_stops(phases, total: float):
    from ..derive import boot_phase_stops
    return boot_phase_stops(phases, total)

LEADER_METRICS = (
    ("cpu-since-boot", "CPU since boot", lambda r: r.cpu_total_ns, format_ns,
     None, False, True),
    ("memory", "Memory", lambda r: r.memory_current, format_bytes,
     lambda r: r.memory_peak, True, False),
    ("io-read", "IO read", lambda r: r.io_read_bytes, format_bytes,
     None, False, True),
    ("tasks", "Tasks", lambda r: r.tasks, str,
     None, False, True),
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
        boot_key = window.boot_analysis if window is not None else None
        if boot_key == "boot-analysis":
            return self._boot_analysis_page(snapshot, query)

        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        page.append(self._health(snapshot))
        page.append(self._health_signals(snapshot))

        for key, title, metric, label, peak_of, against_total, cumulative in LEADER_METRICS:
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
            if against_total:
                denom = snapshot.identity.memory_bytes or peak
                fractions = {unit: values[unit] / denom for unit in values}
            else:
                fractions = {unit: values[unit] / peak for unit in values}
            if peak_of is not None:
                peaks = {r.unit: max(peak_of(r), metric(r)) for r in top}
                peak_labels = [label(peaks[r.unit]) for r in top]
            else:
                peaks = {}
                peak_labels = []
            shown = [label(values[r.unit]) for r in top]
            widths = leader_widths(
                [r.unit for r in top], shown, peak_labels)
            header_peak = "" if cumulative else "Peak"
            section.append(select_list(
                [Item("unit", r.unit, r.unit, r.slice, label(values[r.unit]))
                 for r in top],
                self._pick,
                lambda item, f=fractions, p=peaks: self._leader_row(
                    item, f.get(item.key, 0),
                    label(values.get(item.key, 0)),
                    label(p.get(item.key, 0)) if p else "", key, widths),
                key=key, empty_text=note("list", snapshot),
                header=leader_header(widths, peak=header_peak) if top else None))
            page.append(Card(child=section))

        page.append(self._identity(snapshot))
        page.append(self._boot(snapshot))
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

    @staticmethod
    def _open_boot_analysis() -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.open_boot_analysis()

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
        _key, title, metric, label, peak_of, against_total, cumulative = definition
        ranked = sorted(snapshot.resources, key=metric, reverse=True)
        matching = [r for r in ranked if query.matches(r.unit, r.slice)]
        peak = max((metric(r) for r in matching), default=0) or 1
        section = column(6)
        section.append(heading(title, len(matching)))
        if matching:
            values = {r.unit: metric(r) for r in matching}
            if against_total:
                denom = snapshot.identity.memory_bytes or peak
                fracs = {u: values[u] / denom for u in values}
            else:
                fracs = {u: values[u] / peak for u in values}
            if peak_of is not None:
                peaks = {r.unit: max(peak_of(r), metric(r)) for r in matching}
                peak_labels = [label(peaks[r.unit]) for r in matching]
            else:
                peaks = {}
                peak_labels = []
            shown = [label(values[r.unit]) for r in matching]
            widths = leader_widths([r.unit for r in matching], shown, peak_labels)
            header_peak = "" if cumulative else "Peak"
            section.append(select_list(
                [Item("unit", r.unit, r.unit, r.slice, label(values[r.unit]))
                 for r in matching],
                self._pick,
                lambda item, ff=fracs, pp=peaks: self._leader_row(
                    item, ff.get(item.key, 0),
                    label(values.get(item.key, 0)),
                    label(pp.get(item.key, 0)) if pp else "", key, widths),
                key="table-" + key, empty_text=note("list", snapshot),
                header=leader_header(widths, peak=header_peak)))
        else:
            section.append(select_list([], self._pick,
                                       lambda item: Gtk.Box(),
                                       key="table-" + key,
                                       empty_text=note("list", snapshot)))
        page.append(Card(child=section))
        return page

    def _boot_analysis_page(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        from ..window import active_window
        window = active_window()
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)
        subtitle, actions = self.header(snapshot, None)
        header = (page_header(window.trail, subtitle=subtitle, actions=actions)
                  if window is not None else Gtk.Box())
        page.append(header)

        boot = snapshot.boots[0] if snapshot.boots else None
        if boot is None:
            section = column(6)
            section.append(heading("Boot analysis"))
            section.append(text("No boot metrics in this snapshot.", "body", muted=True))
            page.append(Card(child=section))
            return page

        phases = boot.boot_phases
        total = boot.time_to_graphical or sum(s for _, s in phases) or 1.0

        if phases:
            sec = column(6)
            sec.append(heading("Boot phases"))
            sec.append(self._phase_bar(phases, total))
            page.append(Card(child=sec))

        blame = boot.blame or []
        if blame:
            sec = column(6)
            sec.append(heading("Longest to init", len(blame)))
            max_secs = max((s for _, s in blame), default=1.0) or 1.0
            values = {unit: secs for unit, secs in blame}
            shown = [format_count(secs) for _, secs in blame]
            widths = leader_widths([u for u, _ in blame], shown, [])
            sec.append(select_list(
                [Item("unit", unit, unit, "", format_count(secs)) for unit, secs in blame],
                self._pick,
                lambda item: self._blame_row(item, values.get(item.key, 0) / max_secs,
                                             format_count(values.get(item.key, 0)), widths),
                key="boot-blame",
                empty_text=text("No blame data.", "body", muted=True),
                header=leader_header(widths, title="Unit", current="Time", peak="") if blame else None))
            page.append(Card(child=sec))

        chain = boot.critical_chain or []
        if chain:
            sec = column(6)
            sec.append(heading("Critical path"))
            sec.append(self._critical_timeline(chain))
            page.append(Card(child=sec))

        user_blame = boot.user_blame or []
        if user_blame:
            sec = column(6)
            sec.append(heading("User session: longest to init", len(user_blame)))
            max_secs = max((s for _, s in user_blame), default=1.0) or 1.0
            values = {unit: secs for unit, secs in user_blame}
            shown = [format_count(secs) for _, secs in user_blame]
            widths = leader_widths([u for u, _ in user_blame], shown, [])
            sec.append(select_list(
                [Item("unit", unit, unit, "", format_count(secs)) for unit, secs in user_blame],
                self._pick,
                lambda item: self._blame_row(item, values.get(item.key, 0) / max_secs,
                                             format_count(values.get(item.key, 0)), widths),
                key="boot-user-blame",
                empty_text=text("No user blame data.", "body", muted=True),
                header=leader_header(widths, title="Unit", current="Time", peak="") if user_blame else None))
            page.append(Card(child=sec))

        user_chain = boot.user_critical_chain or []
        if user_chain:
            sec = column(6)
            sec.append(heading("User session: critical path"))
            sec.append(self._critical_timeline(user_chain))
            page.append(Card(child=sec))

        slowest = boot.slowest or []
        if slowest:
            sec = column(6)
            sec.append(heading("Slowest activation (reference)"))
            rows = []
            for row_data in slowest[:8]:
                if len(row_data) != 3:
                    continue
                name, start, finish = row_data
                rows.append((name, "%s, from %s after boot start"
                             % (format_count(finish - start), format_count(start))))
            if rows:
                sec.append(fact_table(rows))
            page.append(Card(child=sec))

        if not phases and not blame and not chain and not slowest:
            sec = column(6)
            sec.append(heading("Boot analysis"))
            sec.append(text("No boot entry yet. After refresh, analysis appears when sources are available.",
                            "body", muted=True))
            page.append(Card(child=sec))

        return page

    @staticmethod
    def _blame_row(item: Item, fraction: float, value: str,
                   widths: tuple[int, int, int]) -> Gtk.Widget:
        line = leader(item.title, value, fraction, peak="", key="boot-blame",
                      widths=widths)
        line.add_css_class("juno-row-card")
        return line

    @staticmethod
    def _critical_timeline(chain: list[dict]) -> Gtk.Widget:
        box = column(4)
        box.add_css_class("juno-critical-timeline")
        for entry in chain[:20]:
            unit = str(entry.get("unit", ""))
            at_val = entry.get("at", 0)
            plus_val = entry.get("plus", 0)
            depth = int(entry.get("depth", 0) or 0)
            try:
                at_secs = float(at_val)
            except (TypeError, ValueError):
                at_secs = 0.0
            try:
                plus_secs = float(plus_val)
            except (TypeError, ValueError):
                plus_secs = 0.0
            line = row(8)
            indent = Gtk.Box()
            indent.set_size_request(max(0, depth * 16), -1)
            line.append(indent)
            dot_box = column(2)
            dot_box.set_valign(Gtk.Align.CENTER)
            dot = Gtk.Box()
            dot.set_size_request(8, 8)
            if plus_secs > 1.0:
                dot.add_css_class("juno-timeline-dot-warn")
            else:
                dot.add_css_class("juno-timeline-dot")
            dot_box.append(dot)
            line.append(dot_box)
            name = text(unit, "body")
            name.label.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_hexpand(True)
            line.append(name)
            time_label = text(format_count(plus_secs) if plus_secs else format_count(at_secs),
                              "caption", muted=True)
            line.append(time_label)
            box.append(line)
        return box

    @staticmethod
    def _phase_bar(phases: list[tuple[str, float]], total: float) -> Gtk.Widget:
        if total <= 0 or not phases:
            return Gtk.Box()
        outer = column(4)
        summary = "Phases: " + " \u00b7 ".join(
            "%s %s" % (name.title(), format_count(secs)) for name, secs in phases)
        label_row = row(8)
        label_row.append(text(summary, "label", muted=True, wrap=True))
        label_row.append(Gtk.Box(hexpand=True))
        label_row.append(text(format_count(total), "caption", muted=True))
        outer.append(label_row)

        from ..derive import PHASE_COLORS
        rgb_colors = {
            name: tuple(int(hex_col.lstrip("#")[i:i+2], 16) / 255.0
                        for i in (0, 2, 4))
            for name, hex_col in PHASE_COLORS.items()
        }

        def draw_area(_area, cr, width, height):
            if width <= 0 or height <= 0:
                return
            r = height / 2.0
            cr.save()
            cr.new_path()
            cr.arc(r, r, r, 3.1415926535, 4.71238898)
            cr.line_to(width - r, 0)
            cr.arc(width - r, r, r, -1.57079633, 1.57079633)
            cr.line_to(r, height)
            cr.arc(r, r, r, 1.57079633, 3.1415926535)
            cr.close_path()
            cr.clip()
            x = 0.0
            for name, secs in phases:
                if total <= 0:
                    continue
                frac = max(0.0, secs / total)
                w = frac * width
                if w < 0.5:
                    continue
                rc, gc, bc = rgb_colors.get(name, (0.5, 0.5, 0.5))
                cr.set_source_rgb(rc, gc, bc)
                cr.rectangle(x, 0, w + 1, height)
                cr.fill()
                x += w
            cr.restore()

        bar = Gtk.DrawingArea()
        bar.set_content_width(200)
        bar.set_content_height(16)
        bar.set_hexpand(True)
        bar.set_draw_func(draw_area)
        bar.add_css_class("juno-phase-bar")
        outer.append(bar)
        return outer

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
        ]
        if conn.rate_limited:
            rows.append(("Rate limited", "Yes"))
        built = [(name, value) for name, value in rows if value]
        if built:
            section.append(fact_table(built))
        else:
            section.append(text("No connectivity data in this snapshot.",
                                "body", muted=True))
        return Card(child=section)

    @staticmethod
    def _boot(snapshot: Snapshot) -> Gtk.Widget:
        section = column(6)
        header_row = heading("Boot performance")
        boot = snapshot.boots[0] if snapshot.boots else None
        has_analysis = bool(boot and (boot.blame or boot.critical_chain or boot.boot_phases))
        if has_analysis:
            header_row.append(Gtk.Box(hexpand=True))
            header_row.append(show_more("View analysis",
                                        lambda: OverviewPage._open_boot_analysis(),
                                        at_end=False))
        section.append(header_row)
        clock_warned = any(info.clock_stepped and info.time_to_graphical is None
                           for info in snapshot.boots[:2])
        boot_id = snapshot.boot_id or (snapshot.boots[0].boot_id if snapshot.boots else "")
        rows: list[tuple[str, object]] = [("Boot ID", boot_id)]
        for info in snapshot.boots[:2]:
            if info.kernel_start or not clock_warned:
                rows.append(("Boot start", format_full_time(info.kernel_start)))
            if info.graphical or not clock_warned:
                rows.append(("Graphical finish", format_full_time(info.graphical)))
            if info.start_is_recent(snapshot.taken):
                duration = info.time_to_graphical
                if duration is not None:
                    rows.append(("Time to graphical", format_count(duration)))
            phases = info.boot_phases
            if phases:
                total = info.time_to_graphical or sum(s for _, s in phases) or 1.0
                section.append(OverviewPage._phase_bar(phases, total))
            for row_data in info.slowest[:4]:
                if len(row_data) != 3:
                    continue
                name, start, finish = row_data
                rows.append((name, "%s, from %s after boot start"
                             % (format_count(finish - start),
                                format_count(start))))
        has_times = any(name in ("Boot start", "Graphical finish", "Time to graphical")
                        for name, _ in rows)
        boot_id_row = [r for r in rows if r[0] == "Boot ID" and r[1]]
        if has_times or boot_id_row or len(rows) > 1:
            section.append(fact_table(rows))
        else:
            section.append(text("No boot metrics in this snapshot.", "body", muted=True))
        if clock_warned:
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
