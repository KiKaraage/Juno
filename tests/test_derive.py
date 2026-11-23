"""The incremental derived views must equal a full rebuild on the same logs."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.derive import (DerivedViews, LIFECYCLE_BUCKETS, build_connectivity,  # noqa: E402
                         build_patterns, build_security, build_timeline,
                         classify_units, extract_after, lifecycle_bucket,
                         started_in_boot, template_of)
from juno.model import AppFootprint, BootInfo, LogEntry, Unit, merge_logs  # noqa: E402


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


class LifecycleTests(unittest.TestCase):
    def test_active_state_goes_to_active(self):
        unit = Unit("a.service", active_state="active", load_state="loaded",
                    enabled="enabled")
        self.assertEqual(lifecycle_bucket(unit), "active")

    def test_other_states_go_to_not_active(self):
        unit = Unit("b.service", active_state="inactive", load_state="loaded",
                    enabled="enabled")
        self.assertEqual(lifecycle_bucket(unit), "not-active")

    def test_masked_not_found_and_disabled_go_to_inactive(self):
        cases = (
            Unit("m.service", load_state="masked", active_state="inactive"),
            Unit("n.service", load_state="not-found", active_state="not-found"),
            Unit("d.service", active_state="inactive", enabled="disabled"),
            Unit("x.service", active_state="active", enabled="masked"),
        )
        for unit in cases:
            self.assertEqual(lifecycle_bucket(unit), "inactive", unit.name)

    def test_buckets_partition_the_input(self):
        units = [
            Unit("active.service", active_state="active", load_state="loaded"),
            Unit("inactive.service", active_state="inactive", load_state="loaded"),
            Unit("masked.service", active_state="inactive", load_state="masked"),
        ]
        grouped = classify_units(units)
        self.assertEqual(set(grouped), {key for key, _ in LIFECYCLE_BUCKETS})
        self.assertEqual([u.name for u in grouped["active"]], ["active.service"])
        self.assertEqual([u.name for u in grouped["not-active"]], ["inactive.service"])
        self.assertEqual([u.name for u in grouped["inactive"]], ["masked.service"])
        self.assertEqual(sum(len(v) for v in grouped.values()), len(units))


class BootScopeTests(unittest.TestCase):
    boots = [BootInfo("boot-a", kernel_start=100.0, graphical=150.0)]

    def test_only_starts_after_kernel_are_kept(self):
        apps = [
            AppFootprint("new", started=120.0),
            AppFootprint("old", started=90.0),
            AppFootprint("unknown", started=0.0),
        ]
        self.assertEqual([a.app_id for a in started_in_boot(apps, self.boots, "boot-a")],
                         ["new"])

    def test_other_boots_are_not_scoped(self):
        apps = [AppFootprint("new", started=120.0)]
        self.assertEqual(started_in_boot(apps, self.boots, "boot-b"), [])

    def test_missing_or_incomplete_boot_window_is_empty(self):
        apps = [AppFootprint("new", started=120.0)]
        self.assertEqual(started_in_boot(apps, [], "boot-a"), [])
        self.assertEqual(started_in_boot(apps, [BootInfo("boot-a")], "boot-a"), [])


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


class FullValueTests(unittest.TestCase):
    def test_template_keeps_long_messages_in_separate_groups(self):
        first = "Failed " + "a" * 200 + " on /tmp/x"
        second = "Failed " + "b" * 200 + " on /tmp/x"
        self.assertIn("a" * 200, template_of(first))
        patterns = build_patterns([
            LogEntry(t=1, unit="u", priority=6, message=first),
            LogEntry(t=2, unit="u", priority=6, message=second),
        ])
        self.assertEqual(len(patterns), 2)

    def test_timeline_detail_keeps_the_full_message(self):
        message = "Started " + "x" * 300
        events = build_timeline([LogEntry(t=1, unit="u", priority=6, message=message)])
        self.assertEqual(events[0].detail, message)

    def test_security_detail_keeps_the_full_message(self):
        message = "avc denied " + "y" * 300
        events = build_security([LogEntry(t=1, unit="u", priority=6, message=message)])
        self.assertEqual(events[0].detail, message)

    def test_extract_after_keeps_the_full_token(self):
        token = "z" * 120
        self.assertEqual(extract_after("SSID " + token, ("SSID",)), token)


if __name__ == "__main__":
    unittest.main()
