"""The host helper wire format is bounded and round-trips a real snapshot."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from juno import host_protocol as protocol  # noqa: E402
from juno.model import Health, LogEntry, NetworkInfo, Snapshot, SourceStatus  # noqa: E402


def sample() -> Snapshot:
    return Snapshot(
        taken=123.5, mode="partial", boot_id="boot-1", cursor="cursor-1",
        health=Health(level="warn", label="Needs a look", units_active=3),
        sources=[SourceStatus("journalctl", True, "live", "752 records", 752)],
        logs=[LogEntry(t=120.0, unit="ssh.service", message="line one",
                       priority=3, cursor="c1", fields={"_PID": "42"})],
        network=NetworkInfo(ssid="Home-5G", ethernet="Wired", dns=["1.1.1.1"]),
    )


class HostProtocolTests(unittest.TestCase):
    def test_round_trip_keeps_snapshot_fields(self):
        original = sample()
        restored = protocol.decode(protocol.encode(original))
        self.assertEqual(restored.mode, "partial")
        self.assertEqual(restored.boot_id, "boot-1")
        self.assertEqual(restored.cursor, "cursor-1")
        self.assertEqual(restored.health.level, "warn")
        self.assertEqual(len(restored.sources), 1)
        self.assertEqual(restored.sources[0].count, 752)
        self.assertEqual(len(restored.logs), 1)
        self.assertEqual(restored.logs[0].fields["_PID"], "42")
        self.assertEqual(restored.network.ssid, "Home-5G")
        self.assertEqual(restored.network.ethernet, "Wired")
        self.assertEqual(restored.network.dns, ["1.1.1.1"])

    def test_payload_is_bounded_on_encode(self):
        with mock.patch.object(protocol, "MAX_BYTES", 16):
            with self.assertRaises(ValueError):
                protocol.encode(sample())

    def test_payload_is_bounded_on_decode(self):
        with mock.patch.object(protocol, "MAX_BYTES", 16):
            with self.assertRaises(ValueError):
                protocol.decode('{"schema": "juno-snapshot-1"}')

    def test_unknown_schema_is_refused(self):
        with self.assertRaises(ValueError):
            protocol.decode('{"schema": "not-a-juno-sample"}')


if __name__ == "__main__":
    unittest.main()
