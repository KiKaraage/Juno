"""Log record details: registered facts and the captured fields left over."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.model import LogEntry  # noqa: E402

try:
    from juno.pages.log_timeline import captured_fields, summary_facts
except (ImportError, ValueError):
    captured_fields = summary_facts = None


@unittest.skipIf(summary_facts is None, "GTK widgets are unavailable")
class SummaryFactsTests(unittest.TestCase):
    def test_journal_record_registers_pid_and_seqnums(self):
        entry = LogEntry(t=100.0, unit="audit", priority=4, message="m",
                         identifier="audit", boot_id="boot-a", cursor="cur",
                         fields={"MESSAGE": "m", "_PID": "1", "__SEQNUM": "7",
                                 "__SEQNUM_ID": "aa93"})
        rows = dict(summary_facts(entry))
        self.assertEqual(rows["PID"], "1")
        self.assertEqual(rows["Sequence Number"], "7")
        self.assertEqual(rows["Sequence Number ID"], "aa93")
        self.assertEqual(list(rows), ["Time", "Level", "Unit", "User unit",
                                      "Identifier", "PID", "Boot ID", "Cursor",
                                      "Sequence Number", "Sequence Number ID"])

    def test_uncaptured_registered_fields_get_no_row(self):
        entry = LogEntry(t=100.0, unit="tag", priority=6, message="m",
                         fields={"SOURCE_FILE": "messages"})
        rows = dict(summary_facts(entry))
        self.assertNotIn("PID", rows)
        self.assertNotIn("Sequence Number", rows)
        self.assertNotIn("Sequence Number ID", rows)
        self.assertIn("Time", rows)


@unittest.skipIf(captured_fields is None, "GTK widgets are unavailable")
class CapturedFieldsTests(unittest.TestCase):
    def test_repeated_registered_fields_are_dropped(self):
        entry = LogEntry(t=100.0, unit="audit", priority=4, message="m",
                         identifier="audit", boot_id="b", cursor="c",
                         fields={"MESSAGE": "m", "PRIORITY": "4", "_PID": "1",
                                 "_COMM": "systemd", "__SEQNUM": "7",
                                 "__SEQNUM_ID": "aa93", "_BOOT_ID": "b",
                                 "__CURSOR": "c", "SYSLOG_IDENTIFIER": "audit"})
        self.assertEqual(captured_fields(entry),
                         [("_COMM", "systemd"), ("MESSAGE", "m"),
                          ("PRIORITY", "4")])


if __name__ == "__main__":
    unittest.main()
