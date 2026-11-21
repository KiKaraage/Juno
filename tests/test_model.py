"""Model behaviour: cumulative counters, redaction, derived health."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.model import (CounterSample, Health, Snapshot, redact_text,  # noqa: E402
                        snapshot_from_dict)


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


class RedactionTests(unittest.TestCase):
    def test_redact_text(self):
        text = "key tskey-abc123DEF456 and https://example.com/secret path"
        out = redact_text(text)
        self.assertNotIn("tskey-", out)
        self.assertNotIn("https://", out)
        self.assertIn("<redacted>", out)
        self.assertIn("<url-redacted>", out)

    def test_export_removes_identifiers(self):
        data = snapshot_from_dict({
            "schema": "juno-snapshot-1", "mode": "demo", "boot_id": "real-boot",
            "identity": {"hostname": "x", "boot_id": "real-boot"},
            "logs": [{"t": 1, "unit": "u", "priority": 3,
                      "message": "tskey-abc https://example.org/x", "boot_id": "real-boot",
                      "cursor": "secret-cursor"}],
        }).to_dict()
        self.assertEqual(data["boot_id"], "<redacted>")
        self.assertEqual(data["identity"]["boot_id"], "<redacted>")
        self.assertNotIn("machine_id", data["identity"])
        self.assertNotIn("https://", data["logs"][0]["message"])
        self.assertEqual(data["logs"][0]["cursor"], "<redacted>")


if __name__ == "__main__":
    unittest.main()
