"""Composed query, boot discovery and client-side scoping."""
from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.derive import (BOOT_RANGE_LIMIT, boot_ranges, build_connectivity,  # noqa: E402
                         build_patterns, build_security, build_timeline,
                         scope_snapshot)
from juno.model import (BootRange, FieldPredicate, LogEntry, NetworkInfo, Query,  # noqa: E402
                        Snapshot, SourceStatus)
from juno.states import boot_range_label, query_window_label  # noqa: E402

NOW = 1_795_149_000.0


def entry(t: float, *, boot: str = "boot-a", message: str = "m",
          priority: int = 6, cursor: str = "") -> LogEntry:
    return LogEntry(t=t, unit="demo.service", priority=priority,
                    message=message, boot_id=boot, cursor=cursor)


class QueryTests(unittest.TestCase):
    def test_presets_resolve_fixed_bounds(self):
        self.assertEqual(Query.build(now=NOW).range, "all")
        self.assertEqual(Query.build(range="15m", now=NOW).since, NOW - 900)
        self.assertEqual(Query.build(range="1h", now=NOW).since, NOW - 3600)
        self.assertEqual(Query.build(range="3d", now=NOW).since, NOW - 3 * 86400)
        yesterday = Query.build(range="yesterday", now=NOW)
        self.assertLess(yesterday.since, NOW - 86400)
        self.assertGreater(yesterday.until, yesterday.since)

    def test_composition_keeps_text_filter_range_and_boot(self):
        query = Query.build(text="dns", filter="errors", range="1h", now=NOW,
                            boot_id="boot-a")
        self.assertEqual((query.text, query.filter, query.range, query.boot_id),
                         ("dns", "errors", "1h", "boot-a"))
        self.assertEqual(query.window().since, NOW - 3600)
        self.assertEqual(query.window().boot_id, "boot-a")

    def test_selected_boot_preset_uses_the_boot_window(self):
        boot = BootRange("boot-b", 100.0, 200.0, 5)
        query = Query.build(range="boot", boot_id="boot-b", boot=boot)
        self.assertEqual((query.since, query.until, query.boot_id),
                         (100.0, 200.0, "boot-b"))

    def test_selected_boot_without_preset_still_composes(self):
        query = Query.build(range="1h", now=NOW, boot_id="boot-b")
        self.assertEqual(query.window().since, NOW - 3600)
        self.assertEqual(query.window().boot_id, "boot-b")

    def test_boot_range_of_another_boot_does_not_set_bounds(self):
        query = Query.build(range="boot", boot_id="boot-a",
                            boot=BootRange("boot-b", 100.0, 200.0, 5))
        self.assertEqual((query.since, query.until), (0.0, 0.0))

    def test_custom_bounds_are_kept(self):
        query = Query.build(range="custom", since=12.0, until=34.0)
        self.assertEqual((query.since, query.until), (12.0, 34.0))

    def test_includes_applies_time_and_boot(self):
        query = Query(since=100.0, until=200.0, boot_id="boot-a")
        self.assertTrue(query.includes(entry(150.0)))
        self.assertFalse(query.includes(entry(99.0)))
        self.assertFalse(query.includes(entry(201.0)))
        self.assertFalse(query.includes(entry(150.0, boot="boot-b")))
        self.assertTrue(query.includes(entry(150.0, boot="")))

    def test_matches_is_free_text(self):
        self.assertTrue(Query(text="Fallback DNS").matches("Using fallback DNS server"))
        self.assertFalse(Query(text="Fallback DNS").matches("Network manager started"))
        self.assertTrue(Query().matches("anything"))

    def test_updates_preserve_other_fields(self):
        query = Query.build(text="x", filter="errors", range="1h", now=NOW,
                            boot_id="boot-b")
        self.assertEqual(query.with_text("y").text, "y")
        self.assertEqual(query.with_text("y").filter, "errors")
        self.assertEqual(query.with_filter("all").filter, "all")
        self.assertEqual(query.with_filter("all").boot_id, "boot-b")
        wide = query.with_range("3d", now=NOW)
        self.assertEqual(wide.since, NOW - 3 * 86400)
        self.assertEqual(wide.text, "x")
        self.assertEqual(wide.boot_id, "boot-b")
        self.assertEqual(query.with_boot("").boot_id, "")

    def test_clearing_boot_preset_returns_to_unscoped(self):
        query = Query.build(text="x", range="boot", boot_id="boot-b",
                            boot=BootRange("boot-b", 100.0, 200.0, 5))
        cleared = query.with_boot("")
        self.assertEqual((cleared.range, cleared.boot_id, cleared.since, cleared.until),
                         ("all", "", 0.0, 0.0))
        self.assertEqual(cleared.text, "x")

    def test_changing_boot_preset_resolves_new_bounds(self):
        query = Query.build(range="boot", boot_id="boot-a",
                            boot=BootRange("boot-a", 10.0, 20.0, 2))
        moved = query.with_boot("boot-b", boot=BootRange("boot-b", 30.0, 40.0, 3))
        self.assertEqual((moved.boot_id, moved.since, moved.until),
                         ("boot-b", 30.0, 40.0))

    def test_field_predicates_are_composed_into_one_query(self):
        query = (Query.build(text="dns", range="1h", now=NOW)
                 .with_predicate("unit", "network.service")
                 .with_predicate("template", "Using fallback DNS server <ip>"))
        self.assertEqual([p.field for p in query.predicates], ["unit", "template"])
        self.assertEqual(query.predicate("unit").value, "network.service")
        replaced = query.with_predicate("unit", "other.service")
        self.assertEqual([p.value for p in replaced.predicates],
                         ["other.service", "Using fallback DNS server <ip>"])

    def test_predicates_survive_range_and_boot_changes(self):
        query = Query().with_predicate("unit", "demo.service")
        self.assertEqual(query.with_range("1h", now=NOW).predicates, query.predicates)
        self.assertEqual(query.with_boot("boot-b").predicates, query.predicates)

    def test_clearing_predicates_keeps_text_filter_and_range(self):
        query = (Query.build(text="x", filter="errors", range="1h", now=NOW)
                 .with_predicate("unit", "demo.service"))
        cleared = query.clear_predicates()
        self.assertEqual(cleared.predicates, ())
        self.assertEqual((cleared.text, cleared.filter, cleared.range),
                         ("x", "errors", "1h"))

    def test_predicate_label_names_the_drill_down(self):
        query = Query(predicates=(FieldPredicate("template", "Failed to connect"),))
        self.assertEqual(query.predicate("template").label, "Template: Failed to connect")


