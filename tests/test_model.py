"""Model behaviour: cumulative counters, redaction, derived health."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.model import (DEFAULT_LOG_WINDOW, AppFootprint, BootInfo, CounterSample,  # noqa: E402
                        Health, LogEntry, LogPattern, ReadWindow, Redaction, Snapshot,
                        Unit, boot_start, entry_copy_text, entry_identity, find_entry,
                        format_full_time, group_tracebacks, health_copy_text, in_window,
                        merge_logs, range_window, redact_text, snapshot_from_dict)

try:
    from juno.widgets import format_count
except (ImportError, ValueError):
    format_count = None


class CounterTests(unittest.TestCase):
    def test_delta_needs_same_boot(self):
        a = CounterSample("boot-a", 100.0, 500)
        b = CounterSample("boot-a", 101.0, 520)
        c = CounterSample("boot-b", 102.0, 10)
        self.assertEqual(b.delta_since(a), 20)
        self.assertIsNone(c.delta_since(b))

    def test_delta_never_goes_backwards(self):
        a = CounterSample("boot-a", 100.0, 500)
        self.assertIsNone(CounterSample("boot-a", 99.0, 600).delta_since(a))
        self.assertIsNone(CounterSample("boot-a", 101.0, 400).delta_since(a))


class WindowTests(unittest.TestCase):
    def test_in_window_filters_time_and_boot(self):
        entry = LogEntry(t=100.0, unit="u", priority=6, message="m", boot_id="boot-a")
        self.assertTrue(in_window(entry, DEFAULT_LOG_WINDOW))
        self.assertFalse(in_window(entry, ReadWindow(since=101.0)))
        self.assertFalse(in_window(entry, ReadWindow(until=99.0)))
        self.assertFalse(in_window(entry, ReadWindow(boot_id="boot-b")))
        self.assertTrue(in_window(entry, ReadWindow(boot_id="boot-a")))

    def test_widen_scales_bounds(self):
        wide = DEFAULT_LOG_WINDOW.widen(4)
        self.assertEqual(wide.limit, DEFAULT_LOG_WINDOW.limit * 4)
        self.assertEqual(wide.max_bytes, DEFAULT_LOG_WINDOW.max_bytes * 4)


class RangeTests(unittest.TestCase):
    def test_presets_set_a_bounded_since(self):
        now = 1_795_149_000.0
        self.assertEqual(range_window("all", now).since, 0.0)
        self.assertEqual(range_window("15m", now).since, now - 900)
        self.assertEqual(range_window("1h", now).since, now - 3600)

    def test_today_starts_at_midnight(self):
        now = 1_795_149_000.0
        since = range_window("today", now).since
        self.assertLessEqual(since, now)
        self.assertGreater(now - since, 0)
        self.assertLessEqual(now - since, 86400)


class MergeTests(unittest.TestCase):
    def test_merge_deduplicates_by_cursor(self):
        old = [LogEntry(t=1, unit="u", priority=6, message="a", cursor="c1"),
               LogEntry(t=2, unit="u", priority=6, message="b", cursor="c2")]
        new = [LogEntry(t=2, unit="u", priority=6, message="b", cursor="c2"),
               LogEntry(t=3, unit="u", priority=6, message="c", cursor="c3")]
        merged = merge_logs(old, new)
        self.assertEqual([e.cursor for e in merged], ["c3", "c2", "c1"])

    def test_composite_identity_includes_process_and_source(self):
        first = LogEntry(t=1, unit="sshd", priority=3, message="Failed",
                         identifier="sshd", fields={"SOURCE_FILE": "auth.log", "_PID": "1"})
        same = LogEntry(t=1, unit="sshd", priority=3, message="Failed",
                        identifier="sshd", fields={"SOURCE_FILE": "auth.log", "_PID": "1"})
        other_pid = LogEntry(t=1, unit="sshd", priority=3, message="Failed",
                             identifier="sshd", fields={"SOURCE_FILE": "auth.log", "_PID": "2"})
        self.assertEqual(entry_identity(first), entry_identity(same))
        self.assertNotEqual(entry_identity(first), entry_identity(other_pid))
        self.assertEqual(len(merge_logs([first], [same, other_pid])), 2)

    def test_merge_caps_newest_entries(self):
        entries = [LogEntry(t=float(i), unit="u", priority=6,
                            message="m%d" % i, cursor="c%d" % i)
                   for i in range(10)]
        merged = merge_logs([], entries, max_entries=3)
        self.assertEqual([e.cursor for e in merged], ["c9", "c8", "c7"])


def traceback_entries(*, pid: str = "42", start: int = 10) -> list[LogEntry]:
    """The fixture's shape: one traceback, one record per line, newest first."""
    lines = [
        "Traceback (most recent call last):",
        '  File "/app/x.py", line 1, in run',
        "    center.grow(item)",
        "AttributeError: 'X' object has no attribute 'y'",
    ]
    entries = []
    for offset, message in enumerate(lines):
        seq = start + offset
        entries.append(LogEntry(
            t=100.0 + offset * 0.003, unit="user@1000.service",
            user_unit="app.scope", priority=6, message=message,
            identifier="python3", boot_id="boot-a", cursor="c%d" % seq,
            fields={"_PID": pid, "__SEQNUM": str(seq),
                    "__SEQNUM_ID": "seq-id", "MESSAGE": message},
        ))
    return list(reversed(entries))


