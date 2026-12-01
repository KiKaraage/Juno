"""The incremental derived views must equal a full rebuild on the same logs."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.derive import (DerivedViews, LIFECYCLE_BUCKETS, app_predicates,  # noqa: E402
                         build_connectivity, build_hardware, build_patterns,
                         build_security, build_timeline, classify_entry,
                         classify_units, corrected_boot_times, entry_matches,
                         event_identity, event_severity, extract_after, field_values,
                         group_events, hardware_for_entry, hardware_predicates,
                         latest_units, lifecycle_bucket, merge_network,
                         pattern_occurrences, pattern_identity, patterns_by_unit,
                         severity_of, slowest_units, stable_message_id,
                         started_in_boot, template_of, unit_for_entry,
                         unit_predicates)
from juno.model import (PATTERN_MEMBER_LIMIT, AppFootprint, BootInfo, LogEntry,  # noqa: E402
                        Connectivity, LogPattern, NetworkInfo, Query, TimelineEvent,
                        Unit, entry_identity, find_entry, merge_logs)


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
    LogEntry(t=104, unit="unit.service", priority=6, message="avc denied for sshd",
             identifier="unit.service", boot_id="boot-a", cursor="cursor-104",
             fields={"SELINUX_CONTEXT": "system_u:system_r:sshd_t:s0"}),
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

    def test_other_states_go_to_inactive(self):
        unit = Unit("b.service", active_state="inactive", load_state="loaded",
                    enabled="enabled")
        self.assertEqual(lifecycle_bucket(unit), "inactive")

    def test_masked_goes_to_masked(self):
        cases = (
            Unit("m.service", load_state="masked", active_state="inactive"),
            Unit("n.service", load_state="not-found", active_state="not-found"),
            Unit("x.service", active_state="active", enabled="masked"),
        )
        for unit in cases:
            self.assertEqual(lifecycle_bucket(unit), "masked", unit.name)

    def test_disabled_goes_to_disabled(self):
        unit = Unit("d.service", active_state="inactive", enabled="disabled")
        self.assertEqual(lifecycle_bucket(unit), "disabled", unit.name)

    def test_buckets_partition_the_input(self):
        units = [
            Unit("active.service", active_state="active", load_state="loaded"),
            Unit("inactive.service", active_state="inactive", load_state="loaded"),
            Unit("masked.service", active_state="inactive", load_state="masked"),
            Unit("disabled.service", active_state="inactive", enabled="disabled"),
        ]
        grouped = classify_units(units)
        self.assertEqual(set(grouped), {key for key, _ in LIFECYCLE_BUCKETS})
        self.assertEqual([u.name for u in grouped["active"]], ["active.service"])
        self.assertEqual([u.name for u in grouped["inactive"]], ["inactive.service"])
        self.assertEqual([u.name for u in grouped["masked"]], ["masked.service"])
        self.assertEqual([u.name for u in grouped["disabled"]], ["disabled.service"])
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


class BootUnitRankingTests(unittest.TestCase):
    boot = BootInfo("boot-a", kernel_start=100.0, graphical=150.0)
    now = 1000.0

    def unit(self, name, exit_ts, active_ts, *, state="active", scope="system"):
        return Unit(name=name, scope=scope, active_state=state,
                    inactive_exit_ts=exit_ts, active_ts=active_ts)

    def test_slowest_is_ranked_by_activation_duration_not_recency(self):
        units = [
            self.unit("late.socket", 148.0, 149.0),
            self.unit("fstrim.service", 101.0, 140.0),
            self.unit("udevd.service", 100.5, 110.0),
        ]
        ranked = slowest_units(units, self.boot, self.now)
        self.assertEqual([name for name, _s, _f in ranked],
                         ["fstrim.service", "udevd.service", "late.socket"])
        self.assertEqual(ranked[0][1:], (1.0, 40.0))

    def test_span_starts_when_the_unit_started_not_at_boot(self):
        units = [self.unit("slow.service", 130.0, 145.0)]
        self.assertEqual(slowest_units(units, self.boot, self.now)[0][1:],
                         (30.0, 45.0))

    def test_units_after_graphical_finish_never_rank_as_slow(self):
        units = [self.unit("hostnamed.service", 151.0, 152.0)]
        self.assertEqual(slowest_units(units, self.boot, self.now), [])
        self.assertEqual([name for name, _s, _f in latest_units(units, self.boot,
                                                                self.now)],
                         ["hostnamed.service"])

    def test_only_active_system_units_with_a_span_are_ranked(self):
        units = [
            self.unit("glow.service", 110.0, 120.0, state="failed"),
            self.unit("app-flatpak-x.scope", 110.0, 120.0, scope="user"),
            self.unit("closed.service", 120.0, 0.0),
        ]
        self.assertEqual(slowest_units(units, self.boot, self.now), [])

    def test_no_window_means_no_rows(self):
        synthetic = BootInfo("boot-a", kernel_start=900.0, graphical=150.0)
        units = [self.unit("udevd.service", 100.5, 110.0)]
        self.assertEqual(slowest_units(units, synthetic, self.now), [])
        self.assertEqual(latest_units(units, synthetic, self.now), [])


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


class PatternMembershipTests(unittest.TestCase):
    def test_membership_is_newest_first_and_bounded(self):
        logs = [entry(i) for i in range(1, PATTERN_MEMBER_LIMIT + 7)]
        pattern = build_patterns(logs)[0]
        self.assertEqual(len(pattern.member_keys), PATTERN_MEMBER_LIMIT)
        expected = [repr(entry_identity(entry(i)))
                    for i in range(PATTERN_MEMBER_LIMIT + 6, 6, -1)]
        self.assertEqual(list(pattern.member_keys), expected)
        resolved = [find_entry(logs, key) for key in pattern.member_keys]
        self.assertTrue(all(item is not None for item in resolved))
        self.assertEqual([item.t for item in resolved], sorted(
            (item.t for item in resolved), reverse=True))

    def test_eviction_updates_membership_and_matches_full_rebuild(self):
        logs = [entry(i) for i in range(1, PATTERN_MEMBER_LIMIT + 7)]
        views = DerivedViews()
        views.update(logs)
        evicted = merge_logs(logs, [], max_entries=PATTERN_MEMBER_LIMIT + 2)
        views.update(evicted)
        self.assertEqual(views.patterns, build_patterns(evicted))
        self.assertEqual(len(views.patterns[0].member_keys), PATTERN_MEMBER_LIMIT)

    def test_occurrences_resolve_stored_keys_in_order(self):
        logs = [entry(i) for i in range(1, PATTERN_MEMBER_LIMIT + 7)]
        pattern = build_patterns(logs)[0]
        shown, total = pattern_occurrences(pattern, logs)
        self.assertEqual([item.t for item in shown],
                         [float(i) for i in range(PATTERN_MEMBER_LIMIT + 6, 6, -1)])
        self.assertEqual(total, pattern.count)

    def test_occurrences_fall_back_to_the_unit_and_template_key(self):
        logs = [entry(i) for i in range(1, 6)]
        pattern = build_patterns(logs)[0]
        fixture_style = LogPattern(template=pattern.template, unit=pattern.unit,
                                   count=pattern.count)
        shown, total = pattern_occurrences(fixture_style, logs)
        self.assertEqual([item.t for item in shown], [5.0, 4.0, 3.0, 2.0, 1.0])
        self.assertEqual(total, 5)

    def test_occurrences_skip_keys_evicted_from_the_window(self):
        logs = [entry(i) for i in range(1, 10)]
        pattern = build_patterns(logs)[0]
        shown, total = pattern_occurrences(pattern, logs[:3])
        self.assertEqual(len(shown), 3)
        self.assertEqual(total, 9)


class PredicateTests(unittest.TestCase):
    def test_template_field_uses_the_same_normalisation_as_grouping(self):
        log = entry(1, message="Failed with id 1234")
        self.assertEqual(field_values(log, "template"),
                         (template_of("Failed with id 1234"),))

    def test_pattern_predicate_selects_only_its_own_records(self):
        first = entry(1, message="Failed to connect")
        other = entry(2, message="Started normally")
        query = (Query()
                 .with_predicate("unit", "unit.service")
                 .with_predicate("template", template_of("Failed to connect")))
        self.assertEqual([e.t for e in (first, other) if entry_matches(e, query)], [1.0])

    def test_missing_field_never_matches_a_predicate(self):
        log = LogEntry(t=1, unit="u", priority=6, message="x")
        query = Query().with_predicate("message_id", "abc")
        self.assertFalse(entry_matches(log, query))

    def test_contains_match_uses_captured_fields(self):
        log = LogEntry(t=1, unit="u", priority=6, message="x",
                       fields={"MESSAGE_ID": "abc-123"})
        query = Query().with_predicate("message_id", "abc", match="contains")
        self.assertTrue(entry_matches(log, query))

    def test_filter_and_text_still_compose_with_predicates(self):
        log = LogEntry(t=1, unit="unit.service", priority=3,
                       message="Failed to connect")
        query = (Query(text="failed")
                 .with_predicate("unit", "unit.service")
                 .with_filter("errors"))
        self.assertTrue(entry_matches(log, query))
        self.assertFalse(entry_matches(log, query.with_filter("all").with_text("wifi")))

    def test_level_filters_match_the_level_word_the_rows_show(self):
        entries = {
            "info": LogEntry(t=1, unit="u", priority=6, message="info"),
            "warn": LogEntry(t=2, unit="u", priority=4, message="warn"),
            "errors": LogEntry(t=3, unit="u", priority=3, message="error"),
        }
        for key in entries:
            query = Query().with_filter(key)
            for other_key, other in entries.items():
                self.assertEqual(entry_matches(other, query), other_key == key,
                                 "%s filter and %s entry" % (key, other_key))
        everything = Query().with_filter("all")
        self.assertTrue(all(entry_matches(entry, everything)
                            for entry in entries.values()))


class ClassificationTests(unittest.TestCase):
    def test_bare_denied_word_is_not_a_security_event(self):
        log = LogEntry(t=1, unit="u", priority=6, message="access denied")
        security = [item for item in classify_entry(log)
                    if item.category == "security"]
        self.assertEqual(security, [])
        self.assertEqual(build_security([log]), [])
        self.assertFalse(any(e.kind == "avc" for e in build_timeline([log])))

    def test_audit_context_makes_an_avc_classification_trusted(self):
        log = LogEntry(t=1, unit="sshd.service", priority=3,
                       message="avc denied for sshd",
                       fields={"SELINUX_CONTEXT": "system_u:system_r:sshd_t:s0"})
        security = [item for item in classify_entry(log)
                    if item.category == "security"]
        self.assertEqual([item.label for item in security], ["AVC denial"])
        self.assertEqual(security[0].method, "field")
        self.assertEqual(build_security([log])[0].method, "field")
        avc = [e for e in build_timeline([log]) if e.kind == "avc"]
        self.assertEqual([e.method for e in avc], ["field"])

    def test_trusted_identifier_classifies_privilege_use(self):
        log = LogEntry(t=1, unit="u", priority=6, message="sudo: session opened",
                       identifier="sudo")
        labels = [item for item in classify_entry(log)
                  if item.category == "security"]
        self.assertEqual(labels[0].label, "Privilege use")
        self.assertEqual(labels[0].method, "field")

    def test_text_only_hardware_label_says_it_is_a_heuristic(self):
        log = LogEntry(t=1, unit="kernel", priority=6,
                       message="iwlwifi: failed to associate on wlan0")
        labels = [item for item in classify_entry(log)
                  if item.category == "hardware"]
        self.assertEqual(labels[0].method, "heuristic")

    def test_job_type_start_is_a_field_event(self):
        log = LogEntry(t=1, unit="u", priority=6, message="started",
                       fields={"JOB_TYPE": "start"})
        self.assertEqual([e.method for e in build_timeline([log])], ["field"])

    def test_origin_comes_from_a_captured_unit_field(self):
        log = LogEntry(t=1, unit="u", priority=6, message="anything",
                       fields={"_SYSTEMD_USER_UNIT": "app.service"})
        labels = [item for item in classify_entry(log)
                  if item.category == "origin"]
        self.assertEqual((labels[0].label, labels[0].method), ("User unit", "field"))


class StableKeyTests(unittest.TestCase):
    @staticmethod
    def identified(t: float, message: str) -> LogEntry:
        return LogEntry(t=t, unit="unit.service", priority=6, message=message,
                        cursor="id-%s" % t,
                        fields={"MESSAGE_ID": "d9f4a4b6"})

    def test_message_id_groups_translated_and_renumbered_variants(self):
        logs = [self.identified(1, "Falló al conectar 42"),
                self.identified(2, "Failed to connect 961")]
        patterns = build_patterns(logs)
        self.assertEqual(len(patterns), 1)
        self.assertEqual(patterns[0].key, "d9f4a4b6")
        self.assertEqual(patterns[0].key_method, "id")
        self.assertEqual(patterns[0].count, 2)

    def test_groups_without_an_id_keep_the_template_key(self):
        logs = [LogEntry(t=1, unit="u", priority=6, message="Failed for 1"),
                LogEntry(t=2, unit="u", priority=6, message="Started with 2")]
        patterns = build_patterns(logs)
        self.assertEqual(len(patterns), 2)
        self.assertTrue(all(p.key_method == "text" and p.key == "" for p in patterns))
        self.assertTrue(all(template_of(e.message) == p.template
                            for p, e in zip(patterns, logs)))

    def test_occurrences_fall_back_to_the_message_id(self):
        logs = [self.identified(1, "One variant"), self.identified(2, "Another")]
        pattern = build_patterns(logs)[0]
        fixture_style = LogPattern(template=pattern.template, unit=pattern.unit,
                                   count=2, key=pattern.key, key_method="id")
        shown, total = pattern_occurrences(fixture_style, logs)
        self.assertEqual([e.t for e in shown], [2.0, 1.0])
        self.assertEqual(total, 2)

    def test_folded_patterns_match_a_full_build_with_stable_keys(self):
        logs = [self.identified(1, "One"), self.identified(2, "Two"),
                LogEntry(t=3, unit="u", priority=6, message="Plain 12")]
        views = DerivedViews()
        self.assertTrue(views.update(logs))
        self.assertEqual(views.patterns, build_patterns(logs))
        grown = list(logs) + [self.identified(4, "Three"),
                              LogEntry(t=5, unit="u", priority=6, message="Plain 13")]
        self.assertTrue(views.update(grown))
        self.assertEqual(views.patterns, build_patterns(grown))

    def test_identity_names_which_key_was_used(self):
        identified = self.identified(1, "Anything")
        plain = LogEntry(t=2, unit="u", priority=6, message="Anything")
        self.assertEqual(pattern_identity(identified),
                         ("id", "unit.service", "d9f4a4b6"))
        self.assertEqual(pattern_identity(plain), ("text", "u", "Anything"))
        self.assertEqual(stable_message_id(identified), "d9f4a4b6")
        self.assertEqual(stable_message_id(plain), "")


class DrillDownTests(unittest.TestCase):
    def test_unit_predicate_matches_the_logs_of_that_unit(self):
        unit = Unit("sshd.service", scope="system")
        logs = [
            LogEntry(t=1, unit="sshd.service", priority=6, message="accepted"),
            LogEntry(t=2, unit="network.service", priority=6, message="up"),
        ]
        query = Query(predicates=unit_predicates(unit))
        self.assertEqual([e.t for e in logs if entry_matches(e, query)], [1.0])

    def test_app_predicate_prefers_its_scope_over_the_id(self):
        app = AppFootprint("org.example.App", scope="app-flatpak-example-42.scope")
        self.assertEqual(app_predicates(app)[0].value, app.scope)
        plain = AppFootprint("org.example.App")
        self.assertEqual(app_predicates(plain)[0].value, "org.example.App")

    def test_unit_for_entry_prefers_the_captured_systemd_field(self):
        units = [Unit("session-4.scope"), Unit("sshd.service", scope="user")]
        entry = LogEntry(t=1, unit="other.service", priority=6, message="x",
                         user_unit="sshd.service",
                         fields={"_SYSTEMD_UNIT": "session-4.scope"})
        self.assertEqual(unit_for_entry(entry, units).name, "session-4.scope")

    def test_unit_for_entry_uses_the_user_scope_for_user_units(self):
        units = [Unit("sshd.service", scope="system"),
                 Unit("sshd.service", scope="user")]
        entry = LogEntry(t=1, unit="sshd.service", priority=6, message="x",
                         fields={"_SYSTEMD_USER_UNIT": "sshd.service"})
        self.assertEqual(unit_for_entry(entry, units).scope, "user")

    def test_unit_for_entry_is_honest_when_no_unit_matches(self):
        entry = LogEntry(t=1, unit="unknown.service", priority=6, message="x")
        self.assertIsNone(unit_for_entry(entry, [Unit("sshd.service")]))
        self.assertIsNone(unit_for_entry(None, [Unit("sshd.service")]))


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
        events = build_security([LogEntry(
            t=1, unit="u", priority=6, message=message,
            fields={"SELINUX_CONTEXT": "system_u:system_r:sshd_t:s0"})])
        self.assertEqual(events[0].detail, message)
        self.assertEqual(events[0].method, "field")

    def test_extract_after_keeps_the_full_token(self):
        token = "z" * 120
        self.assertEqual(extract_after("SSID " + token, ("SSID",)), token)


class MergeNetworkTests(unittest.TestCase):
    def test_live_state_overrides_log_derived_values(self):
        conn = Connectivity(ssid="Old-SSID", tailscale="connected",
                            ntp="syncing", available=True)
        net = NetworkInfo(ssid="New-SSID", ethernet="Connected · enp1s0",
                          dns=["1.1.1.1"], tailscale="stopped",
                          derp="offline", ntp="synchronized")
        merged = merge_network(conn, net)
        self.assertEqual(merged.ssid, "New-SSID")
        self.assertEqual(merged.ethernet, "Connected · enp1s0")
        self.assertEqual(merged.dns, ["1.1.1.1"])
        self.assertEqual(merged.tailscale, "stopped")
        self.assertEqual(merged.derp, "offline")
        self.assertEqual(merged.ntp, "synchronized")
        self.assertTrue(merged.available)
        self.assertEqual(conn.ssid, "Old-SSID")

    def test_wired_fallback_does_not_make_availability_true(self):
        merged = merge_network(Connectivity(), NetworkInfo())
        self.assertEqual(merged.ethernet, "Wired")
        self.assertFalse(merged.available)

    def test_log_values_survive_when_host_has_no_data(self):
        conn = Connectivity(dns=["9.9.9.9"], dns_fallback="active", rate_limited=True)
        merged = merge_network(conn, NetworkInfo())
        self.assertEqual(merged.dns, ["9.9.9.9"])
        self.assertEqual(merged.dns_fallback, "active")
        self.assertTrue(merged.rate_limited)


class PatternUnitTests(unittest.TestCase):
    def test_the_loudest_unit_comes_first_with_its_totals(self):
        logs = [entry(index, unit="loud.service") for index in range(1, 5)]
        logs.append(entry(10, unit="quiet.service"))
        units = patterns_by_unit(build_patterns(logs))
        self.assertEqual([group.unit for group in units],
                         ["loud.service", "quiet.service"])
        self.assertEqual(units[0].count, 4)
        self.assertEqual(units[0].errors, 1)
        self.assertEqual(units[1].count, 1)

    def test_one_template_in_two_units_keeps_two_rows(self):
        logs = [entry(1, unit="a.service", message="Skipped mount of disk"),
                entry(2, unit="b.service", message="Skipped mount of disk")]
        patterns = build_patterns(logs)
        self.assertEqual(len(patterns), 2)
        self.assertEqual(len({pattern.identity for pattern in patterns}), 2)


class EventSeverityTests(unittest.TestCase):
    def test_priority_decides_the_severity_word(self):
        self.assertEqual(severity_of(0), "fail")
        self.assertEqual(severity_of(3), "fail")
        self.assertEqual(severity_of(4), "warn")
        self.assertEqual(severity_of(6), "info")

    def test_started_takes_the_record_priority(self):
        log = LogEntry(t=1, unit="u", priority=4, message="Started cups.service")
        self.assertEqual(build_timeline([log])[0].severity, "warn")

    def test_a_named_failure_stays_a_failure_at_info_priority(self):
        log = LogEntry(t=1, unit="u", priority=6, message="the update failed")
        failed = [event for event in build_timeline([log])
                  if event.label == "Failed"]
        self.assertEqual([event.severity for event in failed], ["fail"])

    def test_older_events_without_a_severity_fall_back_to_the_label(self):
        self.assertEqual(event_severity(TimelineEvent(1.0, "unit", "Failed")), "fail")
        self.assertEqual(event_severity(TimelineEvent(1.0, "unit", "Started")), "info")


class EventFoldTests(unittest.TestCase):
    def test_repeats_fold_into_one_group_with_their_span(self):
        logs = [LogEntry(t=float(index), unit="u", priority=6,
                         message="Started systemd-report-cgroup@%d.service" % index)
                for index in range(1, 4)]
        groups = group_events(build_timeline(logs))
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group.count, 3)
        self.assertEqual((group.first, group.last), (1.0, 3.0))
        self.assertTrue(group.recurring)

    def test_distinct_messages_from_one_unit_stay_apart(self):
        logs = [LogEntry(t=1, unit="u", priority=3, message="Failed to mount disk"),
                LogEntry(t=2, unit="u", priority=3, message="Failed to start cups")]
        groups = group_events(build_timeline(logs))
        self.assertEqual(len(groups), 2)
        self.assertEqual(len({event_identity(group) for group in groups}), 2)

    def test_the_newest_member_supplies_the_detail(self):
        logs = [LogEntry(t=1, unit="u", priority=3,
                         message="Failed to start cups at 1"),
                LogEntry(t=2, unit="u", priority=3,
                         message="Failed to start cups at 2")]
        groups = group_events(build_timeline(logs))
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].detail, "Failed to start cups at 2")

    def test_groups_are_ordered_by_their_newest_member(self):
        logs = [LogEntry(t=1, unit="a.service", priority=6, message="Started a"),
                LogEntry(t=9, unit="b.service", priority=6, message="Started b"),
                LogEntry(t=5, unit="a.service", priority=6, message="Started a")]
        groups = group_events(build_timeline(logs))
        self.assertEqual([group.unit for group in groups],
                         ["b.service", "a.service"])

    def test_a_one_off_is_not_recurring(self):
        log = LogEntry(t=1, unit="u", priority=3, message="Failed to mount disk")
        groups = group_events(build_timeline([log]))
        self.assertFalse(groups[0].recurring)

    def test_every_occurrence_keeps_its_stamp_and_message_newest_first(self):
        events = [TimelineEvent(1.0, "unit", "Started", "u", "value 1"),
                  TimelineEvent(3.0, "unit", "Started", "u", "value 3"),
                  TimelineEvent(2.0, "unit", "Started", "u", "value 2")]
        group = group_events(events)[0]
        self.assertEqual(group.occurrences,
                         ((3.0, "value 3"), (2.0, "value 2"), (1.0, "value 1")))
        self.assertEqual(group.count, 3)


class DeviceResolverTests(unittest.TestCase):
    @staticmethod
    def kernel(message: str, t: float = 1.0) -> LogEntry:
        return LogEntry(t=t, unit="kernel", priority=6, message=message,
                        identifier="kernel", boot_id="boot-a")

    def test_a_token_must_stand_alone(self):
        rejected = (
            "audit: type=1130 exit=60",
            "pci 0000:00:02.0: BAR 2 [mem 0xe0000000-0xefffffff 64bit pref]",
            "NX (Execute Disable) protection: active",
            "MTRR map: 8 entries, max 23",
        )
        for message in rejected:
            self.assertIsNone(hardware_for_entry(self.kernel(message)), message)

    def test_driver_families_and_kernel_words_are_devices(self):
        cases = {
            "iwlwifi 0000:03:00.0: Radio type=0x1-0x2-0x0": "iwlwifi",
            "snd_hda_intel 0000:00:1b.0: bound 0000:00:02.0": "snd_hda",
            "thermal_zone0: critical temperature reached": "thermal",
            "usb 1-1: new full-speed USB device": "usb",
            "ACPI: thermal: Thermal Zone [THM0] (62 C)": "acpi",
        }
        for message, device in cases.items():
            group = hardware_for_entry(self.kernel(message))
            self.assertEqual(group.device, device, message)
            self.assertEqual(group.method, "heuristic")

    def test_daemon_chatter_is_not_a_device_event(self):
        rows = (
            ("bluetooth.service", "bluetoothd", "Player registered: sender=:1.61"),
            ("session-c3.scope", "pkexec", "pam_unix(polkit-1:session): opened"),
            ("user@1000.service", "gsd-usb-protection", "Failed to fetch USBGuard"),
        )
        for unit, identifier, message in rows:
            entry = LogEntry(t=1, unit=unit, priority=6, message=message,
                             identifier=identifier)
            self.assertIsNone(hardware_for_entry(entry), identifier)

    def test_a_process_named_after_a_device_is_a_field_match(self):
        entry = LogEntry(t=1, unit="iwlwifi.service", priority=6,
                         message="monitor started", identifier="iwlwifi")
        group = hardware_for_entry(entry)
        self.assertEqual((group.device, group.method), ("iwlwifi", "field"))

    def test_an_interface_rename_merges_the_old_name(self):
        logs = [
            self.kernel("e1000e 0000:00:19.0 eth0: MAC: 10, PHY: 11", t=1),
            self.kernel("e1000e 0000:00:19.0 eth0: (PCI Express:2.5GT/s)", t=2),
            self.kernel("e1000e 0000:00:19.0 enp0s25: renamed from eth0", t=3),
        ]
        groups = build_hardware(logs)
        self.assertEqual([(group.device, group.count) for group in groups],
                         [("enp0s25", 3)])
        self.assertEqual(groups[0].occurrences[0][1],
                         "e1000e 0000:00:19.0 enp0s25: renamed from eth0")

    def test_hardware_predicates_follow_the_method(self):
        heuristic = hardware_for_entry(self.kernel("iwlwifi: ready"))
        self.assertEqual(hardware_predicates(heuristic)[0].field, "message")


class ClockStepTests(unittest.TestCase):
    def test_boot_records_take_the_boot_clock(self):
        stale = LogEntry(t=1_791_244_800.0, unit="kernel", priority=6,
                         message="iwlwifi: ready", monotonic=12.0)
        fresh = LogEntry(t=1_795_958_000.0, unit="kernel", priority=6,
                         message="usb 1-1: new device", monotonic=7200.0)
        rows, corrected = corrected_boot_times([fresh, stale])
        self.assertEqual(corrected, 1)
        self.assertAlmostEqual(rows[1].t, (1_795_958_000.0 - 7200.0) + 12.0)
        self.assertEqual(rows[0].t, 1_795_958_000.0)

    def test_an_unsynced_journal_falls_back_to_uptime(self):
        rows = [LogEntry(t=101.0 + offset, unit="kernel", priority=6,
                         message="boot", monotonic=1.0 + offset)
                for offset in (0.0, 10.0)]
        corrected, count = corrected_boot_times(rows, now=10_000.0, uptime=100.0)
        self.assertEqual(count, 2)
        self.assertAlmostEqual(corrected[0].t, 9_901.0)
        self.assertAlmostEqual(corrected[1].t, 9_911.0)

    def test_without_stamps_nothing_is_rewritten(self):
        rows = [LogEntry(t=5.0, unit="kernel", priority=6, message="boot")]
        self.assertEqual(corrected_boot_times(rows), (rows, 0))


if __name__ == "__main__":
    unittest.main()
