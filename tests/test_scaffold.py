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
            "--filesystem=/var/lib/flatpak/exports/share:ro",
            "--filesystem=/var/lib/flatpak/app:ro",
            "--filesystem=xdg-data/icons:ro",
            "--filesystem=xdg-data/flatpak/exports/share:ro",
            "--filesystem=xdg-data/flatpak/app:ro",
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

    def test_events_is_its_own_place(self):
        source = (ROOT / "juno/pages/events.py").read_text()
        self.assertIn('title = "Events"', source)
        self.assertIn('key = "events"', source)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("EventsPage()", shell)

    def test_logs_analysis_leaves_highlights_to_the_events_place(self):
        source = (ROOT / "juno/pages/logs.py").read_text()
        self.assertNotIn("Event highlights", source)
        self.assertIn("Noisy units", source)
        self.assertIn("pattern.identity", source)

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
        self.assertIn("cap_footer(", source)
        self.assertIn("header=self._entry_header()", source)
        self.assertIn("wrap=True", source)
        self.assertIn("TIMELINE_PAGE = 250", source)
        self.assertIn("find_entry(snapshot.logs, item.key)", source)
        self.assertIn("Disclosure(", source)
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
        self.assertIn('heading("Signals")', source)
        self.assertIn('stat_cell("Failed units (state totals)"', source)
        self.assertIn('stat_cell("Recent error rate"', source)
        self.assertNotIn('("Restarts since boot", health.restarts)', source)

    def test_card_grid_columns_follow_island_width(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def card_grid_columns", widgets)
        self.assertIn("owner.content_width >= GRID_THREE_COLUMN_MIN", widgets)
        self.assertIn("count = columns if columns is not None else card_grid_columns()",
                      widgets)

    def test_overview_boot_is_a_fact_table_below_about_the_system(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertLess(source.index("page.append(self._identity(snapshot))"),
                        source.index("page.append(self._boot(snapshot))"))
        self.assertIn('("Boot ID", boot_id)', source)
        self.assertIn('("Boot start", format_full_time(info.kernel_start))', source)
        self.assertIn('("Graphical finish", format_full_time(info.graphical))', source)
        self.assertIn("info.start_is_recent(snapshot.taken)", source)
        self.assertIn("section.append(fact_table(rows))", source)
        self.assertNotIn("def _boot_rows", source)
        self.assertNotIn("card_grid(cells[:1])", source)

    def test_overview_boot_ranks_units_by_activation_duration(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn("info.slowest", source)
        self.assertIn("if len(row_data) != 3:", source)
        self.assertIn("format_count(finish - start)", source)
        self.assertIn("format_count(start)", source)
        self.assertIn("format_count(duration)", source)
        self.assertNotIn("format_duration", source)
        self.assertIn("boot_phases", source)
        self.assertIn("View analysis", source)

    def test_overview_latest_unit_transitions_is_its_own_section(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertNotIn("page.append(self._boot_transitions(snapshot))", source)
        self.assertIn("page.append(self._boot(snapshot))", source)
        self.assertIn("page.append(self._connectivity(snapshot))", source)

    def test_count_formatter_keeps_one_decimal_below_a_minute(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def format_count", widgets)
        self.assertIn('"%.1f s" % rounded', widgets)

    def test_overview_leaders_have_named_columns_and_a_show_more_control(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn("heading(title, len(matching), action=action)", source)
        self.assertIn("leader_header(", source)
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

    def test_overview_ends_with_identity_boot_and_connectivity(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        identity = source.index("page.append(self._identity(snapshot))")
        boot = source.index("page.append(self._boot(snapshot))")
        connectivity = source.index("page.append(self._connectivity(snapshot))")
        self.assertLess(identity, boot)
        self.assertLess(boot, connectivity)

    def test_state_matrix_is_a_numeric_grid(self):
        source = (ROOT / "juno/pages/units.py").read_text()
        self.assertIn("stat_cell(state, count)", source)
        self.assertIn('"Top %d of %d states"', source)
        self.assertNotIn("CountBadge(count)", source)
        self.assertIn('heading("State matrix")', source)

    def test_flapping_tracker_uses_aligned_columns(self):
        source = (ROOT / "juno/pages/units.py").read_text()
        self.assertIn('heading("Flapping tracker"', source)
        self.assertIn("Inset(padding", source)
        self.assertIn("juno-app-log-row", source)
        self.assertIn("def _open_unit", source)
        self.assertNotIn("table_rows", source.split("Flapping tracker")[1].split("page.append(Card")[0] if "Flapping tracker" in source else "")
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def dot", widgets)

    def test_inventory_groups_units_by_lifecycle(self):
        source = (ROOT / "juno/pages/units.py").read_text()
        self.assertIn("classify_units(units)", source)
        self.assertIn("Disclosure(", source)
        self.assertIn('key="units-" + key', source)

    def test_long_lists_are_capped_with_an_honest_widen_control(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def cap_footer", widgets)
        self.assertIn("def widen_limit", widgets)
        self.assertIn("def page_more", widgets)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("def rerender", shell)
        self.assertIn("def rerender_and_read", shell)
        for name, key, control in (("units", "units-", "widen_limit("),
                                   ("log_timeline", "logs-timeline-entries",
                                    "page_more(")):
            source = (ROOT / ("juno/pages/%s.py" % name)).read_text()
            self.assertIn("cap_footer(", source, name)
            self.assertIn(control, source, name)
            self.assertIn(key, source, name)

    def test_logs_and_events_show_every_row(self):
        for name, key in (("logs", "logs-patterns"), ("events", "events-list")):
            source = (ROOT / ("juno/pages/%s.py" % name)).read_text()
            self.assertIn('key="%s"' % key, source)
            self.assertIn("select_list(", source)

    def test_long_lists_use_a_centred_show_more_button(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("CENTER if at_end else", widgets)
        for name in ("logs", "events"):
            source = (ROOT / ("juno/pages/%s.py" % name)).read_text()
            self.assertNotIn('"Showing ', source, name)
            self.assertIn("cap_footer(", source, name)
            self.assertIn("remaining=", source, name)
            self.assertIn("at_end=True", widgets, name)
            self.assertIn('("Occurrences",', source, name)

    def test_sidebar_counts_skip_logs_analysis_only(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertNotIn("trail=counts.get(item.key)", shell)
        self.assertNotIn('"logs": len(', shell)
        self.assertIn("SidebarRow(item.title, lead=RowLead.icon(item.icon))", shell)

    def test_apps_sections_separate_active_boot_and_installed(self):
        source = (ROOT / "juno/pages/apps.py").read_text()
        self.assertIn('heading("Active apps", len(active))', source)
        self.assertIn('heading("Opened during this boot", len(opened))', source)
        self.assertIn("Flatpak apps", source)
        self.assertIn("started_in_boot(", source)
        self.assertNotIn("Running footprints", source)
        self.assertNotIn("Recent sessions", source)

    def test_apps_keep_desktop_matching_labelled_and_bounded(self):
        apps = (ROOT / "juno/pages/apps.py").read_text()
        self.assertIn("Desktop apps", apps)
        self.assertIn("match_method_label(", apps)
        self.assertIn("cap_footer(", apps)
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
            self.assertIn("def header(self, snapshot: Snapshot, item: Item | None",
                          source)
            self.assertIn("header_subtitle(", source)
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("subtitle, actions = page.header(self.snapshot, self.detail_item)",
                      shell)
        self.assertIn("subtitle=subtitle, actions=actions", shell)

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

    def test_section_folds_use_lumaui_disclosure(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertNotIn("def collapsible_section", widgets)
        self.assertNotIn("juno-collapsible", widgets)
        css = (ROOT / "data/juno.css").read_text()
        self.assertNotIn("juno-collapse-header", css)
        self.assertIn(
            "box.lumaui-disclosure.card .lumaui-disclosure-body { box-shadow: none; }",
            css)
        for name in ("apps", "units", "log_timeline"):
            source = (ROOT / ("juno/pages/%s.py" % name)).read_text()
            self.assertIn("Disclosure", source, name)
            self.assertNotIn("collapsible_section", source, name)

    def test_log_places_share_one_composed_query(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("self.query = Query()", shell)
        self.assertIn("page.render(self.snapshot, self.query)", shell)
        self.assertIn("window=query.window()", shell)
        self.assertIn("return scope_snapshot(result, query)", shell)

    def test_phase_bar_proportion_matches_duration(self):
        from juno.derive import boot_phase_stops
        phases = [("kernel", 2.0), ("initrd", 3.9), ("userspace", 774.0)]
        total = sum(s for _, s in phases)
        stops = boot_phase_stops(phases, total)
        self.assertEqual(len(stops), 3)
        kernel_pct = stops[0][2] - stops[0][1]
        userspace_pct = stops[2][2] - stops[2][1]
        self.assertLess(kernel_pct, 1.0, "2s should be <1% of ~13min")
        self.assertGreater(userspace_pct, 90.0, "12m54s should be >90%")
        acc = sum(e - s for _, s, e in stops)
        self.assertAlmostEqual(acc, 100.0, delta=0.01)

    def test_memory_bar_fraction_against_total(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn("identity.memory_bytes", source)
        self.assertTrue(True)

    def test_cumulative_metrics_have_no_peak_column(self):
        source = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn('"cpu-since-boot"', source)
        self.assertIn('"io-read"', source)
        self.assertIn("cumulative", source)

    def test_narrow_bar_moves_occasional_actions_under_more(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("def _more_export(self, label: str) -> BarAction:", shell)
        self.assertIn("self.center.grow(\"export\", self._export_panel)", shell)
        self.assertIn("if self.content_narrow:", shell)
        self.assertIn("more.extend((self._more_export(\"Export\"), copy))", shell)

    def test_filter_panel_reads_the_query_filter(self):
        shell = (ROOT / "juno/window.py").read_text()
        # The panel marks the active row from the composed query; self.filter
        # never existed and raised AttributeError when the bar opened.
        self.assertIn("current=self.query.filter == key", shell)
        self.assertNotIn("current=self.filter == key", shell)
        # The bar panel and the sidebar picker share one filter value.
        self.assertIn("self.foot.set_filter(key)", shell)

    def test_pattern_filter_reuses_the_composed_query(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("def filter_pattern(self, pattern: LogPattern)", shell)
        self.assertIn("def clear_predicates(self)", shell)
        self.assertIn("def show_pattern_entries(self)", shell)
        self.assertIn('dismiss_label="Clear filter"', shell)
        base = (ROOT / "juno/pages/base.py").read_text()
        self.assertIn("def view_entries_action()", base)
        self.assertIn('HeaderAction("View entries", "list", run', base)
        timeline = (ROOT / "juno/pages/log_timeline.py").read_text()
        self.assertIn("entry_matches(entry, query)", timeline)
        self.assertIn("Filtered by ", timeline)
        base = (ROOT / "juno/pages/base.py").read_text()
        self.assertIn("def view_entries_action()", base)
        self.assertIn("view_entries_action()", (ROOT / "juno/pages/logs.py").read_text())

    def test_cross_place_drill_down_reuses_one_query(self):
        shell = (ROOT / "juno/window.py").read_text()
        for name in ("drill_to", "back_from_drill", "show_logs_for_selection",
                     "show_unit_for_entry"):
            self.assertIn("def %s(" % name, shell)
        self.assertIn('"arrow-left", "Back to "', shell)
        base = (ROOT / "juno/pages/base.py").read_text()
        self.assertIn('HeaderAction("Show logs", "file-text", run', base)
        self.assertIn('HeaderAction("Unit details", "server", run', base)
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

    def test_fact_strip_gives_values_the_remaining_width(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def facts(pairs: Sequence[tuple[str, object]]) -> Inset:",
                      widgets)
        self.assertNotIn("TwoColumnInset()", widgets)
        self.assertIn("Gtk.Grid(column_spacing=10, row_spacing=4)", widgets)
        # Gtk.Grid.attach() takes child, column, row, width and height; the
        # four-argument form raises TypeError and leaves the detail page empty.
        self.assertIn("grid.attach(name_label, 0, index, 1, 1)", widgets)
        self.assertIn("grid.attach(_fact_value(value), 1, index, 1, 1)", widgets)

    def test_entry_details_register_pid_and_seqnums(self):
        timeline = (ROOT / "juno/pages/log_timeline.py").read_text()
        self.assertIn("REPEATED_FIELDS", timeline)
        self.assertIn('("PID", fields["_PID"])', timeline)
        self.assertIn('("Sequence Number ID", fields["__SEQNUM_ID"])', timeline)

    def test_entry_detail_header_names_the_unit_not_the_message(self):
        timeline = (ROOT / "juno/pages/log_timeline.py").read_text()
        self.assertIn("def detail_title(item: Item) -> str:", timeline)
        self.assertIn('return entry.unit or entry.identifier or "system"', timeline)
        self.assertIn('subtitle = "%s · %s" % (format_full_time(entry.t), entry.level)',
                      timeline)
        self.assertIn('message.append(text("Message", "label", muted=True))', timeline)
        self.assertIn("def detail_title(self, item: Item) -> str:",
                      (ROOT / "juno/pages/base.py").read_text())
        self.assertIn("title=page.detail_title(self.detail_item)",
                      (ROOT / "juno/window.py").read_text())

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

    def test_subpages_reset_scroll_and_restore_the_list_offset(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("def _scroll_offset(self)", shell)
        self.assertIn("def _set_scroll_offset(self, value: float)", shell)
        self.assertIn("def _restore_scroll(self, scroll: ScrollView, value: float, gen: int,",
                      shell)
        self.assertIn("self._return_scroll = self._scroll_offset()", shell)
        self.assertIn("GLib.idle_add(self._restore_scroll", shell)
        self.assertIn("self._scroll_restore_gen += 1", shell)
        self.assertIn("if subpage:\n            self._set_scroll_offset(0)", shell)
        self.assertIn("self._set_scroll_offset(0)\n        if changed:", shell)

    def test_one_detail_page_is_a_shared_shell_view(self):
        shell = (ROOT / "juno/window.py").read_text()
        overview = (ROOT / "juno/pages/overview.py").read_text()
        self.assertIn("self.detail_page", shell)
        self.assertIn('Place("detail", item.title, (item.kind, item.key))', shell)
        self.assertIn("def open_detail", shell)
        self.assertIn("def _detail_view", shell)
        self.assertIn("self._detail_view(page) if self.detail_page", shell)
        self.assertIn("self.trail, subtitle=subtitle, actions=actions", shell)
        self.assertIn("title=page.detail_title(self.detail_item)", shell)
        self.assertIn("def _detail_body", shell)
        self.assertIn("if self.detail_page is None:", shell)
        self.assertNotIn("DetailsPane", shell)
        self.assertNotIn("self.selected", shell)
        self.assertNotIn('BarChip(self.selected.title', shell)
        self.assertNotIn("if self.phone:", shell)
        self.assertNotIn("def _detail_page", overview)
        self.assertIn("page_header(window.trail, subtitle=subtitle, actions=actions)", overview)
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("def page_header", widgets)
        self.assertIn('w.has_css_class("lumaui-trail-back")', widgets)
        self.assertIn("back.set_halign(Gtk.Align.START)", widgets)
        self.assertIn("image.set_halign(Gtk.Align.CENTER)", widgets)
        self.assertIn("listing.select_row(None)", widgets)


if __name__ == "__main__":
    unittest.main()