class TracebackGroupTests(unittest.TestCase):
    def test_one_traceback_becomes_one_entry(self):
        entries = traceback_entries()
        grouped = group_tracebacks(entries)
        self.assertEqual(len(grouped), 1)
        entry = grouped[0]
        self.assertEqual(entry.message.splitlines()[0], "Traceback (most recent call last):")
        self.assertIn("AttributeError", entry.message)
        self.assertEqual(entry.t, 100.0)
        self.assertEqual(entry.cursor, "c13")
        self.assertEqual(entry.fields["__SEQNUM"], "13")
        self.assertEqual(entry.fields["MESSAGE"], entry.message)

    def test_a_run_without_the_header_is_left_alone(self):
        entries = traceback_entries()[:-1]
        self.assertEqual(group_tracebacks(entries), entries)

    def test_a_different_pid_is_not_joined(self):
        entries = traceback_entries()
        header = entries[-1]
        entries[-1] = LogEntry(**{**header.__dict__, "fields": {
            **header.fields, "_PID": "99"}})
        grouped = group_tracebacks(entries)
        self.assertEqual(len(grouped), len(entries))

    def test_a_seqnum_gap_is_not_joined(self):
        entries = traceback_entries()
        header = entries[-1]
        entries[-1] = LogEntry(**{**header.__dict__, "fields": {
            **header.fields, "__SEQNUM": "99"}})
        grouped = group_tracebacks(entries)
        self.assertEqual(len(grouped), len(entries))

    def test_records_without_a_seqnum_pass_through(self):
        file_entry = LogEntry(t=50.0, unit="tag", priority=6, message="x")
        entries = [file_entry, *traceback_entries()]
        grouped = group_tracebacks(entries)
        self.assertIs(grouped[0], file_entry)
        self.assertEqual(len(grouped), 2)


class VisibleEqualTests(unittest.TestCase):
    def test_taken_and_cursor_are_not_content(self):
        a = Snapshot(taken=1.0, cursor="c1", health=Health(label="Healthy"))
        b = Snapshot(taken=2.0, cursor="c2", health=Health(label="Healthy"))
        self.assertTrue(a.visible_equal(b))
        self.assertFalse(a.visible_equal(None))

    def test_changed_content_is_not_equal(self):
        a = Snapshot(health=Health(label="Healthy"))
        b = Snapshot(health=Health(label="Degraded"))
        self.assertFalse(a.visible_equal(b))
        self.assertFalse(a.visible_equal(b, scope="overview"))

    def test_scope_checks_only_the_active_place(self):
        a = Snapshot(logs=[LogEntry(t=1, unit="u", priority=6, message="a")])
        b = Snapshot(logs=[LogEntry(t=2, unit="u", priority=6, message="b")])
        self.assertFalse(a.visible_equal(b, scope="logs"))
        self.assertFalse(a.visible_equal(b, scope="logs-timeline"))
        self.assertTrue(a.visible_equal(b, scope="sources"))

    def test_shared_counts_are_checked_in_every_scope(self):
        a = Snapshot(resources=[], units=[])
        b = Snapshot(resources=[], units=[])
        self.assertTrue(a.visible_equal(b, scope="sources"))
        b.units.append(Unit(name="x"))
        self.assertFalse(a.visible_equal(b, scope="sources"))


