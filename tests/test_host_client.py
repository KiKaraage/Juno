"""The helper path is recorded honestly without mutating the source snapshot."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from juno.host_client import with_helper_status  # noqa: E402
from juno.model import Snapshot, SourceStatus  # noqa: E402


class HostClientTests(unittest.TestCase):
    def test_success_adds_one_live_status(self):
        original = Snapshot(mode="live", sources=[
            SourceStatus("journalctl", True, "live", "752 records")])
        result = with_helper_status(original, ok=True, detail="")
        self.assertEqual(len(original.sources), 1)
        self.assertEqual(len(result.sources), 2)
        helper = result.sources[-1]
        self.assertEqual(helper.name, "host helper")
        self.assertTrue(helper.ok)
        self.assertEqual(helper.mode, "live")
        self.assertIn("session bus", helper.detail)

    def test_failure_keeps_snapshot_fields_and_reports_unavailable(self):
        original = Snapshot(mode="demo", boot_id="boot-1", sources=[])
        result = with_helper_status(original, ok=False, detail="Refused")
        self.assertEqual(result.mode, "demo")
        self.assertEqual(result.boot_id, "boot-1")
        self.assertFalse(result.sources[-1].ok)
        self.assertEqual(result.sources[-1].mode, "unavailable")
        self.assertEqual(result.sources[-1].detail, "Refused")


if __name__ == "__main__":
    unittest.main()
