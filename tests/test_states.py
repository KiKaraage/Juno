"""Empty states distinguish busy, unavailable and out-of-range."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.model import Snapshot, SourceStatus  # noqa: E402
from juno.states import (cap_note, empty_text, health_progress_tone,  # noqa: E402
                         log_unavailable, match_method_label, pattern_caption,
                         redaction_note)


class StateTests(unittest.TestCase):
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

    def test_pattern_caption_counts_only_visible_data(self):
        self.assertEqual(pattern_caption(8, 961, 412),
                         "8 groups · 961 occurrences · top group 412×")
        self.assertEqual(pattern_caption(0, 961, 0), "")

    def test_health_tone_stays_inside_runtime_44(self):
        valid = {"accent", "good", "neutral", "danger", "chart"}
        for level in ("good", "warn", "bad", "unknown", ""):
            self.assertIn(health_progress_tone(level), valid)
        self.assertEqual(health_progress_tone("good"), "good")
        self.assertEqual(health_progress_tone("warn"), "accent")
        self.assertEqual(health_progress_tone("bad"), "danger")
        self.assertEqual(health_progress_tone("unknown"), "neutral")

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
