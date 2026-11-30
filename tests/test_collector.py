"""Collector merge, incremental reads and honest source modes."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.collector import (Collector, FixtureSnapshot, MetricView,  # noqa: E402
                            load_fixture, wall_clock_seconds)
from juno.derive import build_patterns, template_of  # noqa: E402
from juno.model import LogEntry, ReadWindow, Snapshot, Unit  # noqa: E402
from juno.sources import Sources  # noqa: E402

DIRS: list[str] = []


def metric(name, value, obj="", fields=None):
    item = {"name": name, "value": value}
    if obj:
        item["object"] = obj
    if fields:
        item["fields"] = fields
    return item


METRICS = [
    metric("io.systemd.Basic.Hostname", "fake-host"),
    metric("io.systemd.Basic.BootID", "boot-a"),
    metric("io.systemd.Basic.KernelVersion", "6.9.0-test"),
    metric("io.systemd.Basic.Architecture", "x86-64"),
    metric("io.systemd.Basic.CPUsOnline", 8),
    metric("io.systemd.Basic.PhysicalMemoryBytes", 16_000_000_000),
    metric("io.systemd.Basic.OSRelease.NAME", "Test Linux"),
    metric("io.systemd.Basic.OSRelease.IMAGE_VERSION", "1.0"),
    metric("io.systemd.Manager.SystemState", "running"),
    metric("io.systemd.Manager.UnitsTotal", 2),
    metric("io.systemd.Manager.UnitsByStateTotal", 1, fields={"state": "active"}),
    metric("io.systemd.Manager.JobsQueued", 0),
    metric("io.systemd.Manager.ReloadCount", 1),
    metric("io.systemd.Manager.UnitActiveState", "active", obj="sshd.service"),
    metric("io.systemd.Manager.UnitActiveState", "active", obj="app-flatpak-org.test.App-1.scope"),
    metric("io.systemd.Manager.NRestarts", 4, obj="sshd.service"),
    metric("io.systemd.Manager.StatusErrno", 0, obj="sshd.service"),
    metric("io.systemd.Manager.StateChangeTimestamp", 1_795_149_000_000_000,
           obj="sshd.service"),
    metric("io.systemd.Manager.ActiveTimestamp", 1_795_140_000_000_000,
           obj="sshd.service", fields={"event": "enter"}),
    metric("io.systemd.Manager.ActiveTimestamp", 1_795_142_000_000_000,
           obj="graphical.target", fields={"event": "enter"}),
    metric("io.systemd.CGroup.CpuUsage", 5_000_000_000, obj="sshd.service",
           fields={"type": "total"}),
    metric("io.systemd.CGroup.CpuUsage", 3_000_000_000, obj="sshd.service",
           fields={"type": "user"}),
    metric("io.systemd.CGroup.MemoryUsage", 20_000_000, obj="sshd.service",
           fields={"type": "current"}),
    metric("io.systemd.CGroup.MemoryUsage", 40_000_000, obj="sshd.service",
           fields={"type": "peak"}),
    metric("io.systemd.CGroup.IOReadBytes", 1_000_000, obj="sshd.service"),
    metric("io.systemd.CGroup.TasksCurrent", 3, obj="sshd.service"),
]


class CollectFake:
    """Canned command output; counts journal calls and records cursors."""

    def __init__(self, *, fail: str | None = None,
                 metrics: list[dict] | None = None) -> None:
        self.fail = fail
        self.metrics = METRICS if metrics is None else metrics
        self.journal_ids = 0
        self.cursor_used: str | None = None
        self.boot_cursor_used: str | None = None
        self.calls: list[list[str]] = []

    def __call__(self, argv, timeout):
        cmd = argv[0].rsplit("/", 1)[-1]
        if cmd == self.fail:
            return 1, "", "permission denied"
        if cmd == "systemd-report":
            # The user manager reports its own units, not a copy of the system's.
            metrics = (self.metrics if "--user" not in argv else
                       [m for m in self.metrics if (m.get("object") or "").startswith("app-")])
            return 0, json.dumps({"metrics": metrics}), ""
        if cmd == "systemctl":
            if "list-unit-files" in argv:
                return 0, json.dumps([{"unit_file": "sshd.service", "state": "enabled"}]), ""
            return 0, json.dumps([{"unit": "sshd.service", "active": "active",
                                    "load": "loaded", "description": "SSH daemon"}]), ""
        if cmd == "journalctl":
            self.calls.append(list(argv))
            cursor = next(
                (a.split("=", 1)[1] for a in argv if a.startswith("--after-cursor=")), None)
            if any(a.startswith("--boot=") for a in argv):
                self.boot_cursor_used = cursor
            else:
                self.cursor_used = cursor
            self.journal_ids += 1
            row = {"MESSAGE": "Started SSH daemon.", "PRIORITY": "6",
                   "_SYSTEMD_UNIT": "sshd.service", "SYSLOG_IDENTIFIER": "sshd",
                   "_BOOT_ID": "boot-a", "__CURSOR": "cursor-%d" % self.journal_ids,
                   "__REALTIME_TIMESTAMP": "1795149000000000", "JOB_TYPE": "start"}
            return 0, json.dumps(row) + "\n", ""
        if cmd == "flatpak":
            return 0, "org.test.App\tTest App\t1.0\tstable\truntime\n", ""
        if cmd == "nmcli":
            if "device" in argv and "status" in argv:
                return 0, ("enp0s20u2:ethernet:connected:Wired connection 2\n"
                           "wlp3s0:wifi:disconnected:\n"), ""
            return 0, "", ""
        if cmd == "resolvectl":
            return 0, "Link 2 (enp0s20u2): 192.168.40.1\n", ""
        if cmd == "timedatectl":
            return 0, "NTP=yes\nNTPSynchronized=yes\n", ""
        if cmd == "tailscale":
            return 0, json.dumps({"BackendState": "Stopped",
                                  "Health": ["Tailscale is stopped."]}), ""
        if cmd == "sh":
            blame = "10.000s some.service\n5.000s other.service\n"
            chain = "graphical.target @10.000s\n  \u2514\u2500multi-user.target @5.000s +5.000s\n"
            user_blame = "2.000s user-some.service\n"
            user_chain = "default.target @2.000s\n  \u2514\u2500user.target @1.000s +1.000s\n"
            combined = blame + "\n---JUNO_SPLIT---\n" + chain + "\n---JUNO_SPLIT_USER---\n" + user_blame + "\n---JUNO_SPLIT_USER_CHAIN---\n" + user_chain
            return 0, combined, ""
        if "systemd-analyze" in argv[0] or (len(argv) > 1 and "systemd-analyze" in argv[1]):
            if "blame" in argv and "--user" in argv:
                return 0, "2.000s user-some.service\n", ""
            if "blame" in argv:
                return 0, "10.000s some.service\n5.000s other.service\n", ""
            if "critical-chain" in argv and "--user" in argv:
                return 0, "default.target @2.000s\n  \u2514\u2500user.target @1.000s +1.000s\n", ""
            if "critical-chain" in argv:
                return 0, "graphical.target @10.000s\n  \u2514\u2500multi-user.target @5.000s +5.000s\n", ""
            if "security" in argv:
                return 0, "UNIT                 EXPOSURE  LABEL\nsome.service       0.5       SAFE\n", ""
        if cmd == "systemctl" and "--property=" in " ".join(argv):
            return 0, "FirmwareTimestampMonotonic=0\nLoaderTimestampMonotonic=0\nInitRDTimestampMonotonic=1000000\nUserspaceTimestampMonotonic=5000000\nFinishTimestampMonotonic=30000000\n", ""
        raise AssertionError("unexpected command %r" % argv)


def make_sources(fake: CollectFake) -> Sources:
    tmp = tempfile.mkdtemp(prefix="juno-test-")
    DIRS.append(tmp)
    root = Path(tmp)
    Path(root, "uptime").write_text("900.0 1000.0\n")
    scope = root / "app.slice" / "app-flatpak-org.test.App-1.scope"
    scope.mkdir(parents=True)
    (scope / "cpu.stat").write_text(
        "usage_usec 1000000\nuser_usec 700000\nsystem_usec 300000\n")
    (scope / "memory.current").write_text("10000000\n")
    (scope / "memory.peak").write_text("20000000\n")
    (scope / "io.stat").write_text("8:0 rbytes=5000000 wbytes=0 rios=100 wios=0\n")
    (scope / "cgroup.procs").write_text("1\n2\n")
    (root / "applications").mkdir()
    # No *.log roots here: keep the journal path under test. The file provider
    # is covered separately in test_sources.py. The empty applications root keeps
    # the desktop provider available without pulling in real desktop files.
    return Sources(fake, proc_root=tmp, cgroup_root=tmp, log_roots=[],
                   desktop_roots=[str(root / "applications")],
                   disk_cache=False)


class CountingFake(CollectFake):
    """Canned replies plus a per-command call counter."""

    def __init__(self) -> None:
        super().__init__()
        self.counts: dict[str, int] = {}

    def __call__(self, argv, timeout):
        cmd = argv[0].rsplit("/", 1)[-1]
        self.counts[cmd] = self.counts.get(cmd, 0) + 1
        return super().__call__(argv, timeout)


class RepeatingJournal(CollectFake):
    """Journal that returns the same rows for every cursor, to test overlap."""

    def __call__(self, argv, timeout):
        if argv[0].rsplit("/", 1)[-1] == "journalctl":
            cursor = next(
                (a.split("=", 1)[1] for a in argv if a.startswith("--after-cursor=")), None)
            if any(a.startswith("--boot=") for a in argv):
                self.boot_cursor_used = cursor
            else:
                self.cursor_used = cursor
            rows = [
                {"MESSAGE": "Repeated %d" % index, "PRIORITY": "6",
                 "_SYSTEMD_UNIT": "unit-%d.service" % index,
                 "SYSLOG_IDENTIFIER": "repeat", "_BOOT_ID": "boot-a",
                 "__CURSOR": "repeat-%d" % index,
                 "__REALTIME_TIMESTAMP": str(1_795_149_000_000_000 + index)}
                for index in range(4)
            ]
            return 0, "".join(json.dumps(row) + "\n" for row in rows), ""
        return super().__call__(argv, timeout)


class BurstFake(CollectFake):
    """Journal with a fixed, large population that honours the -n limit."""

    def __init__(self, total: int = 3000) -> None:
        super().__init__()
        self.total = total

    def __call__(self, argv, timeout):
        if argv[0].rsplit("/", 1)[-1] == "journalctl":
            count = min(int(argv[argv.index("-n") + 1]), self.total)
            rows = [
                {"MESSAGE": "Burst %d" % index, "PRIORITY": "6",
                 "_SYSTEMD_UNIT": "burst.service", "SYSLOG_IDENTIFIER": "burst",
                 "_BOOT_ID": "boot-a", "__CURSOR": "burst-%d" % index,
                 "__REALTIME_TIMESTAMP": str(1_795_149_000_000_000 + index * 1000)}
                for index in range(count)
            ]
            return 0, "".join(json.dumps(row) + "\n" for row in rows), ""
        return super().__call__(argv, timeout)


class SessionLogFake(CollectFake):
    """Journal with a Flatpak session end line carrying a wall-clock duration."""

    def __call__(self, argv, timeout):
        if argv[0].rsplit("/", 1)[-1] == "journalctl":
            row = {
                "MESSAGE": "app-flatpak-org.test.App-1.scope: Consumed 469ms CPU time "
                           "over 19.459s wall clock time, 95.2M memory peak.",
                "PRIORITY": "6", "_SYSTEMD_UNIT": "app-flatpak-org.test.App-1.scope",
                "SYSLOG_IDENTIFIER": "systemd", "_BOOT_ID": "boot-a",
                "__CURSOR": "session-1", "__REALTIME_TIMESTAMP": "1795149000000000",
            }
            return 0, json.dumps(row) + "\n", ""
        return super().__call__(argv, timeout)


class CollectorTests(unittest.TestCase):
    def tearDown(self):
        import shutil
        while DIRS:
            shutil.rmtree(DIRS.pop(), ignore_errors=True)

    def test_merge_into_snapshot(self):
        fake = CollectFake()
        snap = Collector(make_sources(fake)).collect()
        self.assertIsInstance(snap, Snapshot)
        self.assertEqual(snap.mode, "live")
        self.assertEqual(snap.identity.hostname, "fake-host")
        self.assertEqual(snap.identity.cpus, 8)
        self.assertEqual(snap.identity.uptime_seconds, 900)
        self.assertEqual(snap.health.system_state, "running")
        self.assertEqual(snap.health.restarts, 4)
        self.assertEqual(snap.health.level, "warn")
        sshd = next(u for u in snap.units if u.name == "sshd.service")
        self.assertEqual(sshd.enabled, "enabled")
        self.assertEqual(sshd.n_restarts, 4)
        self.assertTrue(sshd.flapping)
        app = next(a for a in snap.apps if a.app_id == "org.test.App")
        self.assertTrue(app.running)
        self.assertEqual(app.memory_peak, 20_000_000)
        self.assertTrue(any(s.name == "journalctl" and s.ok for s in snap.sources))
        self.assertEqual(snap.network.ssid, "disconnected")
        self.assertEqual(snap.network.ethernet, "Connected · enp0s20u2")
        self.assertEqual(snap.network.dns, ["192.168.40.1"])
        self.assertEqual(snap.network.tailscale, "stopped")
        self.assertTrue(any(s.name == "network" and s.ok for s in snap.sources))

    def test_health_names_failing_units(self):
        metrics = [
            metric("io.systemd.Manager.SystemState", "degraded"),
            metric("io.systemd.Manager.UnitActiveState", "failed", obj="backup.service"),
            metric("io.systemd.Manager.StatusErrno", 5, obj="mount-data.service"),
            metric("io.systemd.Manager.UnitActiveState", "active", obj="sshd.service"),
            metric("io.systemd.Manager.UnitActiveState", "active",
                   obj="app-demo.service"),
            metric("io.systemd.Manager.StatusErrno", 9, obj="app-demo.service"),
        ]
        health = Collector._health(MetricView(metrics), [], 0.0)
        self.assertEqual(health.failed_unit_names,
                         ["backup.service", "mount-data.service"])
        self.assertIn("system state degraded by backup.service, mount-data.service",
                      health.reasons)

    def test_wall_clock_boot_time_when_clock_is_stable(self):
        taken = 1_795_150_000.0
        metrics = [
            metric("io.systemd.Manager.ActiveTimestamp",
                   int((taken - 10) * 1_000_000),
                   obj="graphical.target", fields={"event": "enter"}),
            metric("io.systemd.Manager.ActiveTimestamp",
                   int((taken - 4) * 1_000_000),
                   obj="sshd.service", fields={"event": "enter"}),
        ]
        logs = [LogEntry(t=taken - 12, unit="kernel", priority=6, message="boot")]
        boot = Collector._boots(MetricView(metrics), logs, "boot-a", taken, 12, [])[0]
        self.assertFalse(boot.clock_stepped)
        self.assertAlmostEqual(boot.time_to_graphical, 2.0)

    def test_clock_step_hides_wall_clock_boot_time(self):
        taken = 1_795_150_000.0
        metrics = [
            metric("io.systemd.Manager.ActiveTimestamp", 1_795_600_000_000_000,
                   obj="graphical.target", fields={"event": "enter"}),
        ]
        logs = [LogEntry(t=taken - 10, unit="kernel", priority=6, message="boot")]
        boot = Collector._boots(MetricView(metrics), logs, "boot-a", taken, 10, [])[0]
        self.assertTrue(boot.clock_stepped)
        self.assertIsNone(boot.time_to_graphical)

    def test_monotonic_boot_time_survives_clock_step(self):
        taken = 1_795_150_000.0
        metrics = [
            metric("io.systemd.Manager.FinishTimestamp.Monotonic", 23_500_000),
            metric("io.systemd.Manager.ActiveTimestamp", 1_795_600_000_000_000,
                   obj="graphical.target", fields={"event": "enter"}),
        ]
        logs = [LogEntry(t=taken - 10, unit="kernel", priority=6, message="boot")]
        boot = Collector._boots(MetricView(metrics), logs, "boot-a", taken, 10, [])[0]
        self.assertTrue(boot.clock_stepped)
        self.assertAlmostEqual(boot.time_to_graphical, 23.5)

    def test_an_unset_clock_does_not_leave_boot_start_unknown(self):
        taken = 1_795_150_000.0
        metrics = [
            metric("io.systemd.Manager.ActiveTimestamp",
                   int((taken - 10) * 1_000_000),
                   obj="graphical.target", fields={"event": "enter"}),
        ]
        logs = [
            LogEntry(t=22.0, unit="kernel", priority=6, message="unset clock"),
            LogEntry(t=taken - 20, unit="kernel", priority=6, message="boot"),
        ]
        boot = Collector._boots(MetricView(metrics), logs, "boot-a", taken, 20, [])[0]
        self.assertEqual(boot.kernel_start, taken - 20)
        self.assertFalse(boot.clock_stepped)

    def test_boot_step_excludes_units_started_after_graphical_finish(self):
        taken = 1_795_150_000.0
        metrics = [
            metric("io.systemd.Manager.ActiveTimestamp",
                   int((taken - 10) * 1_000_000),
                   obj="graphical.target", fields={"event": "enter"}),
        ]
        units = [Unit(name="flatpak-portal.socket", inactive_exit_ts=taken - 3,
                      active_ts=taken - 3, active_state="active")]
        logs = [LogEntry(t=taken - 12, unit="kernel", priority=6, message="boot")]
        boot = Collector._boots(MetricView(metrics), logs, "boot-a", taken, 12,
                                units)[0]
        self.assertEqual(boot.slowest, [])
        self.assertEqual([name for name, _s, _f in boot.steps],
                         ["flatpak-portal.socket"])

    def test_health_without_restarts_is_good(self):
        metrics = [m for m in METRICS if m["name"] != "io.systemd.Manager.NRestarts"]
        snap = Collector(make_sources(CollectFake(metrics=metrics))).collect()
        self.assertEqual(snap.health.level, "good")

    def test_incremental_read_and_cpu_delta(self):
        fake = CollectFake()
        collector = Collector(make_sources(fake))
        first = collector.collect()
        second = collector.collect(previous=first)
        self.assertEqual(fake.cursor_used, first.cursor)
        self.assertEqual(len(second.logs), 2)
        row = next(r for r in second.resources if r.unit == "sshd.service")
        self.assertIsNotNone(row.cpu_samples[-1].delta_since(row.cpu_samples[-2]))

    def test_resource_peaks_are_per_row_and_reset_on_boot_change(self):
        higher = [dict(m) for m in METRICS]
        for metric_row in higher:
            name = metric_row["name"]
            fields = metric_row.get("fields", {})
            if name == "io.systemd.CGroup.CpuUsage" and fields.get("type") == "total":
                metric_row["value"] = 9_000_000_000
            elif name == "io.systemd.CGroup.IOReadBytes":
                metric_row["value"] = 3_000_000
            elif name == "io.systemd.CGroup.TasksCurrent":
                metric_row["value"] = 7
        first = Collector(make_sources(CollectFake())).collect()
        second = Collector(make_sources(CollectFake(metrics=higher))).collect(
            previous=first)
        row = next(r for r in second.resources if r.unit == "sshd.service")
        self.assertEqual(row.cpu_peak_ns, 9_000_000_000)
        self.assertEqual(row.io_read_peak_bytes, 3_000_000)
        self.assertEqual(row.tasks_peak, 7)
        other_boot = [dict(m) for m in METRICS]
        for metric_row in other_boot:
            if metric_row["name"] == "io.systemd.Basic.BootID":
                metric_row["value"] = "boot-b"
        third = Collector(make_sources(CollectFake(metrics=other_boot))).collect(
            previous=second)
        row = next(r for r in third.resources if r.unit == "sshd.service")
        self.assertEqual(row.cpu_peak_ns, 5_000_000_000)
        self.assertEqual(row.io_read_peak_bytes, 1_000_000)
        self.assertEqual(row.tasks_peak, 3)

    def test_overlapping_reads_add_no_rows(self):
        collector = Collector(make_sources(RepeatingJournal()))
        first = collector.collect()
        second = collector.collect(previous=first)
        third = collector.collect(previous=second)
        self.assertEqual(len(first.logs), 4)
        self.assertEqual(len(second.logs), 4)
        self.assertEqual(len(third.logs), 4)
        self.assertEqual(len(third.patterns), 4)

    def test_wider_window_shows_more_and_costs_more(self):
        collector = Collector(make_sources(BurstFake()))
        narrow = collector.collect(window=ReadWindow(limit=600, max_bytes=2_000_000))
        self.assertLess(len(narrow.logs), 3000)
        self.assertTrue(any(s.sampled for s in narrow.sources if s.name == "journalctl"))
        narrow_bytes = next(s.bytes_read for s in narrow.sources if s.name == "journalctl")

        wide = collector.collect(previous=narrow,
                                 window=ReadWindow(limit=3000, max_bytes=2_000_000))
        self.assertEqual(len(wide.logs), 3000)
        wide_bytes = next(s.bytes_read for s in wide.sources if s.name == "journalctl")
        self.assertGreater(wide_bytes, narrow_bytes)

    def test_journal_is_the_primary_log_source(self):
        """An old *.log tail must not outrank the live journal.

        This host keeps a dnf5.log from days ago. Reading files first made the
        newest rows of Logs Timeline older than the journal's newest records.
        """
        fake = CollectFake()
        tmp = tempfile.mkdtemp(prefix="juno-log-")
        DIRS.append(tmp)
        Path(tmp, "dnf5.log").write_text(
            "2026-11-25T10:47:49+0700 [1] INFO DNF5 finished\n")
        sources = Sources(fake, proc_root=tmp, cgroup_root=tmp, log_roots=[tmp],
                          desktop_roots=[str(Path(tmp, "applications"))])
        snap = Collector(sources).collect()
        self.assertEqual([entry.message for entry in snap.logs],
                         ["Started SSH daemon."])
        names = [status.name for status in snap.sources]
        self.assertIn("journalctl", names)
        self.assertNotIn("*.log files", names)

    def test_log_files_fill_in_when_the_journal_is_empty(self):
        class EmptyJournal(CollectFake):
            def __call__(self, argv, timeout):
                if argv[0].rsplit("/", 1)[-1] == "journalctl":
                    return 0, "", ""
                return super().__call__(argv, timeout)

        tmp = tempfile.mkdtemp(prefix="juno-log-")
        DIRS.append(tmp)
        Path(tmp, "boot.log").write_text(
            "2026-11-28T21:39:24+0700 [9] INFO Started file only service.\n")
        sources = Sources(EmptyJournal(), proc_root=tmp, cgroup_root=tmp,
                          log_roots=[tmp],
                          desktop_roots=[str(Path(tmp, "applications"))])
        snap = Collector(sources).collect()
        self.assertEqual([entry.message for entry in snap.logs],
                         ["Started file only service."])
        names = [status.name for status in snap.sources]
        self.assertIn("*.log files", names)
        self.assertNotIn("journalctl", names)

    def test_window_change_drops_out_of_range_history(self):
        collector = Collector(make_sources(CollectFake()))
        first = collector.collect()
        self.assertEqual(len(first.logs), 1)
        narrowed = collector.collect(previous=first,
                                     window=ReadWindow(since=first.logs[0].t + 10))
        self.assertEqual(narrowed.logs, [])

    def test_invalid_cursor_does_not_clear_history(self):
        fake = RepeatingJournal()
        collector = Collector(make_sources(fake))
        first = collector.collect()
        second = collector.collect(previous=first)
        self.assertEqual(fake.cursor_used, "repeat-3")
        second.cursor = "cursor with spaces\nand a newline"
        third = collector.collect(previous=second)
        self.assertIsNone(fake.cursor_used)
        self.assertEqual(len(third.logs), 4)

    def test_boot_change_drops_stale_cursor(self):
        fake = RepeatingJournal()
        collector = Collector(make_sources(fake))
        first = collector.collect()
        first.cursor = "repeat-3"
        first.boot_id = "an-old-boot"
        second = collector.collect(previous=first)
        self.assertIsNone(fake.cursor_used)
        self.assertEqual(len(second.logs), 4)

    def test_slow_providers_are_cached_between_polls(self):
        fake = CountingFake()
        collector = Collector(make_sources(fake))
        first = collector.collect()
        before = dict(fake.counts)
        second = collector.collect(previous=first)
        self.assertTrue(any(s.cached for s in second.sources))
        self.assertEqual(fake.counts["systemctl"], before["systemctl"] + 2)
        self.assertEqual(fake.counts["flatpak"], before["flatpak"])

    def test_force_reaches_slow_providers(self):
        fake = CountingFake()
        collector = Collector(make_sources(fake))
        collector.collect()
        before = dict(fake.counts)
        forced = collector.collect(force=True)
        self.assertEqual(fake.counts["flatpak"], before["flatpak"] + 1)
        self.assertEqual(fake.counts["systemctl"], before["systemctl"] + 5)
        self.assertFalse(any(s.cached for s in forced.sources))

    def test_partial_mode_when_one_source_denied(self):
        fake = CollectFake(fail="flatpak")
        snap = Collector(make_sources(fake)).collect()
        self.assertEqual(snap.mode, "partial")
        status = snap.status_for("flatpak list")
        self.assertFalse(status.ok)
        self.assertEqual(status.detail, "permission denied")
        self.assertEqual(snap.units[0].name, "app-flatpak-org.test.App-1.scope")

    def test_wall_clock_seconds_parses_units(self):
        self.assertEqual(wall_clock_seconds("over 19.459s wall clock time"), 19.459)
        self.assertEqual(wall_clock_seconds("over 500ms wall clock time"), 0.5)
        self.assertEqual(wall_clock_seconds("over 2 min wall clock time"), 120.0)
        self.assertIsNone(wall_clock_seconds("Started a service."))

    def test_session_wall_time_is_a_duration_not_a_timestamp(self):
        snap = Collector(make_sources(SessionLogFake())).collect()
        app = next(a for a in snap.apps if a.app_id == "org.test.App")
        self.assertEqual(app.wall_seconds, 19.459)
        self.assertLess(app.wall_seconds, 3600)

    def test_template_and_patterns(self):
        self.assertEqual(template_of("Failed at 12:34 with id 42 on /tmp/x"),
                         "Failed at <n> with id <n> on <path>")
        entries = [LogEntry(t=1, unit="u", priority=3, message="Error 1"),
                   LogEntry(t=2, unit="u", priority=3, message="Error 2")]
        patterns = build_patterns(entries)
        self.assertEqual(len(patterns), 1)
        self.assertEqual(patterns[0].count, 2)
        self.assertEqual(patterns[0].errors, 2)

    def test_desktop_apps_are_matched_without_overwriting_flatpak(self):
        sources = make_sources(CollectFake())
        root = Path(sources.proc_root)
        apps = root / "applications"
        (apps / "org.test.App.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Flatpak copy\n"
            "Exec=org.test.App\n")
        (apps / "org.gnome.goa.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Online Accounts\n"
            "Exec=/usr/libexec/goa-daemon\n")
        pid = root / "3229"
        pid.mkdir()
        (pid / "cmdline").write_bytes(b"/usr/libexec/goa-daemon\0")
        (pid / "cgroup").write_text(
            "0::/user.slice/app.slice/dbus-:1.1-goa@0.service\n")
        scope = root / "dbus-:1.1-goa@0.service"
        scope.mkdir()
        (scope / "memory.current").write_text("12000000\n")
        (scope / "memory.peak").write_text("15000000\n")
        (scope / "cpu.stat").write_text("usage_usec 500000\n")
        snap = Collector(sources).collect()
        flatpak = next(a for a in snap.apps if a.app_id == "org.test.App")
        self.assertEqual(flatpak.source, "flatpak")
        self.assertEqual(flatpak.memory_peak, 20_000_000)
        goa = next(a for a in snap.apps if a.app_id == "org.gnome.goa.desktop")
        self.assertEqual(goa.source, "desktop")
        self.assertEqual(goa.match_method, "cmdline")
        self.assertEqual(goa.exec_cmd, "/usr/libexec/goa-daemon")
        self.assertTrue(goa.running)
        self.assertEqual(goa.memory_current, 12_000_000)
        self.assertEqual(goa.cpu_ns, 500_000_000)
        status = snap.status_for("desktop files")
        self.assertIsNotNone(status)
        self.assertTrue(status.ok)
        self.assertEqual(status.noun, "apps")

    def test_fixture_offline(self):
        snap = load_fixture(str(ROOT / "data/fixtures/snapshot.json"))
        self.assertEqual(snap.mode, "demo")
        self.assertTrue(snap.units and snap.resources and snap.patterns and snap.apps)
        self.assertGreater(max(p.count for p in snap.patterns), 500)
        self.assertEqual(snap.status_for("flatpak list").noun, "apps")
        exported = snap.to_dict()
        self.assertEqual(exported["boot_id"], snap.boot_id)
        self.assertEqual(
            FixtureSnapshot(str(ROOT / "data/fixtures/snapshot.json")).load().mode, "demo")


class HardwareBootTests(unittest.TestCase):
    def tearDown(self):
        import shutil
        while DIRS:
            shutil.rmtree(DIRS.pop(), ignore_errors=True)

    class BootJournal(CollectFake):
        """The boot read carries a kernel line the bounded window never sees."""

        def __call__(self, argv, timeout):
            if (argv[0].rsplit("/", 1)[-1] == "journalctl" and
                    any(a.startswith("--boot=") for a in argv)):
                self.calls.append(list(argv))
                row = {"MESSAGE": "iwlwifi 0000:03:00.0: Radio type=0x1-0x2",
                       "PRIORITY": "6", "_SYSTEMD_UNIT": "kernel",
                       "SYSLOG_IDENTIFIER": "kernel", "_BOOT_ID": "boot-a",
                       "__CURSOR": "boot-1",
                       "__REALTIME_TIMESTAMP": "1795149000000000",
                       "__MONOTONIC_TIMESTAMP": "12000000"}
                return 0, json.dumps(row) + "\n", ""
            return super().__call__(argv, timeout)

    class DeniedBoot(CollectFake):
        def __call__(self, argv, timeout):
            if (argv[0].rsplit("/", 1)[-1] == "journalctl" and
                    any(a.startswith("--boot=") for a in argv)):
                return 1, "", "permission denied"
            return super().__call__(argv, timeout)

    def test_the_device_table_reads_the_boot_not_the_window(self):
        snap = Collector(make_sources(self.BootJournal())).collect()
        self.assertEqual([group.device for group in snap.hardware], ["iwlwifi"])
        self.assertEqual(snap.hardware_scope.source, "boot")
        self.assertEqual(snap.hardware_scope.boot_id, "boot-a")
        self.assertEqual(snap.hardware_scope.records, 1)
        self.assertTrue(snap.hardware_scope.complete)

    def test_a_failed_boot_read_falls_back_to_the_window_and_says_so(self):
        snap = Collector(make_sources(self.DeniedBoot())).collect()
        self.assertEqual(snap.hardware, [])
        self.assertEqual(snap.hardware_scope.source, "window")
        self.assertFalse(snap.hardware_scope.complete)
        self.assertIn("permission denied", snap.hardware_scope.detail)

    def test_a_selected_boot_is_the_one_read(self):
        fake = self.BootJournal()
        snap = Collector(make_sources(fake)).collect(
            window=ReadWindow(boot_id="boot-old"))
        self.assertEqual(snap.hardware_scope.boot_id, "boot-old")
        self.assertTrue(any("--boot=boot-old" in " ".join(call)
                            for call in fake.calls))


if __name__ == "__main__":
    unittest.main()
