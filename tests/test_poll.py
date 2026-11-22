"""Cadence rules: short after action, longer when idle, stopped when hidden."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.poll import PollScheduler  # noqa: E402


class PollTests(unittest.TestCase):
    def test_hidden_window_does_not_poll(self):
        poll = PollScheduler()
        self.assertFalse(poll.running)
        poll.set_mapped(True)
        self.assertTrue(poll.running)
        self.assertEqual(poll.interval, poll.short)
        poll.set_mapped(False)
        self.assertFalse(poll.running)

    def test_pause_stops_timer_and_resume_starts_short(self):
        poll = PollScheduler()
        poll.set_mapped(True)
        poll.set_paused(True)
        self.assertFalse(poll.running)
        poll.interval = poll.long
        poll.set_paused(False)
        self.assertTrue(poll.running)
        self.assertEqual(poll.interval, poll.short)

    def test_idle_refreshes_lengthen_then_reset_on_change(self):
        poll = PollScheduler(idle_after=2)
        poll.set_mapped(True)
        poll.note_activity()
        poll.record(False)
        self.assertEqual(poll.interval, poll.base)
        poll.record(False)
        self.assertEqual(poll.interval, poll.long)
        self.assertEqual(poll.idle, 2)
        poll.record(True)
        self.assertEqual(poll.interval, poll.base)
        self.assertEqual(poll.idle, 0)

    def test_activity_resets_idle_counter(self):
        poll = PollScheduler(idle_after=1)
        poll.set_mapped(True)
        poll.record(False)
        self.assertEqual(poll.interval, poll.long)
        poll.note_activity()
        self.assertEqual(poll.interval, poll.short)
        self.assertEqual(poll.idle, 0)


if __name__ == "__main__":
    unittest.main()