class BootInfoTests(unittest.TestCase):
    def test_start_within_a_day_is_recent(self):
        boot = BootInfo(boot_id="boot-a", kernel_start=1_795_150_000.0)
        self.assertTrue(boot.start_is_recent(1_795_150_000.0 + 24 * 3600))

    def test_start_older_than_a_day_is_not_recent(self):
        boot = BootInfo(boot_id="boot-a", kernel_start=1_795_150_000.0)
        self.assertFalse(boot.start_is_recent(1_795_150_000.0 + 24 * 3600 + 1))

    def test_missing_start_or_snapshot_time_is_not_recent(self):
        self.assertFalse(BootInfo(boot_id="boot-a").start_is_recent(1_795_150_000.0))
        boot = BootInfo(boot_id="boot-a", kernel_start=1_795_150_000.0)
        self.assertFalse(boot.start_is_recent(0.0))

    def test_future_start_is_not_recent(self):
        boot = BootInfo(boot_id="boot-a", kernel_start=1_795_150_000.0)
        self.assertFalse(boot.start_is_recent(1_795_150_000.0 - 1))

    def test_boot_window_spans_kernel_start_to_graphical_finish(self):
        boot = BootInfo(boot_id="boot-a", kernel_start=1_795_150_000.0,
                        graphical=1_795_150_026.5)
        self.assertEqual(boot.boot_window(1_795_150_100.0),
                         (1_795_150_000.0, 1_795_150_026.5))

    def test_no_window_when_finish_precedes_start(self):
        synthetic = BootInfo(boot_id="boot-a", kernel_start=1_795_150_000.0,
                             graphical=1_795_100_000.0)
        self.assertIsNone(synthetic.boot_window(1_795_150_100.0))

    def test_no_window_for_an_old_or_missing_boot(self):
        boot = BootInfo(boot_id="boot-a", kernel_start=1_795_150_000.0,
                        graphical=1_795_150_026.5)
        self.assertIsNone(boot.boot_window(1_795_150_000.0 + 25 * 3600))
        self.assertIsNone(BootInfo(boot_id="boot-a").boot_window(1_795_150_100.0))

    def test_no_window_when_the_finish_is_not_after_the_start(self):
        boot = BootInfo(boot_id="boot-a", kernel_start=1_795_124_800.0,
                        graphical=1_795_124_800.0)
        self.assertIsNone(boot.boot_window(1_795_124_900.0))


class LegacyBootCacheTests(unittest.TestCase):
    def test_two_value_slowest_rows_from_an_old_cache_are_dropped(self):
        snapshot = snapshot_from_dict({"boots": [{
            "boot_id": "boot-a",
            "slowest": [["flatpak-portal.service", 1_795_871_046.0],
                        ["tailscaled.service", 10.0, 40.0]],
            "steps": [["systemd-hostnamed.service", 1.0, 2.0]],
        }]})
        self.assertEqual(snapshot.boots[0].slowest, [("tailscaled.service", 10.0, 40.0)])
        self.assertEqual(snapshot.boots[0].steps,
                         [("systemd-hostnamed.service", 1.0, 2.0)])

    def test_missing_rows_stay_empty(self):
        snapshot = snapshot_from_dict({"boots": [{"boot_id": "boot-a"}]})
        self.assertEqual((snapshot.boots[0].slowest, snapshot.boots[0].steps), ([], []))


class BootStartTests(unittest.TestCase):
    def test_earliest_stamp_is_the_boot_start(self):
        logs = [LogEntry(t=1_700_000_030.0, unit="a", priority=6, message="a"),
                LogEntry(t=1_700_000_010.0, unit="b", priority=6, message="b"),
                LogEntry(t=0.0, unit="c", priority=6, message="c")]
        self.assertEqual(boot_start(logs), 1_700_000_010.0)

    def test_an_unset_clock_stamp_is_not_the_boot_start(self):
        logs = [LogEntry(t=22.5, unit="kernel", priority=6, message="early"),
                LogEntry(t=1_700_000_010.0, unit="b", priority=6, message="b")]
        self.assertEqual(boot_start(logs), 1_700_000_010.0)

    def test_no_timed_record_means_no_boot_start(self):
        self.assertEqual(boot_start([]), 0.0)


