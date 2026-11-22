"""One collect in flight; rapid requests supersede, cancel makes results stale."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.refresh import RefreshGate  # noqa: E402


class RefreshGateTests(unittest.TestCase):
    def test_one_request_submitting_then_normal_completion(self):
        gate = RefreshGate()
        token = gate.request()
        self.assertIsNotNone(token)
        self.assertTrue(gate.is_current(token))
        current, fresh = gate.resolve(token)
        self.assertTrue(current)
        self.assertIsNone(fresh)
        self.assertFalse(gate.in_flight)

    def test_ten_rapid_requests_produce_one_fresh_collect(self):
        gate = RefreshGate()
        first = gate.request()
        superseded = [gate.request() for _ in range(9)]
        self.assertEqual(superseded, [None] * 9)
        self.assertTrue(gate.pending)
        current, fresh = gate.resolve(first)
        self.assertFalse(current)
        self.assertIsNotNone(fresh)
        self.assertFalse(gate.pending)
        current, fresh = gate.resolve(fresh)
        self.assertTrue(current)
        self.assertIsNone(fresh)

    def test_cancel_discards_in_flight_and_pending(self):
        gate = RefreshGate()
        token = gate.request()
        gate.request()
        gate.cancel()
        self.assertFalse(gate.in_flight)
        self.assertFalse(gate.pending)
        current, fresh = gate.resolve(token)
        self.assertFalse(current)
        self.assertIsNone(fresh)

    def test_stale_result_without_pending_does_not_resubmit(self):
        gate = RefreshGate()
        token = gate.request()
        gate.cancel()
        current, fresh = gate.resolve(token)
        self.assertFalse(current)
        self.assertIsNone(fresh)
        self.assertFalse(gate.in_flight)


if __name__ == "__main__":
    unittest.main()
