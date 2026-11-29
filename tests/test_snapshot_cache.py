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
from juno.model import (HardwareScope, LogEntry, Snapshot, SourceStatus,  # noqa: E402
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

    def test_empty_snapshot_is_unavailable(self):
        empty = empty_snapshot()
        self.assertEqual(empty.mode, "unavailable")
        self.assertFalse(empty.source_ok)
        self.assertGreater(empty.taken, 0)


if __name__ == "__main__":
    unittest.main()