@unittest.skipIf(format_count is None, "GTK widgets are unavailable")
class CountFormatTests(unittest.TestCase):
    def test_below_a_minute_keeps_one_decimal(self):
        self.assertEqual(format_count(23.5), "23.5 s")
        self.assertEqual(format_count(23.456), "23.5 s")

    def test_whole_seconds_drop_the_decimal(self):
        self.assertEqual(format_count(24.0), "24 s")

    def test_a_minute_and_above_has_no_decimal(self):
        self.assertEqual(format_count(81.6), "1 min 21 s")
        self.assertEqual(format_count(0.04), "0 s")


class HealthTests(unittest.TestCase):
    def test_failed_units_are_degraded(self):
        h = Health.derive("running", {"active": 10, "failed": 1}, 0, 0, 0.0, 11)
        self.assertEqual(h.level, "bad")
        self.assertEqual(h.units_failed, 1)

    def test_restarts_raise_warning(self):
        h = Health.derive("running", {"active": 10}, 3, 0, 0.0, 10)
        self.assertEqual(h.level, "warn")

    def test_clean_system_is_good(self):
        h = Health.derive("running", {"active": 10}, 0, 0, 0.0, 10)
        self.assertEqual(h.level, "good")
        self.assertEqual(h.label, "Healthy")
        self.assertEqual(h.reasons, [])

    def test_system_state_alone_is_a_warning_with_a_reason(self):
        h = Health.derive("degraded", {"active": 10}, 0, 0, 0.0, 10)
        self.assertEqual(h.level, "warn")
        self.assertEqual(h.label, "Needs a look")
        self.assertEqual(h.reasons, ["system state degraded"])

    def test_starting_state_without_failures_is_healthy(self):
        h = Health.derive("starting", {"active": 10}, 0, 0, 0.0, 10)
        self.assertEqual(h.level, "good")
        self.assertEqual(h.label, "Healthy")
        self.assertEqual(h.reasons, [])

    def test_starting_state_with_failures_is_still_degraded(self):
        h = Health.derive("starting", {"active": 9, "failed": 1}, 0, 0, 0.0, 10)
        self.assertEqual(h.level, "bad")
        self.assertEqual(h.label, "Degraded")
        self.assertEqual(h.reasons, ["1 failed unit"])

    def test_starting_state_keeps_restarts_as_a_reason_not_a_warning(self):
        h = Health.derive("starting", {"active": 10}, 2, 0, 0.0, 10)
        self.assertEqual(h.level, "good")
        self.assertEqual(h.label, "Healthy")
        self.assertEqual(h.reasons, ["2 restarts since boot"])

    def test_starting_state_with_a_low_error_rate_stays_healthy(self):
        h = Health.derive("starting", {"active": 10}, 0, 0, 0.5, 10)
        self.assertEqual(h.level, "good")
        self.assertEqual(h.reasons, ["error rate 0.5/min"])

    def test_starting_state_with_a_high_error_rate_is_degraded(self):
        h = Health.derive("starting", {"active": 10}, 0, 0, 1.2, 10)
        self.assertEqual(h.level, "bad")
        self.assertEqual(h.label, "Degraded")

    def test_failed_units_explain_degraded(self):
        h = Health.derive("running", {"active": 9, "failed": 1}, 0, 0, 0.0, 10)
        self.assertEqual(h.level, "bad")
        self.assertEqual(h.label, "Degraded")
        self.assertEqual(h.reasons, ["1 failed unit"])

    def test_system_state_names_the_failing_units(self):
        h = Health.derive("degraded", {"active": 9, "failed": 1}, 0, 0, 0.0, 10)
        h.failed_unit_names = ["sshd.service"]
        self.assertIn("system state degraded by sshd.service", h.reasons)

    def test_system_state_caps_the_unit_list(self):
        h = Health.derive("degraded", {"active": 10}, 0, 0, 0.0, 10)
        h.failed_unit_names = ["a.service", "b.service", "c.service", "d.service"]
        self.assertIn("system state degraded by a.service, b.service, c.service +1 more",
                      h.reasons)

    def test_errno_and_error_rate_explain_degraded(self):
        h = Health.derive("running", {"active": 10}, 0, 2, 1.5, 10)
        self.assertEqual(h.level, "bad")
        self.assertIn("2 units with errno", h.reasons)
        self.assertIn("error rate 1.5/min", h.reasons)

    def test_every_active_trigger_is_named(self):
        h = Health.derive("degraded", {"active": 8, "failed": 2}, 3, 1, 0.6, 11)
        self.assertEqual(h.level, "bad")
        self.assertEqual(len(h.reasons), 5)
        self.assertIn("system state degraded", h.reasons)
        self.assertIn("3 restarts since boot", h.reasons)

    def test_error_rate_over_one_is_degraded_not_a_warning(self):
        h = Health.derive("running", {"active": 10}, 0, 0, 1.2, 10)
        self.assertEqual(h.level, "bad")
        self.assertEqual(h.reasons, ["error rate 1.2/min"])

    def test_degraded_covers_warnings_and_bad_but_not_healthy_or_unknown(self):
        clean = Health.derive("running", {"active": 10}, 0, 0, 0.0, 10)
        warning = Health.derive("running", {"active": 10}, 1, 0, 0.0, 10)
        broken = Health.derive("running", {"active": 9, "failed": 1}, 0, 0, 0.0, 10)
        self.assertFalse(clean.degraded)
        self.assertTrue(warning.degraded)
        self.assertTrue(broken.degraded)
        self.assertFalse(Health().degraded)

    def test_copy_text_carries_level_state_and_every_reason(self):
        h = Health.derive("degraded", {"active": 8, "failed": 2}, 3, 1, 0.6, 11)
        h.failed_unit_names = ["sshd.service"]
        text = health_copy_text(Snapshot(health=h))
        self.assertIn("Health: Degraded", text)
        self.assertIn("System state: degraded", text)
        for reason in h.reasons:
            self.assertIn(reason, text)

    def test_copy_text_of_healthy_state_has_no_reasons(self):
        h = Health.derive("running", {"active": 10}, 0, 0, 0.0, 10)
        self.assertEqual(health_copy_text(Snapshot(health=h)),
                         "Health: Healthy\nSystem state: running")

    def test_copy_text_covers_every_failing_unit_with_full_detail(self):
        names = ["a.service", "b.service", "c.service", "d.service",
                 "e.service", "f.service"]
        h = Health.derive("running", {"active": 7, "failed": 6}, 0, 0, 0.0, 13)
        h.failed_unit_names = names
        units = [Unit(name=name, description="Desc " + name, active_state="failed",
                      status_errno=5 if index == 0 else 0)
                 for index, name in enumerate(names)]
        logs = [LogEntry(t=float(index), unit=name, priority=3,
                         message="error " + "x" * 200)
                for index, name in enumerate(names)]
        text = health_copy_text(Snapshot(health=h, units=units, logs=logs))
        for name in names:
            self.assertIn(name + ": Desc " + name + " · failed", text)
        self.assertIn("errno 5", text)
        self.assertIn("x" * 200, text)
        self.assertNotIn("...", text)


