"""Semantic views: field-first classification, labelled heuristics and counts."""
from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.derive import build_patterns, build_timeline, scope_snapshot  # noqa: E402
from juno.model import (BootRange, FieldPredicate, LogEntry, Query, Snapshot,  # noqa: E402
                        VIEW_KEYS, VIEW_METHODS, VIEWS, classify_entry, entry_matches,
                        in_view, normalize_view, view_counts)
from juno.states import view_label  # noqa: E402


def entry(t: float = 100.0, *, message: str = "message", priority: int = 6,
          unit: str = "demo.service", identifier: str = "demo",
          user_unit: str = "", boot_id: str = "boot-a", cursor: str = "",
          fields: dict[str, str] | None = None) -> LogEntry:
    return LogEntry(t=t, unit=unit, priority=priority, message=message,
                    identifier=identifier, user_unit=user_unit, boot_id=boot_id,
                    cursor=cursor, fields=fields or {})


class ViewModelTests(unittest.TestCase):
    def test_named_views_and_method_labels(self):
        self.assertEqual(VIEW_KEYS, {"all", "important", "system", "security",
                                     "hardware", "applications"})
        self.assertEqual(view_label("security"), "Security")
        self.assertEqual(view_label("unknown"), "All")
        self.assertEqual(VIEW_METHODS["field"], "Captured field")
        self.assertEqual(VIEW_METHODS["text"], "Message text")
        self.assertTrue(all(len(spec) == 3 for spec in VIEWS))

    def test_important_comes_from_priority_field(self):
        self.assertIn("important", classify_entry(entry(priority=3)).trusted)
        self.assertNotIn("important", classify_entry(entry(priority=4)).views)

    def test_security_trusts_audit_fields_before_text(self):
        audit = classify_entry(entry(
            message="avc: denied read", unit="auditd.service", identifier="audit",
            fields={"SELINUX_CONTEXT": "unconfined_u:unconfined_r:unconfined_t:s0"}))
        self.assertIn("security", audit.trusted)
        self.assertNotIn("security", audit.heuristic)
        guessed = classify_entry(entry(message="avc: denied read for config"))
        self.assertIn("security", guessed.heuristic)
        self.assertNotIn("security", guessed.trusted)
        self.assertNotIn("security", classify_entry(
            entry(message="permission denied for config")).views)

    def test_hardware_trusts_origin_then_falls_back_to_text(self):
        kernel = classify_entry(entry(unit="kernel", identifier="kernel",
                                      message="out of memory: Killed process"))
        self.assertIn("hardware", kernel.trusted)
        text = classify_entry(entry(message="firmware update failed"))
        self.assertIn("hardware", text.heuristic)
        self.assertNotIn("hardware", text.trusted)

    def test_applications_from_user_unit_scope_and_message(self):
        user = classify_entry(entry(user_unit="app-flatpak-app.drey.Damask-1.scope"))
        self.assertIn("applications", user.trusted)
        scope = classify_entry(entry(unit="app-flatpak-app.drey.Damask-1.scope"))
        self.assertIn("applications", scope.trusted)
        mentioned = classify_entry(entry(
            unit="user@1000.service",
            message="app-flatpak-app.drey.Damask-1.scope: Consumed 469ms CPU"))
        self.assertIn("applications", mentioned.heuristic)
        self.assertNotIn("applications", mentioned.trusted)

    def test_system_excludes_user_units_and_app_scopes(self):
        self.assertIn("system", classify_entry(entry()).trusted)
        self.assertNotIn("system", classify_entry(entry(user_unit="app.scope")).views)
        self.assertNotIn("system", classify_entry(entry(unit="user@1000.service")).views)

    def test_one_record_can_claim_several_views(self):
        classified = classify_entry(entry(
            priority=3, unit="auditd.service", identifier="audit",
            fields={"SELINUX_CONTEXT": "system_u:system_r:auditd_t:s0"}))
        self.assertEqual(classified.views, ("important", "security", "system"))

    def test_in_view_treats_all_as_unbounded(self):
        record = entry()
        self.assertTrue(in_view(record, "all"))
        self.assertTrue(in_view(record, "system"))
        self.assertFalse(in_view(record, "security"))
        self.assertFalse(in_view(record, "unknown"))


class QueryViewTests(unittest.TestCase):
    def test_build_normalizes_unknown_views(self):
        self.assertEqual(normalize_view("security"), "security")
        self.assertEqual(normalize_view("missing"), "all")
        self.assertEqual(Query.build(view="missing").view, "all")

    def test_view_survives_other_query_changes(self):
        query = Query.build(text="dns", filter="errors", range="1h", now=1000.0,
                            boot_id="boot-b", view="security")
        self.assertEqual(query.view, "security")
        self.assertEqual(query.with_text("ntp").view, "security")
        self.assertEqual(query.with_filter("all").view, "security")
        self.assertEqual(query.with_range("3d", now=1000.0).view, "security")
        self.assertEqual(query.with_boot("").view, "security")
        self.assertEqual(query.with_view("hardware").view, "hardware")
        self.assertEqual(query.with_view("nope").view, "all")
        self.assertTrue(query.matches_view(entry(
            unit="auditd.service", fields={"SELINUX_CONTEXT": "ctx"})))
        self.assertFalse(query.matches_view(entry()))

    def test_boot_preset_rebuild_keeps_the_view(self):
        query = Query.build(range="boot", boot_id="boot-a",
                            boot=BootRange("boot-a", 10.0, 20.0, 2), view="hardware")
        moved = query.with_boot("boot-b", boot=BootRange("boot-b", 30.0, 40.0, 3))
        self.assertEqual((moved.view, moved.since, moved.until),
                         ("hardware", 30.0, 40.0))


