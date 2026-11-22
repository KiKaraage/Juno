"""The incremental derived views must equal a full rebuild on the same logs."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.derive import (DerivedViews, build_connectivity, build_patterns,  # noqa: E402
                         build_security, build_timeline)
from juno.model import LogEntry, merge_logs  # noqa: E402


def entry(index: int, *, unit: str = "unit.service", message: str = "") -> LogEntry:
    text = message or ("Started service %d on /tmp/juno-%d" % (index, index))
    return LogEntry(
        t=float(index), unit=unit, priority=3 if index % 4 == 0 else 6,
        message=text, identifier=unit, boot_id="boot-a", cursor="cursor-%d" % index,
        fields={"JOB_TYPE": "start"} if index % 3 == 0 else {},
    )


SPECIAL = [
    entry(100, message="SSID JunoNet and wifi associate"),
    entry(101, message="fallback dns server 192.0.2.1"),
    entry(102, message="tailscale down, derp relay error"),
    entry(103, message="chrony system clock synchronized, rate limit"),
    entry(104, message="avc denied for sshd"),
    entry(105, message="failed password for root"),
    entry(106, message="sudo: session opened"),
    entry(107, message="nftables firewall reload"),
    entry(108, message="out of memory: killed process 42"),
]


def assert_views_equal(test: unittest.TestCase, views: DerivedViews, logs: list[LogEntry]) -> None:
    test.assertEqual(views.patterns, build_patterns(logs))
    test.assertEqual(views.timeline, build_timeline(logs))
    test.assertEqual(views.connectivity, build_connectivity(logs))
    test.assertEqual(views.security, build_security(logs))


class DerivedViewTests(unittest.TestCase):
    def test_single_full_update_matches_builders(self):
        logs = [entry(i) for i in range(30, 0, -1)] + SPECIAL
        views = DerivedViews()
        self.assertTrue(views.update(logs))
        assert_views_equal(self, views, logs)
        self.assertEqual(views.rebuilds, 1)

    def test_folded_batches_match_full_rebuild(self):
        views = DerivedViews()
        first = [entry(i) for i in range(20, 10, -1)]
        views.update(first)
        assert_views_equal(self, views, first)
        second = merge_logs(first, [entry(i) for i in range(11, 40)] + SPECIAL)
        self.assertTrue(views.update(second))
        assert_views_equal(self, views, second)
        self.assertEqual(views.folds, 1)

    def test_eviction_matches_full_rebuild(self):
        logs = [entry(i) for i in range(60, 0, -1)] + SPECIAL
        views = DerivedViews()
        views.update(logs)
        evicted = merge_logs(logs, [], max_entries=25)
        self.assertTrue(views.update(evicted))
        assert_views_equal(self, views, evicted)
        self.assertEqual(views.folds, 1)

    def test_no_change_does_no_derivation_work(self):
        logs = [entry(i) for i in range(10, 0, -1)] + SPECIAL
        views = DerivedViews()
        views.update(logs)
        patterns = views.patterns
        timeline = views.timeline
        conn = views.connectivity
        security = views.security
        self.assertFalse(views.update(list(logs)))
        self.assertIs(views.patterns, patterns)
        self.assertIs(views.timeline, timeline)
        self.assertIs(views.connectivity, conn)
        self.assertIs(views.security, security)
        self.assertEqual(views.folds, 0)

    def test_reset_forces_a_full_rebuild(self):
        logs = [entry(i) for i in range(8, 0, -1)]
        views = DerivedViews()
        views.update(logs[:4])
        views.update(logs)
        self.assertEqual(views.folds, 1)
        views.reset()
        views.update(logs[4:])
        assert_views_equal(self, views, logs[4:])
        self.assertEqual(views.rebuilds, 1)

    def test_duplicate_identities_are_folded_once(self):
        canonical = merge_logs([], [entry(1), entry(1), entry(2)])
        views = DerivedViews()
        views.update(canonical)
        assert_views_equal(self, views, canonical)


if __name__ == "__main__":
    unittest.main()