class BootRangeTests(unittest.TestCase):
    def test_groups_by_boot_newest_first(self):
        logs = [entry(10.0, boot="a"), entry(20.0, boot="b"),
                entry(30.0, boot="a"), entry(15.0, boot="b")]
        ranges = boot_ranges(logs)
        self.assertEqual([boot.boot_id for boot in ranges], ["a", "b"])
        self.assertEqual((ranges[0].first, ranges[0].last, ranges[0].count),
                         (10.0, 30.0, 2))
        self.assertEqual((ranges[1].first, ranges[1].last, ranges[1].count),
                         (15.0, 20.0, 2))

    def test_skips_records_without_boot_or_time(self):
        self.assertEqual(boot_ranges([entry(10.0, boot=""),
                                      entry(0.0, boot="a")]), [])

    def test_caps_the_boot_menu(self):
        logs = [entry(float(i), boot="b%d" % i)
                for i in range(BOOT_RANGE_LIMIT + 4)]
        self.assertEqual(len(boot_ranges(logs)), BOOT_RANGE_LIMIT)
        self.assertEqual(boot_ranges(logs, limit=2)[0].boot_id,
                         "b%d" % (BOOT_RANGE_LIMIT + 3))

    def test_label_marks_the_current_boot(self):
        boot = BootRange("a", 100.0, 200.0, 3)
        self.assertIn("current", boot_range_label(boot, "a"))
        self.assertNotIn("current", boot_range_label(boot, "b"))
        self.assertIn("3 records", boot_range_label(boot))

    def test_window_label_names_the_preset_and_bounds(self):
        query = Query(range="1h", since=100.0, until=200.0, boot_id="a")
        label = query_window_label(query)
        self.assertIn("Past hour", label)
        self.assertIn("one boot", label)
        self.assertIn("from", label)
        self.assertIn("to", label)


class ScopeTests(unittest.TestCase):
    @staticmethod
    def snapshot() -> Snapshot:
        logs = [entry(10.0, message="Started demo", cursor="a"),
                entry(20.0, message="Failed to connect", priority=3, cursor="b"),
                entry(30.0, boot="boot-b", message="Started other", cursor="c")]
        snapshot = Snapshot(logs=logs, mode="live", taken=40.0,
                            network=NetworkInfo(ssid="Home-5G", ethernet="Wired"),
                            sources=[SourceStatus("journalctl", True)])
        return replace(snapshot, patterns=build_patterns(logs),
                       timeline=build_timeline(logs),
                       connectivity=build_connectivity(logs),
                       security=build_security(logs))

    def test_no_scope_returns_the_same_snapshot(self):
        snapshot = self.snapshot()
        self.assertIs(scope_snapshot(snapshot, Query()), snapshot)

    def test_boot_scope_rebuilds_every_log_view(self):
        snapshot = self.snapshot()
        scoped = scope_snapshot(snapshot, Query(boot_id="boot-a"))
        self.assertEqual(len(scoped.logs), 2)
        self.assertEqual(sum(p.count for p in scoped.patterns), 2)
        self.assertEqual(len(snapshot.logs), 3)
        self.assertEqual(scoped.sources, snapshot.sources)
        self.assertEqual(scoped.network, snapshot.network)
        self.assertEqual(scoped.mode, snapshot.mode)

    def test_time_scope_drops_records_outside_the_window(self):
        scoped = scope_snapshot(self.snapshot(), Query(since=25.0))
        self.assertEqual([e.cursor for e in scoped.logs], ["c"])


if __name__ == "__main__":
    unittest.main()
