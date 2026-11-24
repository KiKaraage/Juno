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
from juno.model import (BootRange, FieldPredicate, LogEntry, Query, Snapshot,  # noqa: E402
                        SourceStatus, field_matches, field_values, normalize_field)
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
        self.assertEqual(scoped.mode, snapshot.mode)

    def test_time_scope_drops_records_outside_the_window(self):
        scoped = scope_snapshot(self.snapshot(), Query(since=25.0))
        self.assertEqual([e.cursor for e in scoped.logs], ["c"])


class StructuredPredicateTests(unittest.TestCase):
    @staticmethod
    def record() -> LogEntry:
        return LogEntry(
            t=100.0, unit="sshd.service", identifier="sshd", priority=3,
            message="Fallback DNS server 192.0.2.1", boot_id="boot-a",
            fields={"SYSLOG_IDENTIFIER": "sshd", "_SYSTEMD_UNIT": "sshd.service",
                    "_BOOT_ID": "boot-a", "_PID": "42", "JOB_TYPE": "start",
                    "SELINUX_CONTEXT": "system_u:system_r:sshd_t:s0",
                    "_COMM": "sshd"},
        )

    def test_uppercase_value_is_the_case_sensitive_hint(self):
        self.assertTrue(FieldPredicate("message", "exact", "Fallback").case_sensitive)
        self.assertTrue(FieldPredicate("message", "exact", "fAllback").case_sensitive)
        self.assertFalse(FieldPredicate("message", "exact", "fallback").case_sensitive)

    def test_journal_fields_come_from_the_registry_or_a_captured_key(self):
        self.assertEqual(FieldPredicate("unit").journal_field, "_SYSTEMD_UNIT")
        self.assertEqual(FieldPredicate("user unit").journal_field,
                         "_SYSTEMD_USER_UNIT")
        self.assertEqual(FieldPredicate("process").journal_field,
                         "SYSLOG_IDENTIFIER")
        self.assertEqual(FieldPredicate("audit context").journal_field,
                         "SELINUX_CONTEXT")
        self.assertEqual(FieldPredicate("CUSTOM_FIELD").journal_field, "CUSTOM_FIELD")
        self.assertEqual(FieldPredicate("not a field").journal_field, "")
        self.assertEqual(normalize_field("_SYSTEMD_UNIT"), "systemd_unit")

    def test_contains_and_exact_respect_the_case_hint(self):
        record = self.record()
        self.assertTrue(field_matches(record, FieldPredicate("message", "contains", "fallback")))
        self.assertTrue(field_matches(record, FieldPredicate("message", "exact",
                                                             "fallback dns server 192.0.2.1")))
        self.assertFalse(field_matches(record, FieldPredicate("message", "exact",
                                                              "Fallback DNS")))
        self.assertTrue(field_matches(record, FieldPredicate("message", "exact",
                                                             "Fallback DNS server 192.0.2.1")))
        self.assertTrue(field_matches(record, FieldPredicate("unit", "exact",
                                                             "sshd.service")))
        self.assertTrue(FieldPredicate("unit", "exact", "SSHD.SERVICE").case_sensitive)
        self.assertFalse(field_matches(record, FieldPredicate("unit", "exact",
                                                              "SSHD.SERVICE")))

    def test_captured_fields_and_aliases_are_searchable(self):
        record = self.record()
        self.assertEqual(field_values(record, "pid"), ("42",))
        self.assertEqual(field_values(record, "job type"), ("start",))
        self.assertEqual(field_values(record, "executable"), ("sshd",))
        self.assertTrue(field_matches(record, FieldPredicate("audit_context", "contains",
                                                             "sshd_t")))
        self.assertTrue(field_matches(record, FieldPredicate("_PID", "exact", "42")))
        self.assertFalse(field_matches(record, FieldPredicate("user_unit", "contains", "app")))

    def test_missing_field_never_matches_but_empty_value_is_unconstrained(self):
        record = self.record()
        self.assertFalse(field_matches(record,
                                       FieldPredicate("missing_field", "contains", "x")))
        self.assertTrue(field_matches(record, FieldPredicate("message", "exact", "")))

    def test_free_text_yields_to_predicates(self):
        from juno.model import entry_matches
        query = Query(text="192.0.2.1",
                      predicates=(FieldPredicate("unit", "exact", "sshd.service"),))
        self.assertEqual(query.free_text, "")
        self.assertTrue(Query(text="192.0.2.1").matches("Fallback DNS server 192.0.2.1"))
        matching_text = replace(
            self.record(), unit="nginx.service", message="only 192.0.2.1",
            fields={"_SYSTEMD_UNIT": "nginx.service", "SYSLOG_IDENTIFIER": "nginx"})
        matching_field = replace(self.record(), message="unrelated text")
        self.assertFalse(entry_matches(matching_text, query))
        self.assertTrue(entry_matches(matching_field, query))

    def test_predicates_survive_every_composed_change(self):
        predicate = FieldPredicate("unit", "exact", "sshd.service")
        query = Query.build(text="x", filter="errors", range="1h", now=NOW,
                            boot_id="boot-a", view="security",
                            predicates=(predicate,))
        self.assertEqual(query.with_text("y").predicates, (predicate,))
        self.assertEqual(query.with_filter("all").predicates, (predicate,))
        self.assertEqual(query.with_view("hardware").predicates, (predicate,))
        self.assertEqual(query.with_range("3d", now=NOW).predicates, (predicate,))
        self.assertEqual(query.with_boot("").predicates, (predicate,))
        boot = BootRange("boot-b", 10.0, 20.0, 2)
        self.assertEqual(query.with_boot("boot-b", boot=boot).predicates, (predicate,))
        self.assertEqual(query.with_boot("boot-a", boot=boot).predicates, (predicate,))
        self.assertEqual(query.with_search_value("Other").predicates,
                         (FieldPredicate("unit", "exact", "Other"),))
        self.assertEqual(query.with_search_value("Other").text, "Other")
        self.assertEqual(query.clear(), Query())
        self.assertIsInstance(hash(query), int)

    def test_predicate_matching_is_shared_with_entry_matches(self):
        from juno.model import entry_matches
        record = self.record()
        query = Query(predicates=(FieldPredicate("unit", "exact", "sshd.service"),))
        self.assertTrue(query.matches_fields(record))
        self.assertTrue(entry_matches(record, query))
        self.assertFalse(entry_matches(record, Query(
            predicates=(FieldPredicate("unit", "exact", "nginx.service"),))))


if __name__ == "__main__":
    unittest.main()