class ViewCountTests(unittest.TestCase):
    def counts(self, query: Query) -> dict[str, int]:
        logs = [
            entry(100.0, priority=3, unit="kernel", identifier="kernel",
                  message="out of memory: Killed process", cursor="a"),
            entry(101.0, unit="auditd.service", identifier="audit",
                  message="avc: denied read", cursor="b",
                  fields={"SELINUX_CONTEXT": "ctx"}),
            entry(102.0, user_unit="app-flatpak-app.drey.Damask-1.scope",
                  message="Theme parser error", cursor="c"),
            entry(103.0, message="System clock synchronized", cursor="d"),
        ]
        return view_counts(logs, query)

    def test_counts_cover_every_view_and_overlap(self):
        counts = self.counts(Query())
        self.assertEqual(counts["all"], 4)
        self.assertEqual(counts["important"], 1)
        self.assertEqual(counts["security"], 1)
        self.assertEqual(counts["hardware"], 1)
        self.assertEqual(counts["applications"], 1)
        self.assertEqual(counts["system"], 3)
        self.assertEqual(set(counts), VIEW_KEYS)

    def test_counts_respect_window_filter_and_search(self):
        counts = self.counts(Query(since=101.0, until=102.0))
        self.assertEqual((counts["all"], counts["important"], counts["security"]),
                         (2, 0, 1))
        self.assertEqual(self.counts(Query(filter="errors"))["all"], 1)
        self.assertEqual(self.counts(Query(filter="attention"))["all"], 4)
        self.assertEqual(self.counts(Query(text="clock"))["all"], 1)
        self.assertEqual(self.counts(Query(boot_id="boot-b"))["all"], 0)

    def test_entry_matches_is_the_shared_predicate(self):
        record = entry(priority=3)
        self.assertTrue(entry_matches(record, Query(filter="errors")))
        self.assertFalse(entry_matches(record, Query(text="missing")))

    def test_scope_applies_the_view_and_rebuilds_views(self):
        records = [entry(priority=3, unit="kernel", identifier="kernel",
                         message="out of memory: Killed process", cursor="a"),
                   entry(message="System clock synchronized", cursor="b")]
        snapshot = replace(Snapshot(logs=records, mode="live", taken=200.0),
                           patterns=build_patterns(records),
                           timeline=build_timeline(records))
        scoped = scope_snapshot(snapshot, Query(view="important"))
        self.assertEqual(len(scoped.logs), 1)
        self.assertEqual(sum(p.count for p in scoped.patterns), 1)
        self.assertEqual(len(snapshot.logs), 2)
        self.assertIs(scope_snapshot(snapshot, Query()), snapshot)


class FieldPredicateViewTests(unittest.TestCase):
    @staticmethod
    def records() -> list[LogEntry]:
        return [
            entry(100.0, priority=3, unit="sshd.service", identifier="sshd",
                  message="Failed password for root", cursor="a",
                  fields={"_SYSTEMD_UNIT": "sshd.service", "SYSLOG_IDENTIFIER": "sshd"}),
            entry(101.0, unit="sshd.service", identifier="sshd",
                  message="Accepted password for root", cursor="b",
                  fields={"_SYSTEMD_UNIT": "sshd.service", "SYSLOG_IDENTIFIER": "sshd"}),
            entry(102.0, unit="nginx.service", identifier="nginx",
                  message="Failed password for guest", cursor="c",
                  fields={"_SYSTEMD_UNIT": "nginx.service", "SYSLOG_IDENTIFIER": "nginx"}),
        ]

    def test_one_predicate_agrees_across_entries_patterns_and_counts(self):
        logs = self.records()
        query = Query(predicates=(FieldPredicate("unit", "exact", "sshd.service"),))
        matched = [record for record in logs if entry_matches(record, query)]
        self.assertEqual([record.cursor for record in matched], ["a", "b"])

        counts = view_counts(logs, query)
        self.assertEqual(counts["all"], 2)
        self.assertEqual(counts["important"], 1)
        self.assertEqual(view_counts(logs, Query())["all"], 3)

        snapshot = replace(Snapshot(logs=logs, mode="live", taken=200.0),
                           patterns=build_patterns(logs),
                           timeline=build_timeline(logs))
        scoped = scope_snapshot(snapshot, query)
        self.assertEqual([record.cursor for record in scoped.logs], ["a", "b"])
        self.assertEqual(sum(pattern.count for pattern in scoped.patterns), 2)
        self.assertEqual(scoped.timeline, build_timeline(matched))
        self.assertEqual(len(snapshot.logs), 3)

    def test_case_sensitive_message_predicate_keeps_only_the_exact_case(self):
        logs = [entry(100.0, message="Fallback DNS server", cursor="a"),
                entry(101.0, message="Using fallback DNS server", cursor="b")]
        query = Query(predicates=(FieldPredicate("message", "exact", "Fallback DNS server"),))
        scoped = scope_snapshot(Snapshot(logs=logs, mode="live"), query)
        self.assertEqual([record.cursor for record in scoped.logs], ["a"])
        insensitive = Query(predicates=(FieldPredicate("message", "exact",
                                                       "fallback dns server"),))
        self.assertEqual([record.cursor for record in
                          scope_snapshot(Snapshot(logs=logs), insensitive).logs], ["a"])

    def test_predicate_matching_everything_keeps_the_same_snapshot(self):
        snapshot = Snapshot(logs=self.records(), mode="live")
        query = Query(predicates=(FieldPredicate("unit", "contains", "service"),))
        self.assertIs(scope_snapshot(snapshot, query), snapshot)


if __name__ == "__main__":
    unittest.main()
