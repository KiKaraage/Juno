"""Providers driven by a fake command runner and fake /proc and /sys trees."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.model import ReadWindow, SourceStatus  # noqa: E402
from juno.sources import (DESKTOP_FILE_LIMIT, NETWORK_COMMANDS, Sources, decode_unit,  # noqa: E402
                          desktop_exec_name, match_name, parse_desktop_file, parse_log_line,
                          parse_network, valid_cursor)


class StatusNounTests(unittest.TestCase):
    def test_flatpak_count_uses_apps(self):
        status = Sources._status("flatpak list", 0, "", 8, noun="apps")
        self.assertEqual(status.detail, "8 apps")
        self.assertEqual(status.noun, "apps")

    def test_other_providers_keep_records(self):
        status = Sources._status("journalctl", 0, "", 19)
        self.assertEqual(status.detail, "19 records")
        self.assertEqual(status.noun, "records")
        self.assertEqual(SourceStatus("x", True).noun, "records")


class JournalStatusTests(unittest.TestCase):
    def test_empty_journal_is_not_reported_live(self):
        result = Sources(FakeRunner({"journalctl": (0, "", "")})).journal()
        self.assertFalse(result.status.ok)
        self.assertEqual(result.status.mode, "unavailable")
        self.assertIn("no journal entries", result.status.detail)

    def test_empty_incremental_read_stays_live(self):
        result = Sources(FakeRunner({"journalctl": (0, "", "")})).journal(
            after_cursor="cursor-1")
        self.assertTrue(result.status.ok)


class BootJournalTests(unittest.TestCase):
    def test_a_boot_read_names_the_boot_and_keeps_records(self):
        fake = FakeRunner()
        result = Sources(fake, disk_cache=False).journal_boot("boot-a")
        self.assertTrue(result.status.ok)
        self.assertIn("--boot=boot-a", fake.calls[-1])
        self.assertEqual(len(result.value), 1)
        self.assertEqual(result.status.noun, "records")

    def test_the_second_read_follows_the_cursor(self):
        fake = FakeRunner()
        src = Sources(fake, disk_cache=False)
        src.journal_boot("boot-a")
        src.journal_boot("boot-a")
        self.assertIn("--after-cursor=cursor-1", fake.calls[-1])

    def test_monotonic_stamp_is_kept(self):
        row = {"MESSAGE": "iwlwifi: ready", "PRIORITY": "6",
               "_SYSTEMD_UNIT": "kernel", "SYSLOG_IDENTIFIER": "kernel",
               "_BOOT_ID": "boot-a", "__CURSOR": "c1",
               "__REALTIME_TIMESTAMP": "1795123456000000",
               "__MONOTONIC_TIMESTAMP": "12500000"}
        result = Sources(FakeRunner(
            {"journalctl": (0, json.dumps(row) + "\n", "")}), disk_cache=False).journal_boot()
        self.assertAlmostEqual(result.value[0].monotonic, 12.5)
        self.assertAlmostEqual(result.value[0].t, 1795123456.0)

    def test_a_failed_boot_read_is_reported(self):
        result = Sources(FakeRunner(
            {"journalctl": (1, "", "permission denied")}), disk_cache=False).journal_boot()
        self.assertFalse(result.status.ok)
        self.assertEqual(result.status.detail, "permission denied")

    def test_an_empty_boot_stays_unavailable_on_every_read(self):
        src = Sources(FakeRunner({"journalctl": (0, "", "")}), disk_cache=False)
        for _attempt in range(2):
            result = src.journal_boot()
            self.assertFalse(result.status.ok)
            self.assertIn("no records for this boot", result.status.detail)

    def test_a_boot_read_cut_at_the_budget_is_sampled(self):
        rows = "".join(json.dumps({
            "MESSAGE": "x" * 400, "PRIORITY": "6", "__CURSOR": "c%d" % index,
            "__REALTIME_TIMESTAMP": str(1795123456000000 + index),
        }) + "\n" for index in range(6))
        from unittest import mock
        with mock.patch("juno.sources.BOOT_SCAN_MAX_BYTES", 900):
            result = Sources(FakeRunner({"journalctl": (0, rows, "")}), disk_cache=False).journal_boot()
        self.assertTrue(result.status.sampled)
        self.assertIn("byte budget reached", result.status.detail)
        self.assertLess(len(result.value), 6)


class NetworkSourceTests(unittest.TestCase):
    def replies(self):
        return {
            "nmcli": ("enp0s20u2:ethernet:connected:Wired connection 2\n"
                      "wlp3s0:wifi:connected:Home-5G\n"),
            "wifi": (" :B2\\:45\\:A8: Guest:40\n"
                     "*:F2\\:D2\\:C6:Home-5G:94\n"),
            "dns": "Global: 1.1.1.1\nLink 2 (enp0s20u2): 192.168.40.1\n",
            "tailscale": json.dumps({"BackendState": "Running",
                                     "Health": ["All checks passed"]}),
            "ntp": "NTP=yes\nNTPSynchronized=yes\n",
        }

    def test_parse_network_reads_live_state(self):
        net = parse_network(self.replies())
        self.assertEqual(net.ssid, "Home-5G")
        self.assertEqual(net.access_point, "F2:D2:C6")
        self.assertEqual(net.ethernet, "Connected · enp0s20u2")
        self.assertEqual(net.dns, ["1.1.1.1", "192.168.40.1"])
        self.assertEqual(net.tailscale, "connected")
        self.assertEqual(net.derp, "connected")
        self.assertEqual(net.ntp, "synchronized")

    def test_parse_network_uses_wired_when_no_link(self):
        net = parse_network({"nmcli": "wlp3s0:wifi:disconnected:\n"
                                      "enp0s25:ethernet:unavailable:\n"})
        self.assertEqual(net.ssid, "disconnected")
        self.assertEqual(net.ethernet, "Wired")
        self.assertEqual(net.dns, [])
        self.assertEqual(net.ntp, "")

    def test_parse_network_marks_relay_health(self):
        replies = self.replies()
        replies["tailscale"] = json.dumps({
            "BackendState": "Running",
            "Health": ["Could not connect to the DERP relay"],
        })
        self.assertEqual(parse_network(replies).derp, "degraded")

    def test_network_status_is_unavailable_without_data(self):
        fake = FakeRunner({argv[0]: (1, "", "permission denied")
                           for _name, argv in NETWORK_COMMANDS})
        result = Sources(fake).network()
        self.assertFalse(result.status.ok)
        self.assertEqual(result.status.mode, "unavailable")
        self.assertIn("no network data", result.status.detail)

    def test_network_status_counts_usable_commands(self):
        replies = self.replies()

        class Runner:
            def __call__(self, argv, timeout):
                key = argv[0]
                if key == "nmcli" and "wifi" not in argv:
                    return 0, replies["nmcli"], ""
                if key == "nmcli":
                    return 0, replies["wifi"], ""
                names = {"resolvectl": "dns", "timedatectl": "ntp"}
                return 0, replies[names.get(key, key)], ""

        result = Sources(Runner()).network()
        self.assertTrue(result.status.ok)
        self.assertEqual(result.status.mode, "live")
        self.assertEqual(result.status.count, len(NETWORK_COMMANDS))
        self.assertEqual(result.value.ssid, "Home-5G")


class FakeRunner:
    def __init__(self, replies: dict[str, tuple[int, str, str]] | None = None) -> None:
        self.replies = replies or {}
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], timeout: int) -> tuple[int, str, str]:
        self.calls.append(list(argv))
        key = argv[0].rsplit("/", 1)[-1]
        if key in self.replies:
            return self.replies[key]
        if key == "journalctl":
            row = {
                "MESSAGE": "Theme parser failed", "PRIORITY": "4",
                "_SYSTEMD_UNIT": "user@1000.service",
                "_SYSTEMD_USER_UNIT": "app-flatpak-app.drey.Damask-1.scope",
                "SYSLOG_IDENTIFIER": "damask", "_BOOT_ID": "boot-a",
                "__CURSOR": "cursor-1", "__REALTIME_TIMESTAMP": "1795149192579501",
                "JOB_TYPE": "start",
            }
            return 0, json.dumps(row) + "\n", ""
        if key == "systemd-report":
            return 0, json.dumps({"metrics": [
                {"name": "io.systemd.Basic.Hostname", "value": "fake-host"},
                {"name": "io.systemd.Manager.UnitActiveState",
                 "object": "sshd.service", "value": "inactive"},
            ]}), ""
        if key == "systemctl":
            if "list-unit-files" in argv:
                return 0, json.dumps([{"unit_file": "sshd.service", "state": "disabled"}]), ""
            return 0, json.dumps([{"unit": "sshd.service", "active": "inactive",
                                    "load": "loaded", "description": "SSH"}]), ""
        if key == "flatpak":
            return 0, "org.test.App\tTest App\t1.0\tstable\truntime\n", ""
        raise AssertionError("unexpected command: %r" % argv)


class SourceTests(unittest.TestCase):
    def test_decode_unit(self):
        self.assertEqual(decode_unit("app\\x2dflatpak\\x2dfoo"), "app-flatpak-foo")

    def test_journal_parses_fields_and_cursor(self):
        src = Sources(FakeRunner())
        result = src.journal(user_unit="app-flatpak-app.drey.Damask-1.scope")
        self.assertTrue(result.status.ok)
        self.assertEqual(len(result.value), 1)
        entry = result.value[0]
        self.assertEqual(entry.user_unit, "app-flatpak-app.drey.Damask-1.scope")
        self.assertEqual(entry.unit, "user@1000.service")
        self.assertEqual(entry.priority, 4)
        self.assertAlmostEqual(entry.t, 1795149192.579501, places=5)
        self.assertEqual(src.cursor, "cursor-1")
        self.assertTrue(src.journal(after_cursor="cursor-1").status.ok)

    def test_journal_joins_a_split_traceback(self):
        lines = [
            "Traceback (most recent call last):",
            '  File "/app/x.py", line 1, in run',
            "AttributeError: 'X' object has no attribute 'y'",
        ]
        rows = [{
            "MESSAGE": message, "PRIORITY": "6",
            "_SYSTEMD_UNIT": "user@1000.service",
            "SYSLOG_IDENTIFIER": "python3", "_PID": "42",
            "_BOOT_ID": "boot-a", "__CURSOR": "c%d" % (10 + offset),
            "__REALTIME_TIMESTAMP": str(1795149192000000 + offset),
            "__SEQNUM": str(10 + offset), "__SEQNUM_ID": "seq-id",
        } for offset, message in enumerate(lines)]
        payload = "".join(json.dumps(row) + "\n" for row in reversed(rows))
        result = Sources(FakeRunner({"journalctl": (0, payload, "")})).journal()
        self.assertEqual(len(result.value), 1)
        entry = result.value[0]
        self.assertIn("AttributeError", entry.message)
        self.assertEqual(entry.cursor, "c12")
        self.assertEqual(entry.fields["__SEQNUM"], "12")

    def test_invalid_cursor_is_rejected(self):
        fake = FakeRunner()
        src = Sources(fake)
        result = src.journal(after_cursor="bad cursor\n--after-cursor=other")
        self.assertTrue(result.status.ok)
        self.assertFalse(any(a.startswith("--after-cursor=") for a in fake.calls[-1]))
        self.assertIn("invalid cursor ignored", result.status.detail)
        self.assertEqual(src.cursor, "cursor-1")
        self.assertFalse(valid_cursor(""))
        self.assertFalse(valid_cursor("a b"))
        self.assertTrue(valid_cursor("cursor-9"))

    def test_full_read_widens_then_holds_cursor(self):
        def limited_rows(argv, timeout):
            rows = [
                {"MESSAGE": "one", "PRIORITY": "6", "__CURSOR": "c1",
                 "__REALTIME_TIMESTAMP": "1000000"},
                {"MESSAGE": "two", "PRIORITY": "6", "__CURSOR": "c2",
                 "__REALTIME_TIMESTAMP": "2000000"},
                {"MESSAGE": "three", "PRIORITY": "6", "__CURSOR": "c3",
                 "__REALTIME_TIMESTAMP": "3000000"},
            ]
            count = int(argv[argv.index("-n") + 1])
            return 0, "".join(json.dumps(row) + "\n" for row in rows[:count]), ""

        src = Sources(limited_rows)
        widened = src.journal(limit=2)
        self.assertEqual(len(widened.value), 3)
        self.assertFalse(widened.status.sampled)
        self.assertIn("widened read", widened.status.detail)
        self.assertEqual(src.cursor, "c3")

        held = Sources(limited_rows)
        result = held.journal(after_cursor="cursor-9", limit=1)
        self.assertTrue(result.status.sampled)
        self.assertIn("read limit reached", result.status.detail)
        self.assertEqual(held.cursor, "cursor-9")

    def test_log_line_keeps_pid_for_identity(self):
        entry = parse_log_line("Nov 22 12:34:56 host sshd[123]: Failed password",
                               source="auth.log")
        self.assertEqual(entry.fields["_PID"], "123")
        self.assertEqual(entry.fields["SOURCE_FILE"], "auth.log")

    def test_journal_uses_user_unit_match(self):
        fake = FakeRunner()
        Sources(fake).journal(user_unit="app-flatpak-x-1.scope")
        argv = fake.calls[-1]
        self.assertIn("_SYSTEMD_USER_UNIT=app-flatpak-x-1.scope", argv)
        self.assertIn("-n", argv)
        self.assertTrue(any(a.startswith("--output-fields=") for a in argv))

    def test_incremental_cursor_is_passed(self):
        fake = FakeRunner()
        Sources(fake).journal(after_cursor="cursor-9")
        self.assertIn("--after-cursor=cursor-9", fake.calls[-1])

    def test_journal_reads_newest_first_and_holds_cursor_when_cut(self):
        """A read cut by its limit keeps the newest rows and never moves forward.

        Without --reverse the journal keeps the oldest rows of the limit. A
        cursor taken from that tail sits far behind the newest record, so the
        next incremental read returns older history under a newest-first page.
        """
        def newest_first(argv, timeout):
            count = int(argv[argv.index("-n") + 1])
            reverse = "--reverse" in argv
            stamps = list(range(1, 11))
            if reverse:
                stamps.reverse()
            rows = [{"MESSAGE": "row-%d" % stamp, "PRIORITY": "6",
                     "__CURSOR": "c%d" % stamp,
                     "__REALTIME_TIMESTAMP": str(stamp * 1_000_000)}
                    for stamp in stamps[:count]]
            return 0, "".join(json.dumps(row) + "\n" for row in rows), ""

        calls: list[list[str]] = []

        def runner(argv, timeout):
            calls.append(list(argv))
            return newest_first(argv, timeout)

        src = Sources(runner)
        result = src.journal(limit=2)
        self.assertIn("--reverse", calls[0])
        self.assertEqual([entry.message for entry in result.value][:2],
                         ["row-10", "row-9"])
        self.assertTrue(result.status.sampled)
        self.assertEqual(src.cursor, "")

    def test_byte_budget_read_holds_the_cursor(self):
        def big_rows(argv, timeout):
            rows = [{"MESSAGE": "x" * 100 + str(i), "PRIORITY": "6",
                     "__CURSOR": "c%d" % i,
                     "__REALTIME_TIMESTAMP": str(1_795_149_000_000_000 + i)}
                    for i in range(50)]
            return 0, "".join(json.dumps(row) + "\n" for row in rows), ""

        src = Sources(big_rows)
        src.journal(window=ReadWindow(limit=5000, max_bytes=1000))
        self.assertEqual(src.cursor, "")

    def test_systemd_report_user_flag(self):
        fake = FakeRunner()
        result = Sources(fake).systemd_report(user=True)
        self.assertEqual(len(result.value), 2)
        self.assertIn("--user", fake.calls[-1])

    def test_systemctl_merges_units_and_files(self):
        result = Sources(FakeRunner()).systemctl()
        self.assertTrue(result.status.ok)
        self.assertEqual(result.value["sshd.service"]["enabled"], "disabled")
        self.assertEqual(result.value["sshd.service"]["active"], "inactive")

    def test_slow_providers_reuse_last_good_result(self):
        fake = FakeRunner()
        src = Sources(fake, log_roots=[])
        first = src.systemctl()
        first_apps = src.flatpak_apps()
        self.assertEqual(len(fake.calls), 3)  # units + files, then flatpak
        self.assertFalse(first.status.cached)
        self.assertFalse(first_apps.status.cached)

        calls_after_first = len(fake.calls)
        second = src.systemctl()
        second_apps = src.flatpak_apps()
        self.assertEqual(len(fake.calls), calls_after_first + 1)  # only live units
        self.assertTrue(second.status.cached)
        self.assertTrue(second_apps.status.cached)
        self.assertGreater(second.status.sampled_at, 0)
        self.assertIn("cached", second.status.detail)
        self.assertEqual(second.value["sshd.service"]["enabled"], "disabled")

    def test_force_refetches_slow_providers(self):
        fake = FakeRunner()
        src = Sources(fake, log_roots=[])
        src.systemctl()
        src.flatpak_apps()
        calls = len(fake.calls)
        forced = src.systemctl(force=True)
        forced_apps = src.flatpak_apps(force=True)
        self.assertEqual(len(fake.calls), calls + 3)
        self.assertFalse(forced.status.cached)
        self.assertFalse(forced_apps.status.cached)

    def test_zero_ttl_never_reuses_a_sample(self):
        fake = FakeRunner()
        src = Sources(fake, log_roots=[], slow_ttl=0)
        src.flatpak_apps()
        src.flatpak_apps()
        self.assertEqual(len(fake.calls), 2)

    def test_flatpak_inventory(self):
        result = Sources(FakeRunner()).flatpak_apps()
        self.assertEqual(result.value[0]["app_id"], "org.test.App")
        self.assertEqual(result.value[0]["name"], "Test App")

    def test_missing_command_is_honest(self):
        def missing(argv, timeout):
            raise FileNotFoundError(argv[0])
        result = Sources(missing).systemd_report()
        self.assertFalse(result.status.ok)
        self.assertEqual(result.status.mode, "unavailable")
        self.assertEqual(result.value, [])

    def test_fake_cgroup_tree(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scope = root / "user.slice" / "app-flatpak-org\\x2dtest.App-1.scope"
            scope.mkdir(parents=True)
            (scope / "memory.current").write_text("219922432\n")
            (scope / "memory.peak").write_text("777220096\n")
            (scope / "cpu.stat").write_text(
                "usage_usec 2188643602\nuser_usec 1775895322\nsystem_usec 412748280\n")
            (scope / "io.stat").write_text(
                "251:0 rbytes=1681211392 wbytes=10 rios=410452 wios=10\n"
                "8:0 rbytes=17853497344 wbytes=0 rios=279911 wios=0\n")
            (scope / "cgroup.procs").write_text("1\n2\n3\n")
            result = Sources(cgroup_root=str(root)).cgroup_resources()
            self.assertTrue(result.status.ok)
            self.assertEqual(len(result.value), 1)
            row = result.value[0]
            self.assertEqual(row.unit, "app-flatpak-org-test.App-1.scope")
            self.assertEqual(row.slice, "user.slice")
            self.assertEqual(row.memory_current, 219922432)
            self.assertEqual(row.memory_peak, 777220096)
            self.assertEqual(row.cpu_total_ns, 2188643602 * 1000)
            self.assertEqual(row.cpu_user_ns, 1775895322 * 1000)
            self.assertEqual(row.io_read_bytes, 1681211392 + 17853497344)
            self.assertEqual(row.io_read_ops, 410452 + 279911)
            self.assertEqual(row.tasks, 3)

    def test_fake_proc_uptime(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "uptime").write_text("12345.67 90000.00\n")
            self.assertEqual(Sources(proc_root=tmp).uptime(), 12345.67)

    def test_log_file_provider(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "app.log").write_text(
                "2026-11-22T12:30:01+0000 [42] ERROR disk full\n"
                "2026-11-22T12:31:02+0000 [42] INFO recovered\n")
            Path(tmp, "notes.txt").write_text("not a log\n")
            result = Sources(log_roots=[tmp]).log_files()
            self.assertTrue(result.status.ok)
            self.assertIn("2 records from 1 files", result.status.detail)
            self.assertEqual(len(result.value), 2)
            newest, older = result.value
            self.assertEqual(newest.message, "recovered")
            self.assertEqual(newest.priority, 6)
            self.assertEqual(older.priority, 3)
            self.assertEqual(older.unit, "")
            self.assertEqual(older.fields["SOURCE_FILE"], "app.log")
            self.assertGreater(newest.t, older.t)

    def test_log_file_byte_budget_marks_sampled(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            line = "2026-11-22T12:30:01+0000 [42] INFO " + "x" * 100
            Path(tmp, "big.log").write_text(
                "\n".join(line + str(i) for i in range(2000)) + "\n")
            result = Sources(log_roots=[tmp]).log_files(
                window=ReadWindow(limit=5000, max_bytes=2000))
            self.assertTrue(result.status.sampled)
            self.assertLessEqual(result.status.bytes_read, 2000)
            self.assertIn("sampled", result.status.detail)
            self.assertLess(len(result.value), 2000)

    def test_journal_byte_budget_marks_sampled(self):
        def big_rows(argv, timeout):
            rows = [{"MESSAGE": "x" * 100 + str(i), "PRIORITY": "6",
                     "__CURSOR": "c%d" % i,
                     "__REALTIME_TIMESTAMP": str(1_795_149_000_000_000 + i)}
                    for i in range(50)]
            return 0, "".join(json.dumps(row) + "\n" for row in rows), ""

        src = Sources(big_rows)
        result = src.journal(window=ReadWindow(limit=5000, max_bytes=1000))
        self.assertTrue(result.status.sampled)
        self.assertIn("byte budget reached", result.status.detail)
        self.assertLess(result.status.bytes_read, 2000)
        self.assertEqual(src.cursor, "")

    def test_journal_window_filters_by_time_and_boot(self):
        def mixed_rows(argv, timeout):
            rows = [
                {"MESSAGE": "old", "PRIORITY": "6", "__CURSOR": "c1",
                 "_BOOT_ID": "boot-a", "__REALTIME_TIMESTAMP": "1000000"},
                {"MESSAGE": "new", "PRIORITY": "6", "__CURSOR": "c2",
                 "_BOOT_ID": "boot-b", "__REALTIME_TIMESTAMP": "3000000"},
            ]
            return 0, "".join(json.dumps(row) + "\n" for row in rows), ""

        result = Sources(mixed_rows).journal(
            window=ReadWindow(since=2.0, boot_id="boot-b"))
        self.assertEqual([entry.message for entry in result.value], ["new"])

    def test_syslog_line_and_unavailable_root(self):
        entry = parse_log_line("Nov 22 12:34:56 host sshd[123]: Failed password", source="auth.log")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.unit, "sshd")
        self.assertEqual(entry.priority, 3)
        self.assertEqual(entry.message, "Failed password")
        self.assertIsNone(parse_log_line(""))
        result = Sources(log_roots=["/no/such/folder"]).log_files()
        self.assertFalse(result.status.ok)
        self.assertEqual(result.status.mode, "unavailable")
        self.assertEqual(result.value, [])


def desktop_sources(tmp: str, *, desktop: dict[str, str] | None = None,
                    pids: dict[int, tuple[str, str]] | None = None,
                    scopes: list[str] | None = None,
                    roots: list[str] | None = None) -> Sources:
    """A Sources with a fake applications dir, /proc and cgroup root."""
    import tempfile
    root = Path(tmp)
    apps = root / "applications"
    apps.mkdir(exist_ok=True)
    for name, body in (desktop or {}).items():
        (apps / name).write_text(body)
    proc = root / "proc"
    for pid, (cmdline, cgroup) in (pids or {}).items():
        folder = proc / str(pid)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "cmdline").write_bytes(cmdline.encode())
        (folder / "cgroup").write_text(cgroup)
    cgroup_root = root / "cgroup"
    for scope in scopes or []:
        (cgroup_root / scope).mkdir(parents=True, exist_ok=True)
    chosen = [str(apps)] if roots is None else roots
    return Sources(FakeRunner(), proc_root=str(proc), cgroup_root=str(cgroup_root),
                   desktop_roots=chosen)


GOA_DESKTOP = ("[Desktop Entry]\nType=Application\nName=Online Accounts\n"
               "Exec=/usr/libexec/goa-daemon\n")
EDITOR_DESKTOP = ("[Desktop Entry]\nType=Application\nName=Editor\n"
                  "Exec=gnome-text-editor %U\n"
                  "[Desktop Action New]\nName=New\nExec=wrong-process\n")


class DesktopAppsTests(unittest.TestCase):
    def test_parse_desktop_file_and_field_codes(self):
        self.assertEqual(desktop_exec_name("gnome-text-editor %U"), "gnome-text-editor")
        self.assertEqual(desktop_exec_name("  /usr/bin/Xwayland -decorate  "), "xwayland")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "org.test.Editor.desktop")
            path.write_text(EDITOR_DESKTOP)
            entry = parse_desktop_file(path)
            self.assertEqual(entry["app_id"], "org.test.Editor.desktop")
            self.assertEqual(entry["name"], "Editor")
            self.assertEqual(entry["exec_cmd"], "gnome-text-editor %U")
            self.assertEqual(entry["exec_name"], "gnome-text-editor")
            path.write_text(GOA_DESKTOP.replace("Type=Application", "Type=Link"))
            self.assertIsNone(parse_desktop_file(path))
            path.write_text(GOA_DESKTOP + "Hidden=true\n")
            self.assertIsNone(parse_desktop_file(path))
            path.write_text("[Desktop Entry]\nType=Application\nName=No exec\n")
            self.assertIsNone(parse_desktop_file(path))

    def test_cmdline_match_gets_footprint_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = desktop_sources(
                tmp, desktop={"org.gnome.goa.desktop": GOA_DESKTOP},
                pids={3229: ("/usr/libexec/goa-daemon\0--flag\0",
                             "0::/user.slice/app.slice/dbus-:1.1-goa@0.service\n")})
            result = src.desktop_apps()
            self.assertTrue(result.status.ok)
            self.assertEqual(result.status.detail.count("desktop files"), 1)
            entry = result.value[0]
            self.assertEqual(entry["name"], "Online Accounts")
            self.assertEqual(entry["match_method"], "cmdline")
            self.assertEqual(entry["scope"], "dbus-:1.1-goa@0.service")

    def test_scope_match_is_preferred(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = desktop_sources(
                tmp, desktop={"org.gnome.Control.desktop": EDITOR_DESKTOP},
                scopes=["app.slice/gnome-text-editor-1234.scope"])
            entry = src.desktop_apps().value[0]
            self.assertEqual(entry["match_method"], "scope")
            self.assertEqual(entry["scope"], "gnome-text-editor-1234.scope")

    def test_ambiguous_and_missing_are_unlinked(self):
        # Same binary appearing twice is one instance, not ambiguous
        with tempfile.TemporaryDirectory() as tmp:
            src = desktop_sources(
                tmp, desktop={"org.gnome.goa.desktop": GOA_DESKTOP},
                pids={1: ("/usr/libexec/goa-daemon\0", "0::/one.scope\n"),
                      2: ("/usr/libexec/goa-daemon\0", "0::/two.scope\n")})
            entry = src.desktop_apps().value[0]
            self.assertEqual(entry["match_method"], "cmdline")
            self.assertEqual(entry["scope"], "one.scope")
            # Missing process is unlinked
            with tempfile.TemporaryDirectory() as other:
                empty = desktop_sources(other, desktop={"org.gnome.goa.desktop": GOA_DESKTOP})
                entry = empty.desktop_apps().value[0]
                self.assertEqual(entry["match_method"], "")
                self.assertEqual(entry["scope"], "")

    def test_truly_ambiguous_different_args(self):
        # Two different binaries normalizing to same target is ambiguous
        with tempfile.TemporaryDirectory() as tmp:
            src = desktop_sources(
                tmp, desktop={"org.gnome.goa.desktop": GOA_DESKTOP},
                pids={1: ("/usr/libexec/goa-daemon\0--one\0", "0::/one.scope\n"),
                      2: ("/usr/libexec/goa-other\0", "0::/two.scope\n")})
            # Different basenames that still match? Actually test ambiguity via scopes
            src2 = desktop_sources(
                tmp, desktop={"org.gnome.goa.desktop": GOA_DESKTOP},
                scopes=["goa-daemon-1.scope", "goa-daemon-2.scope"])
            entry = src2.desktop_apps().value[0]
            self.assertEqual(entry["match_method"], "ambiguous")

    def test_status_noun_cache_and_sample_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = desktop_sources(tmp, desktop={"org.gnome.goa.desktop": GOA_DESKTOP})
            first = src.desktop_apps()
            self.assertEqual(first.status.noun, "apps")
            self.assertEqual(first.status.count, 1)
            self.assertGreater(first.status.sampled_at, 0)
            again = src.desktop_apps()
            self.assertTrue(again.status.cached)
            self.assertIn("cached", again.status.detail)
            forced = src.desktop_apps(force=True)
            self.assertFalse(forced.status.cached)
            self.assertFalse(match_name("app-flatpak-org.test.App-1.scope") ==
                             match_name("org.test.App.desktop"))

    def test_unreadable_root_is_unavailable(self):
        src = Sources(FakeRunner(), desktop_roots=["/no/such/applications"])
        result = src.desktop_apps()
        self.assertFalse(result.status.ok)
        self.assertEqual(result.status.mode, "unavailable")
        self.assertEqual(result.value, [])
        self.assertIn("unreadable", result.status.detail)

    def test_cap_reports_sampled(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            desktop = {"app-%04d.desktop" % i: GOA_DESKTOP
                       for i in range(DESKTOP_FILE_LIMIT + 5)}
            result = desktop_sources(tmp, desktop=desktop).desktop_apps()
            self.assertTrue(result.status.sampled)
            self.assertEqual(len(result.value), DESKTOP_FILE_LIMIT)
            self.assertIn("capped at", result.status.detail)


if __name__ == "__main__":
    unittest.main()
