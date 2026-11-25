"""Scaffold checks that need no GTK and no running system services."""
from __future__ import annotations

import json
import pathlib
import sys
import tomllib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


class ScaffoldTests(unittest.TestCase):
    def test_toml_declares_contract(self):
        data = tomllib.loads((ROOT / "luma-app.toml").read_text())
        self.assertEqual(data["schema_version"], "0.2")
        self.assertEqual(data["application"]["id"], "io.github.kikaraage.Juno")
        self.assertEqual(data["responsive"]["test_widths"], [360, 500, 1024, 1280])
        self.assertIn("verification/luma-native-evidence.json",
                      data["conformance"]["evidence"])

    def test_manifest_targets_runtime_44(self):
        manifest = json.loads((ROOT / "flatpak/io.github.kikaraage.Juno.json").read_text())
        self.assertEqual(manifest["runtime"], "org.projectluma.Platform")
        self.assertEqual(manifest["runtime-version"], "44")
        self.assertEqual(manifest["sdk"], "org.projectluma.Sdk")
        self.assertEqual(set(manifest["finish-args"]), {
            "--share=ipc", "--socket=wayland", "--socket=fallback-x11", "--device=dri",
            "--talk-name=io.github.kikaraage.JunoHost1",
        })

    def test_evidence_is_unfaked(self):
        evidence = json.loads((ROOT / "verification/luma-native-evidence.json").read_text())
        self.assertIsNone(evidence["tested_at"])
        self.assertFalse(any(evidence["lanes"].values()))

    def test_app_package_imports(self):
        import juno
        self.assertEqual(juno.APP_ID, "io.github.kikaraage.Juno")

    def test_privacy_is_folded_into_data_sources(self):
        source = (ROOT / "juno/pages/sources.py").read_text()
        self.assertNotIn('heading("Privacy")', source)
        self.assertIn("redaction_note()", source)

    def test_logs_timeline_is_its_own_place(self):
        source = (ROOT / "juno/pages/log_timeline.py").read_text()
        self.assertIn('title = "Logs Timeline"', source)
        self.assertIn('key = "logs-timeline"', source)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("LogsTimelinePage()", shell)

    def test_sidebar_puts_timeline_above_logs_analysis(self):
        shell = (ROOT / "juno/window.py").read_text()
        overview = shell.index("OverviewPage()")
        timeline = shell.index("LogsTimelinePage()")
        analysis = shell.index("LogsPage()")
        units = shell.index("UnitsPage()")
        self.assertLess(overview, timeline)
        self.assertLess(timeline, analysis)
        self.assertLess(analysis, units)

    def test_timeline_rows_are_selectable_with_real_entry_details(self):
        source = (ROOT / "juno/pages/log_timeline.py").read_text()
        self.assertIn('key="logs-timeline-entries"', source)
        self.assertIn("select_list(", source)
        self.assertIn("cap_note(len(shown), len(items))", source)
        self.assertIn("find_entry(snapshot.logs, selected.key)", source)
        self.assertIn("collapsible_section(", source)
        self.assertIn("format_full_time(entry.t)", source)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn('if item.kind == "entry":', shell)
        self.assertIn("entry_copy_text(entry)", shell)

    def test_logs_place_has_an_honest_title_and_caption(self):
        source = (ROOT / "juno/pages/logs.py").read_text()
        self.assertIn('title = "Logs Analysis"', source)
        self.assertNotIn("Repeated templates become cards", source)

    def test_display_paths_do_not_slice_identifiers(self):
        for relative in ("juno/window.py", "juno/pages/overview.py"):
            source = (ROOT / relative).read_text()
            self.assertNotIn('[:27] + "…"', source)
            self.assertNotIn('[:8] + "…"', source)

    def test_status_details_and_identity_keys_are_not_sliced(self):
        for relative in ("juno/sources.py", "juno/pages/log_timeline.py"):
            source = (ROOT / relative).read_text()
            self.assertNotIn("[:240]", source)
            self.assertNotIn("message[:24]", source)

    def test_overview_cards_for_boot_and_health_signals(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn("def _health_signals", source)
        self.assertIn('stat_cell("Failed units"', source)
        self.assertIn('stat_cell("Recent error rate"', source)
        self.assertIn("card_grid(cells[:1])", source)
        self.assertNotIn('("Restarts since boot", health.restarts)', source)

    def test_overview_leaders_have_named_columns_and_a_show_more_control(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn("heading(title, len(matching), action=action)", source)
        self.assertIn("leader_header(widths)", source)
        self.assertIn('show_more("Show %d more" % remaining', source)
        self.assertIn("def _table_page", source)
        self.assertIn("page_header(window.trail, subtitle=subtitle, actions=actions)", source)
        self.assertIn("Process Name", (ROOT / "juno/widgets.py").read_text())
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def leader_widths", widgets)
        self.assertIn("def format_duration", widgets)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("self.metric_page", shell)
        self.assertIn("def open_metric_page", shell)
        self.assertIn("def close_metric_page", shell)

    def test_health_header_has_a_copy_action_when_degraded(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn("if health.degraded:", source)
        self.assertIn('"Copy health details"', source)
        self.assertIn('css_class="juno-section-action"', source)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("def copy_health", shell)
        self.assertIn("health_copy_text(self.snapshot)", shell)
        model = (ROOT / "juno/model.py").read_text()
        self.assertIn("failure_detail(name, snapshot, limit=None)", model)
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def icon_button", widgets)

    def test_overview_leads_with_boot_and_ends_with_connectivity(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        boot = source.index("page.append(self._boot(snapshot))")
        connectivity = source.index("page.append(self._connectivity(snapshot))")
        identity = source.index("page.append(self._identity(snapshot))")
        self.assertLess(boot, identity)
        self.assertLess(identity, connectivity)

    def test_state_matrix_is_a_numeric_grid(self):
        source = (ROOT / "juno/pages/units.py").read_text()
        self.assertIn("stat_cell(state, count)", source)
        self.assertIn('"Top %d of %d states"', source)
        self.assertNotIn("CountBadge(count)", source)
        self.assertIn('heading("State matrix")', source)

    def test_flapping_tracker_uses_aligned_columns(self):
        source = (ROOT / "juno/pages/units.py").read_text()
        self.assertIn('("Unit", 240, "row-title")', source)
        self.assertIn('("Changes/h", 80, "numeric")', source)
        self.assertIn("def _flapping_compact", source)
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def table_rows", widgets)

    def test_inventory_groups_units_by_lifecycle(self):
        source = (ROOT / "juno/pages/units.py").read_text()
        self.assertIn("classify_units(units)", source)
        self.assertIn("collapsible_section(", source)
        self.assertIn('key="units-" + key', source)
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def collapsible_section", widgets)

    def test_long_lists_are_capped_with_an_honest_widen_control(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def cap_footer", widgets)
        self.assertIn("def widen_limit", widgets)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("def rerender", shell)
        for name, key in (("units", "units-"), ("logs", "logs-patterns"),
                          ("log_timeline", "logs-timeline-entries")):
            source = (ROOT / ("juno/pages/%s.py" % name)).read_text()
            self.assertIn("cap_footer(", source, name)
            self.assertIn("widen_limit(", source, name)
            self.assertIn(key, source, name)

    def test_apps_sections_separate_active_boot_and_installed(self):
        source = (ROOT / "juno/pages/apps.py").read_text()
        self.assertIn('heading("Active apps", len(active))', source)
        self.assertIn('heading("Opened during this boot", len(opened))', source)
        self.assertIn('"Installed Flatpak apps"', source)
        self.assertIn("started_in_boot(", source)
        self.assertNotIn("Running footprints", source)
        self.assertNotIn("Recent sessions", source)

    def test_apps_keep_desktop_matching_labelled_and_bounded(self):
        apps = (ROOT / "juno/pages/apps.py").read_text()
        self.assertIn('"Desktop apps"', apps)
        self.assertIn("match_method_label(", apps)
        self.assertIn("cap_note(", apps)
        providers = (ROOT / "juno/sources.py").read_text()
        self.assertIn("def desktop_apps(", providers)
        self.assertIn("def parse_desktop_file(", providers)
        collector = (ROOT / "juno/collector.py").read_text()
        self.assertIn("the flatpak scope mapping stays primary", collector)

    def test_every_place_supplies_its_own_header_data(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def page_header(trail, *, subtitle: str = \"\",", widgets)
        self.assertIn("active: bool = True", widgets)
        self.assertIn("juno-page-header", widgets)
        for name in ("overview", "units", "logs", "log_timeline", "apps", "sources"):
            source = (ROOT / ("juno/pages/%s.py" % name)).read_text()
            self.assertIn("def header(self, snapshot: Snapshot, selected: Item | None",
                          source)
            self.assertIn("header_subtitle(", source)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("subtitle, actions = page.header(self.snapshot, self.selected)",
                      shell)
        self.assertIn("active=self.selected is not None", shell)

    def test_leader_track_expands_and_fills_by_fraction(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("track = Gtk.ProgressBar()", widgets)
        self.assertIn("track.set_fraction(min(1.0, max(0.0, fraction)))", widgets)
        self.assertIn("track.set_hexpand(True)", widgets)
        css = (ROOT / "data/juno.css").read_text()
        self.assertIn(".juno-leader-track > trough", css)
        self.assertIn("> trough > progress", css)
        self.assertNotIn(".juno-leader-fill", css)

    def test_content_scroll_views_do_not_use_overlay_scrollbars(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn(
            "Gtk.ScrolledWindow.set_overlay_scrolling(scroll, False)", shell)

    def test_keyed_list_reuses_its_well(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("_LIST_WELLS: dict[str, Inset] = {}", widgets)
        self.assertIn("well = _LIST_WELLS.get(key) if key else None", widgets)
        self.assertIn("_LIST_WELLS[key] = well", widgets)
        self.assertIn("_LIST_WELLS.clear()", widgets)

    def test_reused_well_is_detached_from_the_old_content(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("parent = well.get_parent()", widgets)
        self.assertIn("parent.remove(well)", widgets)

    def test_narrow_change_drops_cached_listing_rows(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("narrow = self.content_narrow", shell)
        self.assertIn("if narrow != getattr(self, \"_rendered_narrow\", None):", shell)
        self.assertIn("clear_list_cache()", shell)
        self.assertIn("self._rendered_narrow = narrow", shell)

    def test_leader_table_page_uses_the_page_instance(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertNotIn("cls.header(", source)
        self.assertNotIn("cls._pick", source)
        self.assertNotIn("cls._leader_row", source)
        self.assertIn("def _table_page(self, snapshot: Snapshot", source)

    def test_collapsible_uses_portable_css_class_calls(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertNotIn("toggle_css_class", widgets)
        self.assertIn("section.add_css_class(name)", widgets)
        self.assertIn("section.remove_css_class(name)", widgets)

    def test_log_places_share_one_composed_query(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("self.query = Query()", shell)
        self.assertIn("page.render(self.snapshot, self.query, self.selected)", shell)
        self.assertIn("window=query.window()", shell)
        self.assertIn("return scope_snapshot(result, query)", shell)
        self.assertIn("self.query = self.query.with_text(value)", shell)
        self.assertIn("self.query = self.query.with_filter(key)", shell)
        self.assertIn('if self.place in ("logs-timeline", "logs"):', shell)
        self.assertIn('BarAction("cpu", "Boot", key="boot", panel=self._boot_panel)', shell)
        self.assertIn("def _boot_panel(self)", shell)
        self.assertIn("def _set_boot(self, boot_id: str)", shell)
        for name in ("overview", "units", "logs", "log_timeline", "apps", "sources"):
            source = (ROOT / ("juno/pages/%s.py" % name)).read_text()
            self.assertIn("query: Query", source, name)
            self.assertNotIn("query: str", source, name)
            self.assertNotIn("matches(query,", source, name)

    def test_pattern_filter_reuses_the_composed_query(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("def filter_pattern(self, pattern: LogPattern)", shell)
        self.assertIn("def clear_predicates(self)", shell)
        self.assertIn("def show_pattern_entries(self)", shell)
        self.assertIn('dismiss_label="Clear filter"', shell)
        self.assertIn('"list", "View entries", on_activate=self.show_pattern_entries', shell)
        timeline = (ROOT / "juno/pages/log_timeline.py").read_text()
        self.assertIn("entry_matches(entry, query)", timeline)
        self.assertIn("Filtered by ", timeline)
        base = (ROOT / "juno/pages/base.py").read_text()
        self.assertIn("def view_entries_action()", base)
        self.assertIn("view_entries_action()", (ROOT / "juno/pages/logs.py").read_text())

    def test_cross_place_drill_down_reuses_one_query(self):
        shell = (ROOT / "juno/window.py").read_text()
        for name in ("drill_to", "back_from_drill", "show_logs_for_selection",
                     "show_unit_for_entry", "_entry_unit_available"):
            self.assertIn("def %s(" % name, shell)
        self.assertIn('"file-text", "Show logs"', shell)
        self.assertIn('"server", "Unit details"', shell)
        self.assertIn('"arrow-left", "Back to "', shell)
        base = (ROOT / "juno/pages/base.py").read_text()
        self.assertIn("def show_logs_action()", base)
        self.assertIn("def unit_details_action()", base)
        for name in ("units", "apps", "log_timeline"):
            self.assertIn("show_logs_action()" if name != "log_timeline"
                          else "unit_details_action()",
                          (ROOT / ("juno/pages/%s.py" % name)).read_text(), name)

    def test_classification_method_is_visible_in_entry_details(self):
        timeline = (ROOT / "juno/pages/log_timeline.py").read_text()
        self.assertIn("classify_entry(entry)", timeline)
        self.assertIn("classification_method_label(item.method)", timeline)
        source = (ROOT / "juno/derive.py").read_text()
        self.assertIn("def classify_entry(entry: LogEntry)", source)
        self.assertIn("Security events come from captured fields", source)

    def test_stable_grouping_key_is_visible_in_details(self):
        source = (ROOT / "juno/pages/logs.py").read_text()
        self.assertIn('("Grouped by", "MESSAGE_ID" if stable', source)
        self.assertIn('("Message ID", pattern.key)', source)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn('if pattern.key_method == "id" and pattern.key:', shell)

    def test_range_presets_cover_boot_and_recent_days(self):
        source = (ROOT / "juno/model.py").read_text()
        for key in ('"all"', '"15m"', '"1h"', '"today"', '"yesterday"',
                    '"3d"', '"boot"'):
            self.assertIn("(%s," % key, source)
        self.assertIn('if preset == "yesterday":', source)
        self.assertIn('if preset == "3d":', source)

    def test_phone_detail_page_is_a_shared_shell_view(self):
        shell = (ROOT / "juno/window.py").read_text()
        overview = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn("self.detail_page", shell)
        self.assertIn('Place("detail", item.title, (item.kind, item.key))', shell)
        self.assertIn("def _detail_view", shell)
        self.assertIn("self._detail_view(page) if self.detail_page", shell)
        self.assertIn("page_header(self.trail, subtitle=subtitle, actions=actions,", shell)
        self.assertIn("def detail_body", shell)
        self.assertIn("if self.detail_page is not None and self.trail.back():", shell)
        self.assertNotIn('self.place == "overview"', shell)
        self.assertNotIn("def _detail_page", overview)
        self.assertIn("page_header(window.trail, subtitle=subtitle, actions=actions)", overview)
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def page_header", widgets)
        self.assertIn('w.has_css_class("lumaui-trail-back")', widgets)
        self.assertIn("back.set_halign(Gtk.Align.START)", widgets)
        self.assertIn("image.set_halign(Gtk.Align.CENTER)", widgets)


if __name__ == "__main__":
    unittest.main()
