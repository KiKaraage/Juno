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
from .derive import DerivedViews
from .model import (DEFAULT_LOG_WINDOW, AppFootprint, BootInfo, Health, Identity,
                    LogEntry, ReadWindow, Resource, SecurityEvent, Snapshot,
                    TimelineEvent, Unit, in_window, merge_logs, timestamp_us)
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
                force: bool = False) -> Snapshot:
        report = self.sources.systemd_report()
        user_report = self.sources.systemd_report(user=True)
        units_live = self.sources.systemctl(force=force)
        units_user = self.sources.systemctl(user=True, force=force)
        cgroups = self.sources.cgroup_resources()
        apps_live = self.sources.flatpak_apps(force=force)
        desktop_live = self.sources.desktop_apps(force=force)
        network_live = self.sources.network(force=force)
        # *.log files are the primary log source. Only fall back to a manual
        # journalctl read when no files are readable, or on explicit request.
        file_logs = self.sources.log_files(window=window)
        want_journal = (not file_logs.value or
                        os.environ.get("JUNO_USE_JOURNAL") == "1")
        view = MetricView(list(report.value) + list(user_report.value))
        taken = time.time()
        boot_id = str(view.basic("BootID", ""))
        cursor = previous.cursor if previous else None
        if previous and previous.boot_id and boot_id and previous.boot_id != boot_id:
            cursor = None  # cursors are boot-scoped; a reboot makes the old one stale
        journal = (self.sources.journal(after_cursor=cursor, window=window)
                   if want_journal else None)
        log_results = [file_logs] + ([journal] if journal is not None else [])
        log_statuses = ([r.status for r in log_results if self.sources.log_roots] or
                        [r.status for r in log_results if r is journal])

        statuses = [r.status for r in (report, user_report, units_live,
                                       units_user, cgroups, apps_live,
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

        units = self._units(view, units_live.value, units_user.value, timeline, taken)
        resources = self._resources(view, cgroups.value, boot_id, taken, previous)
        apps = self._apps(view, apps_live.value, cgroups.value, logs,
                          desktop_live.value)
        connectivity = self.derived.connectivity
        security = self.derived.security
        boots = self._boots(view, logs, boot_id, taken, identity.uptime_seconds)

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
            security=security, boots=boots,
            sources=statuses, cursor=snapshot_cursor,
        )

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
               timeline: list[TimelineEvent], taken: float) -> list[Unit]:
        units: dict[tuple[str, str], Unit] = {}

        def unit(scope: str, name: str) -> Unit:
            return units.setdefault((scope, name), Unit(name=name, scope=scope))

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
        result = sorted(units.values(), key=lambda u: (u.scope, u.name))
        for item in result:
            item.flapping = item.n_restarts >= 3 or item.changes_last_hour >= 3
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
              desktop: list[dict[str, Any]] | None = None) -> list[AppFootprint]:
        result: dict[str, AppFootprint] = {}
        for item in installed:
            app_id = item.get("app_id", "")
            if app_id:
                result[app_id] = AppFootprint(app_id=app_id, name=item.get("name", ""))
        for row in cgroups:
            match = re.match(r"app-flatpak-(.+?)-\d+\.scope$", row.unit)
            if not match:
                continue
            app_id = match.group(1)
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
                                        AppFootprint(app_id=match.group(1),
                                                     name=match.group(1)))
                app.started = timestamp_us(value)
        for entry in logs:
            if "Consumed" not in entry.message or "memory peak" not in entry.message:
                continue
            match = re.match(r"app-flatpak-(.+?)-\d+\.scope", entry.unit or "")
            if not match:
                match = re.match(r"app-flatpak-(.+?)-\d+\.scope", entry.message)
            if not match:
                continue
            app = result.setdefault(match.group(1),
                                    AppFootprint(app_id=match.group(1), name=match.group(1)))
            try:
                app.cpu_peak_ns = int(entry.fields.get("CPU_USAGE_NSEC", 0) or 0)
                app.memory_peak = max(app.memory_peak,
                                      int(entry.fields.get("MEMORY_PEAK", 0) or 0))
            except (TypeError, ValueError):
                pass
            seconds = wall_clock_seconds(entry.message)
            if seconds is not None:
                app.wall_seconds = max(app.wall_seconds, seconds)
            if entry.error:
                app.errors += 1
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
               taken: float, uptime_seconds: int) -> list[BootInfo]:
        boot = BootInfo(boot_id=boot_id)
        finish = MetricView.as_int(
            view.first("io.systemd.Manager.FinishTimestamp.Monotonic", 0))
        if finish > 0:
            boot.finish_monotonic = float(finish)
        for obj, fields, value in view.values("io.systemd.Manager.ActiveTimestamp"):
            if obj == "graphical.target" and fields.get("event") == "enter":
                boot.graphical = timestamp_us(value)
        if logs:
            boot.kernel_start = min(e.t for e in logs if e.t)
            boot.slowest = [(obj, timestamp_us(value))
                            for obj, fields, value in
                            view.values("io.systemd.Manager.ActiveTimestamp")
                            if fields.get("event") == "enter" and timestamp_us(value)]
            boot.slowest.sort(key=lambda pair: pair[1])
            boot.slowest = boot.slowest[-5:]
        if uptime_seconds:
            boot_realtime = taken - uptime_seconds
            stamps = [boot.kernel_start, boot.graphical] + [t for _n, t in boot.slowest]
            boot.clock_stepped = any(
                stamp and not Collector._in_boot_window(stamp, boot_realtime, taken)
                for stamp in stamps)
            if boot.clock_stepped:
                boot.slowest = [(name, stamp) for name, stamp in boot.slowest
                                if Collector._in_boot_window(stamp, boot_realtime, taken)]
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
