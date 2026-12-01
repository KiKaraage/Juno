"""The last-good cache keeps real data when no source can be read."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from juno import snapshot_cache  # noqa: E402
from juno.model import (AppFootprint, BootInfo, Connectivity, HardwareGroup, HardwareScope,  # noqa: E402
                        Health, LogEntry, LogPattern, NetworkInfo, SecurityEvent,
                        Snapshot, SourceStatus, TimelineEvent,
                        empty_snapshot, snapshot_from_dict)


def sample(mode: str = "live") -> Snapshot:
    return Snapshot(
        taken=120.0, mode=mode, boot_id="boot-1", cursor="cursor-1",
        sources=[SourceStatus("journalctl", True, "live", "12 records", 12,
                              sampled_at=110.0)],
        logs=[LogEntry(t=110.0, unit="ssh.service", priority=3,
                       message="line one", cursor="c1")],
    )


class SnapshotCacheTests(unittest.TestCase):
    def test_save_and_load_keep_the_full_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "nested" / "last-good.json"
            self.assertTrue(snapshot_cache.save(sample(), path))
            loaded = snapshot_cache.load(path)
            self.assertEqual(loaded.mode, "live")
            self.assertEqual(loaded.boot_id, "boot-1")
            self.assertEqual(loaded.cursor, "cursor-1")
            self.assertEqual(loaded.logs[0].message, "line one")
            self.assertEqual(loaded.sources[0].sampled_at, 110.0)
            self.assertEqual([p.name for p in path.parent.iterdir()], ["last-good.json"])

    def test_hardware_scope_survives_the_cache(self):
        scope = HardwareScope(source="boot", boot_id="boot-1", records=900,
                              corrected=2, first=100.0, last=200.0, complete=True,
                              detail="900 records")
        snap = sample()
        snap.hardware_scope = scope
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "last-good.json"
            self.assertTrue(snapshot_cache.save(snap, path))
            loaded = snapshot_cache.load(path)
            self.assertEqual(loaded.hardware_scope, scope)

    def test_save_rejects_snapshots_without_usable_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "last-good.json"
            for mode in ("demo", "cached", "unavailable"):
                self.assertFalse(snapshot_cache.save(sample(mode), path))
            self.assertFalse(snapshot_cache.save(Snapshot(mode="live"), path))
            self.assertFalse(path.exists())

    def test_load_ignores_missing_corrupt_and_unusable_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "last-good.json"
            self.assertIsNone(snapshot_cache.load(path))
            path.write_text("{")
            self.assertIsNone(snapshot_cache.load(path))
            path.write_text('{"schema": "juno-other", "mode": "live"}')
            self.assertIsNone(snapshot_cache.load(path))
            path.write_text(json.dumps(sample("demo").to_dict(redact=False)))
            self.assertIsNone(snapshot_cache.load(path))

    def test_mark_cached_keeps_sample_age_and_adds_new_statuses(self):
        original = sample()
        result = Snapshot(mode="unavailable", sources=[
            SourceStatus("host helper", False, "unavailable", "Refused")])
        cached = snapshot_cache.mark_cached(original, result=result)
        self.assertEqual(cached.mode, "cached")
        self.assertTrue(cached.sources[0].cached)
        self.assertIn("last good sample", cached.sources[0].detail)
        self.assertEqual(cached.sources[0].sampled_at, 110.0)
        self.assertEqual(cached.sources[1].name, "host helper")
        self.assertFalse(cached.sources[1].ok)
        self.assertFalse(original.sources[0].cached)

    def test_resolve_prefers_the_fresh_result_then_the_last_good_snapshot(self):
        good = sample()
        failed = Snapshot(mode="unavailable", sources=[
            SourceStatus("host helper", False, "unavailable", "Refused")])
        self.assertIs(snapshot_cache.resolve(good, good), good)
        cached = snapshot_cache.resolve(failed, good)
        self.assertEqual(cached.mode, "cached")
        self.assertEqual(cached.logs[0].message, "line one")
        self.assertEqual(cached.sources[-1].name, "host helper")
        self.assertIs(snapshot_cache.resolve(failed, None), failed)

    def test_decoded_snapshot_keeps_cached_statuses(self):
        cached = snapshot_cache.mark_cached(sample())
        restored = snapshot_from_dict(json.loads(
            json.dumps(cached.to_dict(redact=False))))
        self.assertEqual(restored.mode, "cached")
        self.assertTrue(restored.sources[0].cached)

    def test_resolve_keeps_all_places_on_partial_refresh_in_one_boot(self):
        good = sample()
        good.boot_id = "boot-1"
        good.logs = [
            LogEntry(t=110.0, unit="ssh.service", priority=3, message="line one", cursor="c1", boot_id="boot-1"),
        ]
        good.patterns = [LogPattern(template="t", unit="ssh.service", count=1, sample="line one")]
        good.timeline = [TimelineEvent(t=110.0, kind="unit", label="ssh")]
        good.security = [SecurityEvent(t=110.0, kind="avc", label="denied")]
        good.hardware = [HardwareGroup(device="wlp3s0", count=1)]
        good.hardware_scope = HardwareScope(source="boot", boot_id="boot-1", records=1, detail="boot 1")
        good.apps = [AppFootprint(app_id="org.test.App")]
        good.cursor = "c1"
        bad = Snapshot(
            taken=121.0, mode="live", boot_id="boot-1",
            sources=[SourceStatus("journalctl", True, "live", "ok", 1, sampled_at=121.0)],
        )
        merged = snapshot_cache.resolve(bad, good)
        self.assertEqual(len(merged.logs), 1)
        self.assertEqual(len(merged.patterns), 1)
        self.assertEqual(len(merged.timeline), 1)
        self.assertEqual(len(merged.security), 1)
        self.assertEqual(len(merged.hardware), 1)
        self.assertEqual(merged.hardware_scope.boot_id, "boot-1")
        self.assertEqual(len(merged.apps), 1)
        self.assertEqual(merged.cursor, "c1")

    def test_resolve_does_not_carry_old_logs_across_boots(self):
        good = Snapshot(
            boot_id="boot-1", cursor="c1",
            logs=[LogEntry(t=110.0, unit="a.service", priority=6, message="old", boot_id="boot-1")],
            sources=[SourceStatus("journalctl", True, "live", "ok", 1)],
        )
        newer = Snapshot(
            taken=121.0, mode="live", boot_id="boot-2",
            logs=[LogEntry(t=121.0, unit="a.service", priority=6, message="new", boot_id="boot-2")],
            sources=[SourceStatus("journalctl", True, "live", "ok", 1)],
        )
        merged = snapshot_cache.resolve(newer, good)
        self.assertEqual([entry.message for entry in merged.logs], ["new"])

    def test_resolve_keeps_boot_health_and_connectivity_on_partial_refresh(self):
        good = sample()
        good.health = Health(system_state="running", units_total=10,
                             units_active=9, units_failed=0, level="good",
                             label="Healthy")
        good.boots = [BootInfo(boot_id="boot-1", kernel_start=100.0,
                              graphical=110.0, finish_monotonic=10_000_000.0)]
        good.connectivity = Connectivity(ssid="Home", ntp="synchronized",
                                         available=True)
        good.network = NetworkInfo(ssid="Home", ntp="synchronized",
                                   dns=["1.1.1.1"])
        partial = Snapshot(
            taken=121.0, mode="live", boot_id="boot-1",
            sources=[SourceStatus("journalctl", True, "live", "ok", 1,
                                  sampled_at=121.0)],
            logs=[LogEntry(t=121.0, unit="a.service", priority=6,
                           message="hi", cursor="c2")],
        )
        merged = snapshot_cache.resolve(partial, good)
        self.assertEqual(merged.health.units_total, 10)
        self.assertEqual(merged.boots[0].graphical, 110.0)
        self.assertEqual(merged.connectivity.ssid, "Home")
        self.assertEqual(merged.network.dns, ["1.1.1.1"])
        self.assertEqual(merged.mode, "partial")
        newer = Snapshot(
            taken=122.0, mode="live", boot_id="boot-1",
            health=Health(system_state="running", units_total=11,
                          units_active=10, level="good", label="Healthy"),
            boots=[BootInfo(boot_id="boot-1", kernel_start=100.0,
                           graphical=112.0)],
            connectivity=Connectivity(ssid="Office", available=True),
            network=NetworkInfo(ssid="Office"),
            sources=[SourceStatus("journalctl", True, "live", "ok", 1,
                                  sampled_at=122.0)],
        )
        fresh = snapshot_cache.resolve(newer, good)
        self.assertEqual(fresh.health.units_total, 11)
        self.assertEqual(fresh.boots[0].graphical, 112.0)
        self.assertEqual(fresh.connectivity.ssid, "Office")

    def test_empty_snapshot_is_unavailable(self):
        empty = empty_snapshot()
        self.assertEqual(empty.mode, "unavailable")
        self.assertFalse(empty.source_ok)
        self.assertGreater(empty.taken, 0)


if __name__ == "__main__":
    unittest.main()
