"""Empty states distinguish busy, unavailable and out-of-range."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.model import (AppFootprint, Health, HardwareGroup, HardwareScope,  # noqa: E402
                        Identity, LogEntry, LogPattern, Snapshot, SourceStatus,
                        TimelineEvent, Unit)
from juno.states import (HeaderAction, cap_note, classification_method_label,  # noqa: E402
                         empty_text, event_repeat_label, hardware_class,
                         hardware_device_label, hardware_scope_line,
                         hardware_scope_note, header_subtitle, health_progress_tone,
                         log_unavailable, match_method_label, pattern_caption,
                         pattern_metric_line, redaction_note, severity_label,
                         severity_tone, widen_step)


class StateTests(unittest.TestCase):
    def test_classification_method_names_the_evidence(self):
        self.assertEqual(classification_method_label("field"), "Captured field")
        self.assertEqual(classification_method_label("heuristic"), "Message text")
        self.assertEqual(classification_method_label(""), "Not recorded")

    def test_busy_takes_precedence(self):
        text = empty_text("entries", unavailable=True, busy=True)
        self.assertIn("Refreshing", text)
        self.assertNotIn("unavailable", text)

    def test_unavailable_differs_from_empty_range(self):
        unavailable = empty_text("entries", unavailable=True)
        out_of_range = empty_text("entries")
        self.assertIn("unavailable", unavailable)
        self.assertIn("range", out_of_range)
        self.assertNotEqual(unavailable, out_of_range)

    def test_every_kind_has_a_message(self):
        for kind in ("entries", "patterns", "timeline", "list", "unknown"):
            self.assertTrue(empty_text(kind))
            self.assertTrue(empty_text(kind, unavailable=True))

    def test_hardware_empty_text_names_the_scope(self):
        self.assertIn("boot journal", empty_text("hardware", source="boot"))
        self.assertIn("read window", empty_text("hardware", source="window"))
        self.assertIn("bundled sample", empty_text("hardware", source="demo"))
        self.assertIn("No log source", empty_text("hardware", unavailable=True))

    def test_a_demo_snapshot_names_the_bundled_sample(self):
        snapshot = Snapshot(mode="demo")
        self.assertEqual(hardware_scope_line(snapshot),
                         "0 devices · 0 events · 0 errors in the bundled sample")

    def test_hardware_labels_use_proper_case_and_types(self):
        self.assertEqual(hardware_device_label("usb"), "USB")
        self.assertEqual(hardware_device_label("acpi"), "ACPI")
        self.assertEqual(hardware_device_label("bluetooth"), "Bluetooth")
        self.assertEqual(hardware_device_label("iwlwifi"), "WiFi")
        self.assertEqual(hardware_device_label("wlp3s0"), "WiFi")
        self.assertEqual(hardware_device_label("enp0s25"), "Ethernet")
        self.assertEqual(hardware_device_label("i915"), "Display")
        self.assertEqual(hardware_device_label("vendor-driver"), "vendor-driver")

    def test_wireless_drivers_and_interfaces_share_one_type(self):
        self.assertEqual(hardware_class("iwlwifi"), "wifi")
        self.assertEqual(hardware_class("wlp3s0"), "wifi")
        self.assertEqual(hardware_class("ath10k"), "wifi")
        self.assertEqual(hardware_class("eth0"), "ethernet")

    def test_hardware_scope_counts_even_when_the_table_is_empty(self):
        snapshot = Snapshot(boot_id="boot-a",
                            hardware_scope=HardwareScope(source="boot",
                                                         boot_id="boot-a"))
        self.assertEqual(hardware_scope_line(snapshot),
                         "0 devices · 0 events · 0 errors in this boot")

    def test_hardware_scope_names_another_boot_as_selected(self):
        snapshot = Snapshot(boot_id="boot-a",
                            hardware_scope=HardwareScope(source="boot",
                                                         boot_id="boot-b"))
        self.assertIn("the selected boot", hardware_scope_line(snapshot))

    def test_hardware_scope_note_states_the_read_and_its_corrections(self):
        snapshot = Snapshot(hardware_scope=HardwareScope(
            source="boot", boot_id="boot-a", records=1200, corrected=3,
            first=1_795_938_582.0, last=1_795_939_000.0, complete=False))
        note = hardware_scope_note(snapshot)
        self.assertIn("Boot journal · 1200 records", note)
        self.assertIn("sampled", note)
        self.assertIn("3 clock-stepped times", note)

    def test_window_fallback_note_names_why(self):
        snapshot = Snapshot(hardware_scope=HardwareScope(
            source="window", records=800, detail="permission denied"))
        self.assertIn("Log read window · 800 records", hardware_scope_note(snapshot))
        self.assertIn("permission denied", hardware_scope_note(snapshot))

    def test_redaction_note_states_defaults_and_choice(self):
        note = redaction_note()
        self.assertIn("best-effort", note)
        self.assertIn("machine IDs", note)
        self.assertIn("Boot IDs are kept", note)

    def test_cap_note_is_silent_when_nothing_is_hidden(self):
        self.assertEqual(cap_note(24, 24), "")
        self.assertEqual(cap_note(3, 2), "")

    def test_cap_note_reports_bounded_list_honestly(self):
        self.assertEqual(cap_note(24, 900), "Showing 24 of 900 entries")
        self.assertEqual(cap_note(8, 12, "patterns"), "Showing 8 of 12 patterns")

    def test_widen_step_grows_but_never_passes_the_total(self):
        self.assertEqual(widen_step(32, 646), 128)
        self.assertEqual(widen_step(128, 646), 512)
        self.assertEqual(widen_step(512, 646), 646)
        self.assertEqual(widen_step(32, 32), 32)
        self.assertEqual(widen_step(0, 6, factor=2), 2)

    def test_widen_step_accepts_a_custom_factor(self):
        self.assertEqual(widen_step(24, 60, factor=2), 48)
        self.assertEqual(widen_step(24, 30, factor=2), 30)

    def test_pattern_caption_counts_only_visible_data(self):
        self.assertEqual(pattern_caption(8, 961, 412),
                         "8 groups · 961 occurrences · top group 412×")
        self.assertEqual(pattern_caption(0, 961, 0), "")

    def test_pattern_metric_line_shows_reports_and_only_real_errors(self):
        self.assertEqual(pattern_metric_line(200, 13), "200 reports, 13 errors")
        self.assertEqual(pattern_metric_line(20, 0), "20 reports")
        self.assertEqual(pattern_metric_line(20, 1), "20 reports, 1 error")
        self.assertEqual(pattern_metric_line(1, 1), "1 report, 1 error")
        self.assertEqual(pattern_metric_line(0, 0), "0 reports")

    def test_pattern_metric_line_names_the_span_when_one_is_known(self):
        self.assertEqual(pattern_metric_line(62, 0, 100.0, 220.0),
                         "62 reports in 2 min")
        self.assertEqual(pattern_metric_line(3, 1, 100.0, 100.5),
                         "3 reports in 500 ms, 1 error")

    def test_event_repeat_label_reports_the_interval(self):
        self.assertEqual(event_repeat_label(1, 10.0, 10.0), "")
        label = event_repeat_label(62, 0.0, 61 * 16.0)
        self.assertTrue(label.startswith("62× · every 16 s · since "))

    def test_severity_words_and_tones_stay_in_step(self):
        self.assertEqual(severity_label("fail"), "Fail")
        self.assertEqual(severity_label("warn"), "Warn")
        self.assertEqual(severity_label(""), "Info")
        self.assertEqual(severity_tone("fail"), "bad")
        self.assertEqual(severity_tone("warn"), "warn")
        self.assertEqual(severity_tone("info"), "good")

    def test_health_tone_stays_inside_runtime_44(self):
        valid = {"accent", "good", "neutral", "danger", "chart"}
        for level in ("good", "warn", "bad", "unknown", ""):
            self.assertIn(health_progress_tone(level), valid)
        self.assertEqual(health_progress_tone("good"), "good")
        self.assertEqual(health_progress_tone("warn"), "accent")
        self.assertEqual(health_progress_tone("bad"), "danger")
        self.assertEqual(health_progress_tone("unknown"), "neutral")

    @staticmethod
    def header_snapshot():
        return Snapshot(
            mode="live", identity=Identity(hostname="host-a"),
            health=Health(level="bad", label="Degraded"),
            units=[Unit(name="a.service", active_state="failed", n_restarts=3,
                        flapping=True)],
            logs=[LogEntry(t=1, unit="u", priority=3, message="m")],
            patterns=[LogPattern(template="t", unit="u", count=3, errors=1)],
            timeline=[TimelineEvent(t=1, kind="unit", label="x")],
            apps=[AppFootprint(app_id="flatpak.App", source="flatpak", running=True),
                  AppFootprint(app_id="desk.desktop", source="desktop", scope="a.scope")],
            sources=[SourceStatus("journalctl", True, "live")],
        )

    def test_header_subtitles_come_from_the_snapshot(self):
        snap = self.header_snapshot()
        self.assertEqual(header_subtitle("overview", snap),
                         "host-a · Degraded · Live")
        self.assertIn("1 units · 1 failing · 1 flapping", header_subtitle("units", snap))
        self.assertIn("1 entries · 1 events", header_subtitle("logs-timeline", snap))
        self.assertEqual(header_subtitle("logs", snap), "1 groups · 3 occurrences · 1 entries")
        self.assertEqual(header_subtitle("events", snap),
                         "1 events · 0 recurring · 0 failures")
        self.assertEqual(header_subtitle("apps", snap),
                         "1 flatpak apps · 1 matched desktop apps · 1 running")
        self.assertEqual(header_subtitle("sources", snap), "Live · 1 of 1 providers available")
        self.assertEqual(header_subtitle("unknown", snap), "")

    def test_header_subtitle_is_not_cached_in_the_widget(self):
        snap = self.header_snapshot()
        before = header_subtitle("overview", snap)
        snap.mode = "demo"
        snap.health.label = "Healthy"
        self.assertNotEqual(header_subtitle("overview", snap), before)
        self.assertIn("Healthy · Demo", header_subtitle("overview", snap))

    def test_header_action_carries_its_label_icon_and_callback(self):
        calls = []
        action = HeaderAction("Refresh", "refresh-cw", lambda: calls.append(1),
                              enabled=False, tooltip="Reload")
        self.assertEqual((action.label, action.icon, action.tooltip),
                         ("Refresh", "refresh-cw", "Reload"))
        self.assertFalse(action.enabled)
        action.callback()
        self.assertEqual(calls, [1])

    def test_match_method_is_labelled_honestly(self):
        self.assertEqual(match_method_label("scope", "desktop"), "systemd scope")
        self.assertEqual(match_method_label("cmdline", "desktop"), "process cmdline")
        self.assertEqual(match_method_label("ambiguous", "desktop"),
                         "ambiguous, not linked")
        self.assertEqual(match_method_label("", "desktop"), "Not matched")
        self.assertEqual(match_method_label("", "flatpak"), "Flatpak scope")
        self.assertEqual(match_method_label("cmdline", "flatpak"), "Flatpak scope")

    def test_log_unavailable_needs_a_log_provider(self):
        self.assertFalse(log_unavailable(Snapshot()))
        self.assertFalse(log_unavailable(Snapshot(sources=[
            SourceStatus("journalctl", True, "live")])))
        self.assertTrue(log_unavailable(Snapshot(sources=[
            SourceStatus("journalctl", False, "unavailable")])))
        self.assertFalse(log_unavailable(Snapshot(sources=[
            SourceStatus("cgroupfs", False, "unavailable")])))


if __name__ == "__main__":
    unittest.main()