class EntryDetailTests(unittest.TestCase):
    @staticmethod
    def entry(**overrides):
        values = dict(t=1_700_000_000.123456, unit="demo.service", priority=3,
                      message="first line\nsecond line", identifier="demo",
                      boot_id="boot-a", cursor="c1", user_unit="",
                      fields={"_PID": "42", "SYSLOG_IDENTIFIER": "demo"})
        values.update(overrides)
        return LogEntry(**values)

    def test_level_and_tone_cover_every_priority_band(self):
        self.assertEqual((self.entry(priority=0).level, self.entry(priority=0).tone),
                         ("ERROR", "bad"))
        self.assertEqual((self.entry(priority=3).level, self.entry(priority=3).tone),
                         ("ERROR", "bad"))
        self.assertEqual((self.entry(priority=4).level, self.entry(priority=4).tone),
                         ("WARN", "warn"))
        self.assertEqual((self.entry(priority=6).level, self.entry(priority=6).tone),
                         ("INFO", "good"))

    def test_full_time_has_date_and_microseconds(self):
        self.assertEqual(format_full_time(0), "—")
        stamp = format_full_time(1_700_000_000.123456)
        self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}$")
        self.assertIn(".123456", stamp)

    def test_find_entry_resolves_identity_key(self):
        entry = self.entry()
        other = self.entry(cursor="c2", message="other")
        self.assertEqual(find_entry([entry, other], repr(entry_identity(entry))), entry)
        self.assertIsNone(find_entry([entry, other], repr(entry_identity(self.entry(cursor="x")))))

    def test_copy_text_carries_full_record(self):
        text = entry_copy_text(self.entry())
        self.assertIn("first line\nsecond line", text)
        self.assertIn("Level: ERROR", text)
        self.assertIn("Unit: demo.service", text)
        self.assertIn("Boot ID: boot-a", text)
        self.assertIn("Cursor: c1", text)
        self.assertIn("_PID: 42", text)
        self.assertIn("SYSLOG_IDENTIFIER: demo", text)
        self.assertRegex(text, r"Time: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}")

    def test_copy_text_skips_empty_optional_fields(self):
        text = entry_copy_text(self.entry(user_unit="", boot_id="", cursor="", fields={}))
        self.assertNotIn("User unit:", text)
        self.assertNotIn("Boot ID:", text)
        self.assertNotIn("Cursor:", text)


