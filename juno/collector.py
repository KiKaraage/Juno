"""Merge the streams into one Snapshot.

The collector never invents values. Each provider reports its own status; if
none are usable the result is ``mode="unavailable"`` and the caller keeps the
last good snapshot. Journal reads can be incremental via the stored cursor.

Metric families are indexed once per collection: a systemd-report contains
thousands of rows, and linear scans per lookup would dominate refresh time.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Iterable

from . import model
from .derive import (DerivedViews, corrected_boot_times, build_hardware,
                     latest_units, slowest_units)
from .model import (DEFAULT_LOG_WINDOW, AppFootprint, BootInfo, Health, Identity,
                    LogEntry, ReadWindow, Resource, SecurityEvent, Snapshot,
                    TimelineEvent, Unit, boot_start, in_window, merge_logs,
                    timestamp_us)
from .sources import Sources

_WALL_CLOCK_RE = re.compile(
    r"\bover\s+(\d+(?:\.\d+)?)\s*(ms|s|min|h)?\s+wall clock time\b", re.IGNORECASE)
_WALL_UNITS = {"ms": 0.001, "s": 1.0, "min": 60.0, "h": 3600.0}
_BOOT_CLOCK_SLACK = 30.0


def wall_clock_seconds(message: str) -> float | None:
    """Elapsed time from a systemd 'Consumed ... wall clock time' line."""
    match = _WALL_CLOCK_RE.search(message or "")
    if not match:
        return None
    return float(match.group(1)) * _WALL_UNITS.get((match.group(2) or "s").lower(), 1.0)


class MetricView:
    """One indexed view over system + user systemd-report metrics."""

    def __init__(self, metrics: Iterable[dict[str, Any]]) -> None:
        self._by_name: dict[str, list[tuple[str, dict[str, str], Any]]] = {}
        self._basic: dict[str, Any] = {}
        for item in metrics:
            name = item.get("name", "")
            row = (item.get("object", "") or "", item.get("fields") or {},
                   item.get("value"))
            self._by_name.setdefault(name, []).append(row)
            if name.startswith("io.systemd.Basic."):
                self._basic[name.rsplit(".", 1)[-1]] = item.get("value")

    def values(self, name: str) -> tuple[tuple[str, dict[str, str], Any], ...]:
        return tuple(self._by_name.get(name, ()))

    def first(self, name: str, default: Any = None) -> Any:
        rows = self._by_name.get(name)
        return rows[0][2] if rows else default

    def basic(self, leaf: str, default: Any = "") -> Any:
        return self._basic.get(leaf, default)

    @staticmethod
    def as_int(value: Any) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0


class Collector:
    def __init__(self, sources: Sources | None = None) -> None:
        self.sources = sources or Sources()
        self.derived = DerivedViews()

    # -- main --------------------------------------------------------------

    def collect(self, previous: Snapshot | None = None, *,
                window: ReadWindow = DEFAULT_LOG_WINDOW,
                force: bool = False,
                matches: tuple = ()) -> Snapshot:
        report = self.sources.systemd_report()
        user_report = self.sources.systemd_report(user=True)
        units_live = self.sources.systemctl(force=force)
        units_user = self.sources.systemctl(user=True, force=force)
        view = MetricView(list(report.value) + list(user_report.value))
        taken = time.time()
        boot_id = str(view.basic("BootID", ""))
        boot_timestamps_live = self.sources.boot_timestamps(boot_id=boot_id, force=force)
        analyze_live = self.sources.systemd_analyze(boot_id=boot_id, force=force)
        security_live = self.sources.systemd_security(boot_id=boot_id, force=force)
        cgroups = self.sources.cgroup_resources()
        apps_live = self.sources.flatpak_apps(force=force)
        desktop_live = self.sources.desktop_apps(force=force)
        network_live = self.sources.network(force=force)
        # The journal is the primary log source: it is one time-ordered stream
        # across every unit and session. Plain *.log files are read only when
        # the journal is unreadable, or when JUNO_USE_JOURNAL=0 asks for them.
        journal = None
        if os.environ.get("JUNO_USE_JOURNAL") != "0":
            cursor = previous.cursor if previous else None
            if previous and previous.boot_id and boot_id and previous.boot_id != boot_id:
                cursor = None  # cursors are boot-scoped; a reboot makes it stale
            journal = self.sources.journal(after_cursor=cursor, window=window, matches=matches)
            if not journal.value:
                journal = None
        file_logs = (None if journal is not None else
                     self.sources.log_files(window=window))
        log_results = [r for r in (journal, file_logs) if r is not None]
        log_statuses = [r.status for r in log_results]

        statuses = [r.status for r in (report, user_report, units_live,
                                       units_user, boot_timestamps_live,
                                       analyze_live, security_live,
                                       cgroups, apps_live,
                                       desktop_live, network_live)] + log_statuses
        identity = self._identity(view, boot_id)
        fresh_logs = [entry for result in log_results for entry in result.value]
        health = self._health(view, fresh_logs, taken)

        prior_logs = [entry for entry in (previous.logs if previous else [])
                      if in_window(entry, window)]
        logs = merge_logs(prior_logs, fresh_logs)
        boot_changed = bool(previous and previous.boot_id and boot_id and
                            previous.boot_id != boot_id)
        if force or previous is None or boot_changed:
            self.derived.reset()
        self.derived.update(logs)
        timeline = self.derived.timeline
        patterns = self.derived.patterns
        hardware, hardware_scope = self._hardware(
            window, taken, boot_id, identity.uptime_seconds, logs)

        units = self._units(view, units_live.value, units_user.value, timeline, taken,
                            security=security_live.value, previous=previous)
        resources = self._resources(view, cgroups.value, boot_id, taken, previous)
        apps = self._apps(view, apps_live.value, cgroups.value, logs,
                          desktop_live.value, previous=previous)
        connectivity = self.derived.connectivity
        security = self.derived.security
        boots = self._boots(view, logs, boot_id, taken, identity.uptime_seconds,
                            units,
                            boot_timestamps=boot_timestamps_live.value,
                            analyze=analyze_live.value)

        ok = [s for s in statuses if s.ok]
        mode = ("unavailable" if not ok else
                ("live" if all(s.ok for s in statuses) else "partial"))
        snapshot_cursor = (self.sources.cursor if journal is not None
                           else (cursor or ""))
        return Snapshot(
            taken=taken, mode=mode, boot_id=boot_id, identity=identity,
            health=health, resources=resources, units=units, logs=logs,
            patterns=patterns, timeline=timeline, apps=apps,
            connectivity=connectivity, network=network_live.value,
            security=security, hardware=hardware, hardware_scope=hardware_scope,
            boots=boots, sources=statuses, cursor=snapshot_cursor,
        )

    def _hardware(self, window: ReadWindow, taken: float, boot_id: str,
                  uptime: float, fallback: list[LogEntry]
                  ) -> tuple[list[model.HardwareGroup], model.HardwareScope]:
        """Group devices from one whole boot, not from the glance-sized window.

        Device records cluster at boot; the bounded log read scrolls past them
        within the hour. The boot read is incremental after its first pass, and
        its result is labelled with the boot it covers. When it cannot run, the
        device table falls back to the same window every other place uses and
        says so, instead of looking empty.
        """
        target = window.boot_id or boot_id
        if os.environ.get("JUNO_USE_JOURNAL") == "0":
            return self._window_hardware(fallback, "journal reads are disabled")
        result = self.sources.journal_boot(target or "0")
        if not result.status.ok and not result.value:
            return self._window_hardware(
                fallback, result.status.detail or "boot journal unavailable")
        current = target in ("", "0", boot_id)
        entries, corrected = corrected_boot_times(
            result.value, now=taken if current else 0.0,
            uptime=uptime if current else 0.0)
        stamps = [entry.t for entry in entries if entry.t]
        return build_hardware(entries), model.HardwareScope(
            source="boot", boot_id=target, records=len(entries),
            corrected=corrected,
            first=min(stamps, default=0.0), last=max(stamps, default=0.0),
            complete=bool(result.status.ok and not result.status.sampled),
            detail=result.status.detail)

    @staticmethod
    def _window_hardware(logs: list[LogEntry], detail: str
                         ) -> tuple[list[model.HardwareGroup], model.HardwareScope]:
        stamps = [entry.t for entry in logs if entry.t]
        return build_hardware(logs), model.HardwareScope(
            source="window", records=len(logs),
            first=min(stamps, default=0.0), last=max(stamps, default=0.0),
            complete=False, detail=detail)

    def _identity(self, view: MetricView, boot_id: str) -> Identity:
        os_name = str(view.basic("NAME", "") or view.basic("ID", ""))
        return Identity(
            hostname=str(view.basic("Hostname", "")),
            os_name=os_name,
            os_version=str(view.basic("IMAGE_VERSION", "") or
                           view.basic("VERSION_ID", "")),
            os_variant=str(view.basic("VARIANT_ID", "")),
            kernel=str(view.basic("KernelVersion", "")),
            architecture=str(view.basic("Architecture", "")),
            cpus=MetricView.as_int(view.basic("CPUsOnline", 0)),
            memory_bytes=MetricView.as_int(view.basic("PhysicalMemoryBytes", 0)),
            hardware=" ".join(str(view.basic(leaf, ""))
                              for leaf in ("SystemManufacturer", "SystemProductName")
                              if view.basic(leaf, "")).strip(),
            firmware_date=str(view.basic("FirmwareReleaseDate", "")),
            virtualization=str(view.basic("Virtualization", "")),
            boot_id=boot_id,
            uptime_seconds=int(self.sources.uptime()),
        )

    @staticmethod
    def _health(view: MetricView, logs: list[LogEntry], taken: float) -> Health:
        state = str(view.first("io.systemd.Manager.SystemState", ""))
        counts: dict[str, int] = {}
        for obj, fields, value in view.values("io.systemd.Manager.UnitsByStateTotal"):
            counts[str(fields.get("state", obj))] = MetricView.as_int(value)
        total = MetricView.as_int(view.first("io.systemd.Manager.UnitsTotal", 0))
        restarts = sum(MetricView.as_int(v) for _o, _f, v in
                       view.values("io.systemd.Manager.NRestarts"))
        errno_units = sum(1 for _o, _f, v in
                          view.values("io.systemd.Manager.StatusErrno")
                          if MetricView.as_int(v))
        failed_names = {
            str(obj)
            for obj, _f, value in view.values("io.systemd.Manager.UnitActiveState")
            if not str(obj).startswith("app-") and str(value) == "failed"
        }
        failed_names.update(
            str(obj)
            for obj, _f, value in view.values("io.systemd.Manager.StatusErrno")
            if not str(obj).startswith("app-") and MetricView.as_int(value)
        )
        rate = sum(1 for e in logs if e.error and taken - e.t <= 300) / 5.0
        health = Health.derive(state, counts, restarts, errno_units, rate, total)
        health.failed_unit_names = sorted(failed_names)
        health.jobs_queued = MetricView.as_int(view.first("io.systemd.Manager.JobsQueued", 0))
        health.reloads = MetricView.as_int(view.first("io.systemd.Manager.ReloadCount", 0))
        return health

    @staticmethod
    def _units(view: MetricView, live: dict[str, Any], user_live: dict[str, Any],
               timeline: list[TimelineEvent], taken: float,
               security: dict[str, dict[str, object]] | None = None,
               previous: Snapshot | None = None) -> list[Unit]:
        units: dict[tuple[str, str], Unit] = {}
        prior_units: dict[tuple[str, str], Unit] = {}
        if previous is not None and previous.units:
            boot_same = not previous.boot_id or not (view.basic("BootID", "")) or previous.boot_id == view.basic("BootID", "")
            if boot_same:
                prior_units = {(u.scope, u.name): u for u in previous.units}

        def unit(scope: str, name: str) -> Unit:
            key = (scope, name)
            if key not in units and key in prior_units:
                prev = prior_units[key]
                units[key] = Unit(
                    name=prev.name, scope=prev.scope,
                    active_state=prev.active_state, load_state=prev.load_state,
                    enabled=prev.enabled, description=prev.description,
                    n_restarts=prev.n_restarts, status_errno=prev.status_errno,
                    state_change_ts=prev.state_change_ts,
                    active_ts=prev.active_ts,
                    inactive_exit_ts=prev.inactive_exit_ts,
                    changes_last_hour=prev.changes_last_hour,
                    flapping=prev.flapping,
                    security_score=prev.security_score,
                    security_label=prev.security_label,
                )
            return units.setdefault(key, Unit(name=name, scope=scope))

        for scope, rows in (("system", live), ("user", user_live)):
            for name, info in rows.items():
                item = unit(scope, name)
                item.active_state = str(info.get("active", "") or item.active_state)
                item.load_state = str(info.get("load", "") or item.load_state)
                item.enabled = str(info.get("enabled", "") or item.enabled)
                item.description = str(info.get("description", "") or item.description)
        for obj, _f, value in view.values("io.systemd.Manager.UnitActiveState"):
            unit("system", obj).active_state = str(value)
        for obj, _f, value in view.values("io.systemd.Manager.UnitLoadState"):
            unit("system", obj).load_state = str(value)
        for obj, _f, value in view.values("io.systemd.Manager.NRestarts"):
            unit("system", obj).n_restarts = MetricView.as_int(value)
        for obj, _f, value in view.values("io.systemd.Manager.StatusErrno"):
            unit("system", obj).status_errno = MetricView.as_int(value)
        for obj, _f, value in view.values("io.systemd.Manager.StateChangeTimestamp"):
            unit("system", obj).state_change_ts = timestamp_us(value)
        for obj, _f, value in view.values("io.systemd.Manager.InactiveExitTimestamp"):
            unit("system", obj).inactive_exit_ts = timestamp_us(value)
        for obj, fields, value in view.values("io.systemd.Manager.ActiveTimestamp"):
            if fields.get("event") == "enter":
                unit("system", obj).active_ts = timestamp_us(value)
        for obj, _f, value in view.values("io.systemd.Manager.UnitActiveState"):
            if obj.startswith("app-"):
                unit("user", obj).active_state = str(value)
        for obj, _f, value in view.values("io.systemd.Manager.NRestarts"):
            if obj.startswith("app-"):
                unit("user", obj).n_restarts = MetricView.as_int(value)
        for event in timeline:
            if taken - event.t > 3600 or not event.unit:
                continue
            scope = "user" if event.unit.startswith("app-") else "system"
            unit(scope, event.unit).changes_last_hour += 1
        sec = security or {}
        for (scope, name), item in units.items():
            entry = sec.get(name)
            if entry:
                try:
                    item.security_score = float(entry.get("score", 0))
                except (TypeError, ValueError):
                    item.security_score = None
                item.security_label = str(entry.get("label", "") or "")
            else:
                prev = prior_units.get((scope, name))
                if prev is not None and (prev.security_label or prev.security_score is not None):
                    if item.security_label == "" and item.security_score is None:
                        item.security_score = prev.security_score
                        item.security_label = prev.security_label
        if not live and not user_live and prior_units:
            for key, prev in prior_units.items():
                if key not in units:
                    units[key] = Unit(
                        name=prev.name, scope=prev.scope,
                        active_state=prev.active_state, load_state=prev.load_state,
                        enabled=prev.enabled, description=prev.description,
                        n_restarts=prev.n_restarts, status_errno=prev.status_errno,
                        state_change_ts=prev.state_change_ts,
                        active_ts=prev.active_ts,
                        inactive_exit_ts=prev.inactive_exit_ts,
                        changes_last_hour=prev.changes_last_hour,
                        flapping=prev.flapping,
                        security_score=prev.security_score,
                        security_label=prev.security_label,
                    )
        result = sorted(units.values(), key=lambda u: (u.scope, u.name))
        for item in result:
            item.flapping = item.n_restarts >= 3 or item.changes_last_hour >= 3 or getattr(item, "flapping", False)
        return result

    @staticmethod
    def _resources(view: MetricView, cgroups: list[Resource], boot_id: str,
                   taken: float, previous: Snapshot | None) -> list[Resource]:
        by_name = {r.unit: r for r in cgroups}
        for obj, fields, value in view.values("io.systemd.CGroup.CpuUsage"):
            row = by_name.setdefault(obj, Resource(unit=obj))
            kind = fields.get("type", "total")
            nanos = MetricView.as_int(value)
            if kind == "user":
                row.cpu_user_ns = nanos
            elif kind == "system":
                row.cpu_system_ns = nanos
            else:
                row.cpu_total_ns = nanos
        for obj, fields, value in view.values("io.systemd.CGroup.MemoryUsage"):
            row = by_name.setdefault(obj, Resource(unit=obj))
            if fields.get("type") == "peak":
                row.memory_peak = MetricView.as_int(value)
            else:
                row.memory_current = MetricView.as_int(value)
        for family, attr in (("IOReadBytes", "io_read_bytes"),
                             ("IOReadOperations", "io_read_ops"),
                             ("TasksCurrent", "tasks")):
            for obj, _f, value in view.values("io.systemd.CGroup." + family):
                row = by_name.setdefault(obj, Resource(unit=obj))
                setattr(row, attr, MetricView.as_int(value))
        prior = {r.unit: r for r in (previous.resources if previous else [])}
        boot_changed = bool(previous and previous.boot_id and boot_id and
                            previous.boot_id != boot_id)
        for name, row in by_name.items():
            before = prior.get(name)
            if before and before.cpu_samples and not boot_changed:
                row.cpu_samples = list(before.cpu_samples)
            if before and not boot_changed:
                row.cpu_peak_ns = before.cpu_peak_ns
                row.io_read_peak_bytes = before.io_read_peak_bytes
                row.tasks_peak = before.tasks_peak
            row.cpu_peak_ns = max(row.cpu_peak_ns, row.cpu_total_ns)
            row.io_read_peak_bytes = max(row.io_read_peak_bytes, row.io_read_bytes)
            row.tasks_peak = max(row.tasks_peak, row.tasks)
            row.record_cpu(boot_id, taken, row.cpu_total_ns)
        return sorted(by_name.values(), key=lambda r: r.cpu_total_ns, reverse=True)

    @staticmethod
    def _apps(view: MetricView, installed: list[dict[str, Any]],
              cgroups: list[Resource], logs: list[LogEntry],
              desktop: list[dict[str, Any]] | None = None,
              previous: Snapshot | None = None) -> list[AppFootprint]:
        result: dict[str, AppFootprint] = {}
        prior_apps = {a.app_id: a for a in (previous.apps if previous else [])}
        if not installed and prior_apps:
            for app_id, prior in prior_apps.items():
                if prior.source == "flatpak":
                    result[app_id] = AppFootprint(
                        app_id=prior.app_id, name=prior.name, icon=prior.icon,
                        source=prior.source, exec_cmd=prior.exec_cmd,
                        match_method=prior.match_method)
        for item in installed:
            app_id = item.get("app_id", "")
            if app_id:
                prior = prior_apps.get(app_id)
                result[app_id] = AppFootprint(
                    app_id=app_id,
                    name=item.get("name", "") or (prior.name if prior else ""),
                    icon=app_id,
                    wall_seconds=prior.wall_seconds if prior else 0.0,
                    cpu_peak_ns=prior.cpu_peak_ns if prior else 0,
                    memory_peak=prior.memory_peak if prior and item.get("name", "") == "" else 0,
                )
        for row in cgroups:
            match = re.match(r"app-flatpak-(.+?)-\d+\.scope$", row.unit)
            if not match:
                continue
            app_id = match.group(1)
            existing = result.get(app_id)
            if existing is None and app_id in prior_apps:
                existing = result.setdefault(app_id, AppFootprint(
                    app_id=prior_apps[app_id].app_id,
                    name=prior_apps[app_id].name,
                    icon=prior_apps[app_id].icon,
                    source=prior_apps[app_id].source))
            app = result.setdefault(app_id, AppFootprint(app_id=app_id, name=app_id))
            app.scope, app.running = row.unit, True
            app.cpu_ns = row.cpu_total_ns
            app.memory_current = row.memory_current
            app.memory_peak = max(app.memory_peak, row.memory_peak)
            app.io_read_bytes = row.io_read_bytes
            app.tasks = row.tasks
        for obj, fields, value in view.values("io.systemd.Manager.ActiveTimestamp"):
            match = re.match(r"app-flatpak-(.+?)-\d+\.scope$", obj)
            if match and fields.get("event") == "enter":
                app = result.setdefault(match.group(1),
                                        prior_apps.get(match.group(1)) or
                                        AppFootprint(app_id=match.group(1),
                                                     name=match.group(1)))
                if not app.started:
                    app.started = timestamp_us(value)
                if app.app_id not in result:
                    result[app.app_id] = app
        for entry in logs:
            if "Consumed" not in entry.message or "memory peak" not in entry.message:
                continue
            match = re.match(r"app-flatpak-(.+?)-\d+\.scope", entry.unit or "")
            if not match:
                match = re.match(r"app-flatpak-(.+?)-\d+\.scope", entry.message)
            if not match:
                continue
            app_id = match.group(1)
            if app_id in result:
                app = result[app_id]
            elif app_id in prior_apps:
                app = result.setdefault(app_id, prior_apps[app_id])
            else:
                app = result.setdefault(app_id,
                                        AppFootprint(app_id=app_id, name=app_id))
            try:
                peak = int(entry.fields.get("MEMORY_PEAK", 0) or 0)
                if peak:
                    app.memory_peak = max(app.memory_peak, peak)
                cpu_peak = int(entry.fields.get("CPU_USAGE_NSEC", 0) or 0)
                if cpu_peak:
                    app.cpu_peak_ns = max(app.cpu_peak_ns, cpu_peak)
            except (TypeError, ValueError):
                pass
            seconds = wall_clock_seconds(entry.message)
            if seconds is not None:
                app.wall_seconds = max(app.wall_seconds, seconds)
            if entry.error:
                app.errors += 1
        if not desktop and prior_apps and any(a.source == "desktop" for a in prior_apps.values()):
            for app_id, prior in prior_apps.items():
                if prior.source == "desktop" and app_id not in result:
                    result[app_id] = AppFootprint(
                        app_id=prior.app_id, name=prior.name, source="desktop",
                        exec_cmd=prior.exec_cmd, icon=prior.icon,
                        match_method=prior.match_method, scope=prior.scope,
                        cpu_ns=prior.cpu_ns, memory_current=prior.memory_current,
                        memory_peak=prior.memory_peak, wall_seconds=prior.wall_seconds)
        by_scope = {row.unit: row for row in cgroups}
        for item in desktop or ():
            app_id = item.get("app_id", "")
            if not app_id:
                continue
            base = app_id[:-8] if app_id.endswith(".desktop") else app_id
            if app_id in result or base in result:
                continue  # the flatpak scope mapping stays primary
            app = AppFootprint(app_id=app_id, name=item.get("name", "") or app_id,
                               source="desktop", exec_cmd=item.get("exec_cmd", ""),
                               icon=item.get("icon", "") or app_id,
                               match_method=item.get("match_method", ""),
                               scope=item.get("scope", ""))
            row = by_scope.get(app.scope)
            if row is not None:
                app.running = True
                app.cpu_ns = row.cpu_total_ns
                app.memory_current = row.memory_current
                app.memory_peak = row.memory_peak
                app.io_read_bytes = row.io_read_bytes
                app.tasks = row.tasks
            result[app_id] = app
        return sorted(result.values(), key=lambda a: (not a.running, -a.memory_peak))

    @staticmethod
    def _in_boot_window(stamp: float, boot_realtime: float, taken: float) -> bool:
        return bool(stamp) and (boot_realtime - _BOOT_CLOCK_SLACK <= stamp <=
                                taken + _BOOT_CLOCK_SLACK)

    @staticmethod
    def _boots(view: MetricView, logs: list[LogEntry], boot_id: str,
               taken: float, uptime_seconds: int,
               units: list[Unit],
               boot_timestamps: dict[str, int] | None = None,
               analyze: dict[str, object] | None = None) -> list[BootInfo]:
        boot = BootInfo(boot_id=boot_id)
        boot_timestamps = boot_timestamps or {}
        mono = boot_timestamps.get("FinishTimestampMonotonic", 0)
        if mono == 0:
            mono = MetricView.as_int(view.first("io.systemd.Manager.FinishTimestampMonotonic", 0))
        if mono > 0:
            boot.finish_monotonic = float(mono)
        fw = boot_timestamps.get("FirmwareTimestampMonotonic", 0)
        if fw > 0:
            boot.firmware_monotonic = float(fw)
        ld = boot_timestamps.get("LoaderTimestampMonotonic", 0)
        if ld > 0:
            boot.loader_monotonic = float(ld)
        it = boot_timestamps.get("InitRDTimestampMonotonic", 0)
        if it > 0:
            boot.initrd_monotonic = float(it)
        us = boot_timestamps.get("UserspaceTimestampMonotonic", 0)
        if us > 0:
            boot.userspace_monotonic = float(us)
        if analyze:
            blame = analyze.get("blame")
            if isinstance(blame, list):
                boot.blame = [(str(u), float(s)) for u, s in blame if isinstance(u, str) and isinstance(s, (int, float))][:40]
            chain = analyze.get("chain")
            if isinstance(chain, list):
                boot.critical_chain = [dict(row) for row in chain if isinstance(row, dict)][:40]
            ub = analyze.get("user_blame")
            if isinstance(ub, list):
                boot.user_blame = [(str(u), float(s)) for u, s in ub if isinstance(u, str) and isinstance(s, (int, float))][:40]
            uch = analyze.get("user_chain")
            if isinstance(uch, list):
                boot.user_critical_chain = [dict(row) for row in uch if isinstance(row, dict)][:40]
            alt = analyze.get("user_critical_chain")
            if not boot.user_critical_chain and isinstance(alt, list):
                boot.user_critical_chain = [dict(row) for row in alt if isinstance(row, dict)][:40]
        finish = MetricView.as_int(
            view.first("io.systemd.Manager.FinishTimestamp.Monotonic", 0))
        if finish > 0:
            boot.finish_monotonic = float(finish)
        for obj, fields, value in view.values("io.systemd.Manager.ActiveTimestamp"):
            if obj == "graphical.target" and fields.get("event") == "enter":
                boot.graphical = timestamp_us(value)
        boot.kernel_start = boot_start(logs)
        if uptime_seconds:
            boot_realtime = taken - uptime_seconds
            stamps = [stamp for stamp in (boot.kernel_start, boot.graphical) if stamp]
            boot.clock_stepped = (not stamps or any(
                not Collector._in_boot_window(stamp, boot_realtime, taken)
                for stamp in stamps))
        boot.slowest = slowest_units(units, boot, taken)
        boot.steps = latest_units(units, boot, taken)
        return [boot]


# -- fixture ---------------------------------------------------------------

class FixtureSnapshot:
    """Load the bundled offline snapshot so every panel works without hosts."""

    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        self.path = Path(path) if path else self._default_path()

    @staticmethod
    def _default_path() -> Path:
        override = os.environ.get("JUNO_FIXTURE")
        if override:
            return Path(override)
        here = Path(__file__).resolve().parent.parent
        local = here / "data" / "fixtures" / "snapshot.json"
        if local.is_file():
            return local
        return Path("/app/share/io.github.kikaraage.Juno/fixtures/snapshot.json")

    def load(self) -> Snapshot:
        payload = json.loads(self.path.read_text())
        snapshot = model.snapshot_from_dict(payload)
        if snapshot.taken == 0.0:
            snapshot.taken = time.time()
        return snapshot

    __call__ = load


def load_fixture(path: str | os.PathLike[str] | None = None) -> Snapshot:
    return FixtureSnapshot(path).load()