class RedactionTests(unittest.TestCase):
    def test_redact_text(self):
        text = "key tskey-abc123DEF456 and https://example.com/secret path"
        out = redact_text(text)
        self.assertNotIn("tskey-", out)
        self.assertNotIn("https://", out)
        self.assertIn("<redacted>", out)
        self.assertIn("<url-redacted>", out)

    @staticmethod
    def sample_snapshot():
        return snapshot_from_dict({
            "schema": "juno-snapshot-1", "mode": "demo", "boot_id": "real-boot",
            "identity": {"hostname": "x", "boot_id": "real-boot"},
            "logs": [{"t": 1, "unit": "u", "priority": 3,
                      "message": "tskey-abc https://example.org/x", "boot_id": "real-boot",
                      "cursor": "secret-cursor", "fields": {"machine_id": "m-1"}}],
            "boots": [{"boot_id": "real-boot"}],
        })

    def test_export_keeps_boot_id_by_default(self):
        data = self.sample_snapshot().to_dict()
        self.assertEqual(data["boot_id"], "real-boot")
        self.assertEqual(data["identity"]["boot_id"], "real-boot")
        self.assertEqual(data["boots"][0]["boot_id"], "real-boot")
        self.assertEqual(data["logs"][0]["boot_id"], "real-boot")
        self.assertEqual(data["logs"][0]["fields"]["machine_id"], "<redacted>")
        self.assertNotIn("https://", data["logs"][0]["message"])
        self.assertEqual(data["logs"][0]["cursor"], "<redacted>")

    def test_export_can_redact_boot_id(self):
        data = self.sample_snapshot().to_dict(choices=Redaction(boot_id=True))
        self.assertEqual(data["boot_id"], "<redacted>")
        self.assertEqual(data["identity"]["boot_id"], "<redacted>")
        self.assertEqual(data["boots"][0]["boot_id"], "<redacted>")
        self.assertEqual(data["logs"][0]["boot_id"], "<redacted>")

    def test_export_can_keep_urls_and_secrets(self):
        data = self.sample_snapshot().to_dict(
            choices=Redaction(secrets=False, urls=False))
        self.assertIn("tskey-", data["logs"][0]["message"])
        self.assertIn("https://", data["logs"][0]["message"])
        self.assertEqual(data["logs"][0]["cursor"], "secret-cursor")

    def test_export_does_not_carry_internal_member_references(self):
        snapshot = self.sample_snapshot()
        snapshot.patterns = [LogPattern(template="t", unit="u", count=1,
                                        member_keys=("('cursor', 'secret-cursor')",))]
        data = snapshot.to_dict()
        self.assertEqual(data["patterns"][0]["member_keys"], [])
        self.assertNotIn("secret-cursor", str(data["patterns"]))

    def test_export_without_redaction_keeps_everything(self):
        data = self.sample_snapshot().to_dict(redact=False)
        self.assertEqual(data["logs"][0]["fields"]["machine_id"], "m-1")
        self.assertIn("https://", data["logs"][0]["message"])

    def test_desktop_match_fields_survive_roundtrip(self):
        app = AppFootprint(app_id="org.gnome.goa.desktop", name="Online Accounts",
                           source="desktop", exec_cmd="/usr/libexec/goa-daemon",
                           match_method="cmdline", scope="dbus-:1.1-goa@0.service")
        snapshot = Snapshot(apps=[app])
        data = snapshot.to_dict(redact=False)
        self.assertEqual(data["apps"][0]["source"], "desktop")
        self.assertEqual(data["apps"][0]["exec_cmd"], "/usr/libexec/goa-daemon")
        self.assertEqual(data["apps"][0]["match_method"], "cmdline")
        restored = snapshot_from_dict(data)
        self.assertEqual(restored.apps[0], app)
        self.assertEqual(snapshot_from_dict({"apps": [{"app_id": "old.App"}]}).apps[0].source,
                         "flatpak")


if __name__ == "__main__":
    unittest.main()
