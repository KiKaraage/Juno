"""Juno's window shell: five places, one island each, a bar and a details pane."""
from __future__ import annotations

import json
import os
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")

from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402
from luma_appkit import (  # noqa: E402
    ActionCenter, AppWindow, BarAction, BarChip, Command, CommandGroup,
    CommandRegistry, DetailsPane, EmptyState, Island, ListEmptyState,
    NavigationSidebar, NavigationTrail, PanelRow, Place, RowLead,
    ScrollView, SidebarFoot, SidebarRow,
    SidebarToggle, Toast, ToastHost, TypeLabel, add_style_sheet, lumaui_icon,
    panel_list,
)

from . import APP_ID  # noqa: E402
from .collector import Collector, load_fixture  # noqa: E402
from .derive import BOOT_RANGE_LIMIT, boot_ranges, scope_snapshot  # noqa: E402
from .host_client import collect_via_helper, with_helper_status  # noqa: E402
from .model import (MATCH_METHODS, RANGE_PRESETS, SEARCH_FIELDS, VIEWS, BootRange,  # noqa: E402
                    FieldPredicate, Query, Redaction, Snapshot, entry_copy_text,
                    find_entry, view_counts)
from .paths import data_path, icon_path  # noqa: E402
from .poll import PollScheduler  # noqa: E402
from .refresh import RefreshGate  # noqa: E402
from .states import boot_range_label, cap_note, case_hint  # noqa: E402
from .pages.apps import AppsPage  # noqa: E402
from .pages.base import Page  # noqa: E402
from .pages.log_timeline import LogsTimelinePage  # noqa: E402
from .pages.logs import LogsPage  # noqa: E402
from .pages.overview import OverviewPage  # noqa: E402
from .pages.sources import SourcesPage  # noqa: E402
from .pages.units import UnitsPage  # noqa: E402
from .widgets import (Item, clear_list_cache, collapsible_section, column,  # noqa: E402
                      descendants, page_header, text)

PAGES: tuple[Page, ...] = (OverviewPage(), LogsTimelinePage(), LogsPage(),
                           UnitsPage(), AppsPage(), SourcesPage())
LOG_PLACES = frozenset({"logs", "logs-timeline"})
_ACTIVE: weakref.ReferenceType[JunoWindow] | None = None


def active_window() -> JunoWindow | None:
    return _ACTIVE() if _ACTIVE is not None else None


class _SearchField(Gtk.Box):
    """Search entry with an options button; SidebarFoot reads its ``entry``."""

    def __init__(self, placeholder: str, on_search, on_options) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.add_css_class("lumaui-foot-search")
        glyph = Gtk.Image.new_from_icon_name(lumaui_icon("search"))
        glyph.add_css_class("lumaui-foot-search-icon")
        self.append(glyph)
        self.entry = Gtk.Text(hexpand=True, placeholder_text=placeholder,
                              valign=Gtk.Align.CENTER,
                              accessible_role=Gtk.AccessibleRole.SEARCH_BOX)
        self.entry.set_width_chars(12)
        self.entry.set_max_width_chars(12)
        self.entry.add_css_class("lumaui-foot-search-text")
        self.entry.connect("changed", lambda entry: on_search(entry.get_text()))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.entry.add_controller(keys)
        self.append(self.entry)
        self.options_button = Gtk.Button(
            child=Gtk.Image.new_from_icon_name(lumaui_icon("sliders-horizontal")))
        self.options_button.add_css_class("lumaui-foot-square")
        self.options_button.set_valign(Gtk.Align.CENTER)
        self.options_button.set_tooltip_text("Search options")
        self.options_button.update_property([Gtk.AccessibleProperty.LABEL],
                                            ["Search options"])
        self.options_button.connect("clicked", lambda _b: on_options(self.options_button))
        self.append(self.options_button)

    def _key(self, _controller, keyval: int, _code: int, _state) -> bool:
        if keyval == Gdk.KEY_Escape and self.entry.get_text():
            self.entry.set_text("")
            return True
        return False


class JunoWindow(AppWindow):
    def __init__(self, application: Adw.Application) -> None:
        global _ACTIVE
        commands = CommandRegistry((CommandGroup("", (
            Command("juno.refresh", "Refresh", lambda: self.refresh(force=True),
                    "refresh-cw", shortcut=("Ctrl", "R")),
            Command("juno.search", "Search", self._open_search, "search",
                    shortcut=("Ctrl", "F")),
            Command("juno.sidebar", "Show or hide sidebar",
                    lambda: self.sidebar_toggle.toggle(), "panel-left",
                    shortcut=("F9",)),
            Command("juno.export", "Export redacted snapshot", self.export,
                    "download", shortcut=("Ctrl", "E")),
            Command("juno.copy", "Copy summary", self.copy, "copy",
                    shortcut=("Ctrl", "C")),
            Command("juno.quit", "Quit Juno", self.close, "log-out",
                    shortcut=("Ctrl", "Q")),
        )),))
        default_width = int(os.environ.get("JUNO_WIDTH", "1180"))
        default_height = int(os.environ.get("JUNO_HEIGHT", "780"))
        super().__init__(application=application, app_id=APP_ID, title="Juno",
                         icon_name=APP_ID, commands=commands,
                         default_width=default_width, default_height=default_height,
                         minimum_width=360, minimum_height=294)
        add_style_sheet(self._style_path())
        self._apply_identity_icon()
        _ACTIVE = weakref.ref(self)

        self.closed = False
        # Dev-only screenshot hook: pin the bundled fixture so a selection
        # survives the capture. Normal launches always refresh live sources.
        self.no_refresh = os.environ.get("JUNO_NO_REFRESH") == "1"
        self.gate = RefreshGate()
        self._refresh_progress = None
        self._current_future = None
        self.poll = PollScheduler()
        self._poll_source: int | None = None
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="juno-io")
        self.collector = Collector()
        self.raw_snapshot: Snapshot = load_fixture()
        self.query = Query()
        self.snapshot: Snapshot = scope_snapshot(self.raw_snapshot, self.query)
        self.place = PAGES[0].key
        self.views_open = os.environ.get("JUNO_VIEWS_OPEN") == "1"
        self.trail = NavigationTrail(
            Place(self.place, PAGES[0].title), on_change=self._trail_changed)
        self.selected: Item | None = None
        self.metric_page: str | None = None
        self.detail_page: tuple[str, str] | None = None
        self.redaction = Redaction()
        self.details_wanted = True
        self.detail_lookup = "idle"          # idle | loading | error
        self.detail_error = ""
        self._sidebar_hidden_for_details = False
        self._mapped = False
        self._drawn_tier = self.tier
        self._render_key: tuple = ()
        self._rendered_snapshot: Snapshot | None = None
        self._options_popover: Gtk.Popover | None = None

        self._build_shell()
        self._render()
        self.connect("map", self._mapped_changed(True))
        self.connect("unmap", self._mapped_changed(False))
        self.connect("close-request", self._close)
        self.tier_watch.connect("tier-changed", self._tier_changed)
        self._schedule_poll()

    # -- construction ------------------------------------------------------

    def _build_shell(self) -> None:
        self.sidebar = NavigationSidebar(variant="resources")
        self.sidebar.set_name("juno-sidebar")
        self.sidebar.list.connect("row-activated", self._place_activated)
        self.views_host = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.views_host.set_name("juno-views")
        self.sidebar.append_header(self.views_host)
        self.foot = self._make_foot()
        self.sidebar.append_footer(self.foot)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.islands: dict[str, Island] = {}
        self.scrolls: dict[str, ScrollView] = {}
        self.clamps: dict[str, Adw.Clamp] = {}
        for page in PAGES:
            island = Island()
            island.set_hexpand(True)
            island.set_vexpand(True)
            # A readable measure, not the whole window. Adw.Clamp only works
            # when children can shrink, which text()/facts() now allow. Keep
            # it: set_child() on the scroll would replace the clamp entirely.
            clamp = Adw.Clamp(maximum_size=820, tightening_threshold=820)
            scroll = ScrollView(clamp)
            Gtk.ScrolledWindow.set_overlay_scrolling(scroll, False)
            island.append(scroll)
            self.stack.add_named(island, page.key)
            self.islands[page.key] = island
            self.scrolls[page.key] = scroll
            self.clamps[page.key] = clamp
        self.stack.set_visible_child_name(self.place)

        self.host = ToastHost(self.stack)
        self.host.set_hexpand(True)
        self.host.set_vexpand(True)
        self.center = ActionCenter().attach(self.host)
        self.details = DetailsPane("Details", on_close=self._details_closed)
        self.details.set_name("juno-details")
        self.details.set_size_request(320, -1)

        main = Gtk.Box(hexpand=True, vexpand=True)
        main.append(self.host)
        main.append(self.details)
        body = Gtk.Box(hexpand=True, vexpand=True)
        body.append(self.sidebar)
        body.append(main)
        self.sidebar_toggle = SidebarToggle(self.sidebar, drawer_below=901)
        # The toggle lives in the title row, including on a phone (F9 also works).
        self.set_leading(self.sidebar_toggle)
        self.set_body(body)

    @property
    def busy(self) -> bool:
        return (self._refresh_progress is not None or
                getattr(self, "_lookup_progress", None) is not None)

    @property
    def phone(self) -> bool:
        return self._drawn_tier == "phone"

    @property
    def sidebar_width(self) -> int:
        """Committed width of the sidebar column, or zero when it is a drawer."""
        if self.phone or not self.sidebar_toggle.shown:
            return 0
        return self.sidebar.get_width() or 248

    @property
    def content_width(self) -> int:
        """Width left for the island once the current chrome is paid for."""
        width = self.get_width() or int(os.environ.get("JUNO_WIDTH", "1180"))
        width -= self.sidebar_width
        if self.selected and self.details_wanted and not self.phone:
            width -= self.details.get_width() or 320
        return max(320, width)

    @property
    def content_narrow(self) -> bool:
        """Reflow facts and margins when the island itself is squeezed."""
        return self.phone or self.content_width < 720

    def _make_foot(self) -> SidebarFoot:
        """The search/filter foot belongs to the current place."""
        page = next(p for p in PAGES if p.key == self.place)
        if self.query.filter not in {f[0] for f in page.filters}:
            self.query = self.query.with_filter("all")
        if self.place not in LOG_PLACES:
            self.query = self.query.with_view("all").with_predicates(())
        field = _SearchField("Search", self._search, self._open_search_options)
        foot = SidebarFoot(
            search=field,
            filters=page.filters, filter=self.query.filter, on_filter=self._filter,
            add=("Refresh", "refresh-cw", lambda: self.refresh(force=True)),
        )
        foot.set_name("juno-foot")
        if self.query.text and foot.entry is not None:
            foot.entry.set_text(self.query.text)
        return foot

    def _rebuild_foot(self) -> None:
        old = self.foot
        self._close_search_options()
        self.foot = self._make_foot()
        self.sidebar.footer.remove(old)
        self.sidebar.append_footer(self.foot)

    def _apply_identity_icon(self) -> None:
        """Point the LumaUI identity pill at our own icon in local runs.

        LumaUI resolves the header icon from an installed desktop entry or icon
        theme. A Flatpak provides both; a source-tree run has neither, so the
        corner falls back to the generic glyph until we set it here.
        """
        content = self.identity.get_child()
        tile = content.get_first_child() if content is not None else None
        image = tile.get_first_child() if tile is not None else None
        if isinstance(image, Gtk.Image):
            image.set_from_file(str(icon_path(APP_ID + ".svg")))

    @staticmethod
    def _style_path() -> str:
        return str(data_path("juno.css"))

    # -- rendering ---------------------------------------------------------

    def _render(self, *, refresh: bool = False) -> None:
        key = (self.place, self.query, self._drawn_tier, self.metric_page,
               self.detail_page,
               (self.selected.kind, self.selected.key) if self.selected else None)
        if (refresh and key == self._render_key and
                self.snapshot.visible_equal(self._rendered_snapshot, scope=self.place)):
            return  # nothing the active place can show changed; touch no widgets
        # Before the window is mapped, self.tier may still be the opening tier.
        # Use the allocated (or declared) width so the first paint is right.
        width = self.get_width() or int(os.environ.get("JUNO_WIDTH", "1180"))
        self._drawn_tier = ("phone" if width < 560 else
                            "compact" if width < 901 else "regular")
        narrow = self.content_narrow
        if narrow != getattr(self, "_rendered_narrow", None):
            clear_list_cache()
            self._rendered_narrow = narrow
        self._sidebar()
        page = next(p for p in PAGES if p.key == self.place)
        content = (self._detail_view(page) if self.detail_page else
                   page.render(self.snapshot, self.query, self.selected))
        self._tune_margins(content)
        self.clamps[self.place].set_child(content)
        self.stack.set_visible_child_name(self.place)
        self._details()
        self._bar()
        self._render_key = key
        self._rendered_snapshot = self.snapshot

    def _tune_margins(self, content: Gtk.Widget) -> None:
        narrow = self.content_narrow
        margin = 12 if narrow else 24
        for prop in ("margin-start", "margin-end", "margin-top"):
            content.set_property(prop, margin)
        content.set_property("margin-bottom", 72 if self.phone else 96)

    def _sidebar(self) -> None:
        self.sidebar.clear()
        counts = {
            "overview": len(self.snapshot.resources),
            "units": len(self.snapshot.units),
            "logs": len(self.snapshot.patterns),
            "logs-timeline": len(self.snapshot.logs),
            "apps": len(self.snapshot.apps),
            "sources": len(self.snapshot.sources),
        }
        for item in PAGES:
            row = SidebarRow(item.title, lead=RowLead.icon(item.icon),
                             trail=counts.get(item.key, 0))
            row.place_key = item.key
            if item.key == self.place:
                self.sidebar.list.select_row(row)
            self.sidebar.append_row(row)
        # The list sits close to the sidebar's rounded top edge; give the
        # first row's selected chip room so it is not shaved off (worst in the
        # phone drawer, but visible on the desktop too).
        self.sidebar.list.set_margin_top(1)
        if self.foot.entry is not None and self.foot.entry.get_text() != self.query.text:
            self.foot.entry.set_text(self.query.text)
        self._views()

    def _views(self) -> None:
        """Pin a collapsible Views group above the places list on log places."""
        host = self.views_host
        while child := host.get_first_child():
            host.remove(child)
        visible = self.place in LOG_PLACES
        host.set_visible(visible)
        if not visible:
            return
        counts = view_counts(self.raw_snapshot.logs, self.query)
        body = column(2)
        for key, label, icon_name in VIEWS:
            body.append(PanelRow(
                label, icon=icon_name, count=counts[key],
                current=self.query.view == key,
                on_activate=lambda value=key: self._set_view(value)))
        body.append(text("Counts are records in this range and search.",
                         "caption", muted=True))
        section = collapsible_section(
            "Views", body, open=self.views_open, on_toggle=self._set_views_open)
        section.add_css_class("juno-sidebar-views")
        host.append(section)

    def _set_views_open(self, opened: bool) -> None:
        self.views_open = opened

    def _detail_view(self, page: Page) -> Gtk.Widget:
        """The in-island detail page shared by every place on the phone tier."""
        subtitle, actions = page.header(self.snapshot, self.selected)
        view = column(14)
        view.append(page_header(self.trail, subtitle=subtitle, actions=actions,
                                active=self.selected is not None))
        view.append(self.detail_body(page))
        return view

    def detail_body(self, page: Page) -> Gtk.Widget:
        """Facts or an honest state for the selection, shared by the pane and phone page."""
        if self.selected is None or not self.details_wanted:
            return TypeLabel("Nothing selected", role="body")
        if self.detail_lookup == "loading":
            return ListEmptyState("Looking up details…")
        if self.detail_lookup == "error":
            return EmptyState(
                "Couldn't load details",
                self.detail_error or "The source did not answer in time.",
                lumaui_icon("circle-alert"),
                primary=("Retry", self.retry_details), compact=True)
        return page.details(self.snapshot, self.selected)

    def _details(self) -> None:
        page = next(p for p in PAGES if p.key == self.place)
        holder = self.details.body
        while (child := holder.get_first_child()) is not None:
            holder.remove(child)
        holder.append(self.detail_body(page))
        if self.selected is None or not self.details_wanted:
            self.details.show(open=False, subject=None)
        else:
            self.details.show(open=True, subject=(self.selected.kind, self.selected.key))
        self.details.set_visible(bool(self.selected) and not self.phone)

    def _pause_action(self) -> BarAction:
        if self.poll.paused:
            return BarAction("play", "Live", on_activate=self._toggle_pause, primary=True)
        return BarAction("pause", "Pause", on_activate=self._toggle_pause)

    def _chip_tooltip(self, chip: BarChip, label: str) -> None:
        for widget in descendants(self.center):
            if getattr(widget, "bar_item", None) is chip:
                widget.set_tooltip_text(label)
                return

    def _bar(self) -> None:
        more = [BarAction("search", "Search", on_activate=self._open_search)]
        chip: BarChip | None = None
        if self.selected is not None:
            # With a selection, the bar is about that item. Everything about
            # the place instead moves under ⋯.
            chip = BarChip(self.selected.title, on_dismiss=self.deselect)
            actions = [
                chip,
                self._pause_action(),
                BarAction("copy", "Copy details", on_activate=self.copy_details,
                          primary=True),
                BarAction("download", "Export snapshot", key="export", panel=self._export_panel),
            ]
            more.extend((
                BarAction("refresh-cw", "Refresh",
                          on_activate=lambda: self.refresh(force=True)),
                BarAction("list-filter", "Filter", key="filter", panel=self._filter_panel),
            ))
        else:
            actions = [
                BarAction("refresh-cw", "Refresh",
                          on_activate=lambda: self.refresh(force=True), primary=True),
                BarAction("list-filter", "Filter", key="filter", panel=self._filter_panel),
            ]
            if self.place in ("logs-timeline", "logs"):
                actions.extend((
                    BarAction("clock", "Range", key="range", panel=self._range_panel),
                    BarAction("cpu", "Boot", key="boot", panel=self._boot_panel),
                ))
            actions.extend((
                BarAction("download", "Export", key="export", panel=self._export_panel),
                BarAction("copy", "Copy summary", on_activate=self.copy),
                self._pause_action(),
            ))
        self.center.show_bar(actions, more=tuple(more))
        if chip is not None:
            self._chip_tooltip(chip, self.selected.title)

    def _filter_panel(self) -> Gtk.Widget:
        page = next(p for p in PAGES if p.key == self.place)
        rows = []
        for key, label, glyph in page.filters:
            rows.append(PanelRow(label, icon=glyph, current=self.filter == key,
                                 on_activate=lambda k=key: self._filter(k)))
        return panel_list(rows, label="Filter")

    def _range_row(self, key: str, label: str, glyph: str, *, on_pick) -> PanelRow:
        return PanelRow(label, icon=glyph, current=self.query.range == key,
                        on_activate=lambda: on_pick(key))

    def _range_panel(self) -> Gtk.Widget:
        rows = [self._range_row(key, label, glyph, on_pick=self._set_range)
                for key, label, glyph in RANGE_PRESETS]
        return panel_list(rows, label="Range")

    def _set_range(self, key: str) -> None:
        self.query = self.query.with_range(
            key or "all", now=time.time(), boot=self._selected_boot())
        self._rescope()

    def _close_search_options(self) -> None:
        popover = self._options_popover
        if popover is None:
            return
        self._options_popover = None
        popover.popdown()
        popover.unparent()

    def _open_search_options(self, button: Gtk.Button) -> None:
        self._close_search_options()
        popover = Gtk.Popover()
        popover.set_parent(button)
        popover.set_size_request(260, -1)
        active = self.query.predicates[0] if self.query.predicates else None
        field_rows = [PanelRow("Any field", current=active is None,
                               on_activate=lambda: self._set_search_field(""))]
        for key, label, _journal in SEARCH_FIELDS:
            field_rows.append(PanelRow(
                label, current=active is not None and active.field == key,
                on_activate=lambda selected=key: self._set_search_field(selected)))
        match_rows = [PanelRow(label, current=active is not None and active.match == mode,
                               on_activate=lambda selected=mode: self._set_search_match(selected))
                      for mode, label in MATCH_METHODS.items()]

        def pick_range(key: str) -> None:
            self._set_range(key)
            self._close_search_options()

        range_rows = [self._range_row(key, label, glyph, on_pick=pick_range)
                      for key, label, glyph in RANGE_PRESETS]
        body = column(8)
        body.append(panel_list(field_rows, label="Field"))
        body.append(panel_list(match_rows, label="Match"))
        body.append(panel_list(range_rows, label="Range"))
        body.append(text(case_hint(), "caption", muted=True, wrap=True))
        body.append(PanelRow("Clear search", icon="x", on_activate=self._clear_search))
        popover.set_child(body)
        self._options_popover = popover
        popover.popup()

    def _set_search_field(self, field: str) -> None:
        active = self.query.predicates[0] if self.query.predicates else None
        match = active.match if active else "contains"
        if field:
            predicate = FieldPredicate(field, match, self.query.text)
            self.query = self.query.with_predicates((predicate,))
        else:
            self.query = self.query.with_predicates(())
        self._close_search_options()
        self._rebuild_foot()
        self._rescope()

    def _set_search_match(self, match: str) -> None:
        field = self.query.predicates[0].field if self.query.predicates else "message"
        predicate = FieldPredicate(field, match, self.query.text)
        self.query = self.query.with_predicates((predicate,))
        self._close_search_options()
        self._rebuild_foot()
        self._rescope()

    def _clear_search(self) -> None:
        self.query = Query()
        self._close_search_options()
        self._rebuild_foot()
        self._rescope()

    def _boot_panel(self) -> Gtk.Widget:
        """Recent boots discovered from the current read window, newest first."""
        ranges = boot_ranges(self.snapshot.logs)
        shown = ranges[:BOOT_RANGE_LIMIT]
        rows = [PanelRow("Unscoped · all boots", icon="list",
                         current=not self.query.boot_id,
                         on_activate=lambda: self._set_boot(""))]
        for boot in shown:
            rows.append(PanelRow(
                boot_range_label(boot, self.snapshot.boot_id), icon="cpu",
                current=self.query.boot_id == boot.boot_id,
                on_activate=lambda b=boot: self._set_boot(b.boot_id)))
        panel = column(6)
        panel.append(panel_list(rows, label="Boot"))
        note = cap_note(len(shown), len(ranges), "boots")
        if note:
            panel.append(text(note, "caption", muted=True))
        return panel

    def _selected_boot(self) -> BootRange | None:
        return next((boot for boot in boot_ranges(self.snapshot.logs)
                     if boot.boot_id == self.query.boot_id), None)

    def _set_boot(self, boot_id: str) -> None:
        boot = next((b for b in boot_ranges(self.snapshot.logs)
                     if b.boot_id == boot_id), None)
        self.query = self.query.with_boot(boot_id, boot=boot)
        self._rescope()

    def _rescope(self) -> None:
        """Apply a range or boot change to the snapshot before re-rendering."""
        self.snapshot = scope_snapshot(self.raw_snapshot, self.query)
        self._render()
        self._note_activity()

    def _trail_changed(self, place: Place, _direction: str) -> None:
        self.metric_page = place.subject if place.view == "metric" else None
        self.detail_page = place.subject if place.view == "detail" else None
        self._render()

    def open_metric_page(self, key: str) -> None:
        from .pages.overview import LEADER_METRICS
        title = next((m[1] for m in LEADER_METRICS if m[0] == key), "Table")
        self.trail.open(Place("metric", title, key))

    def close_metric_page(self) -> None:
        self.trail.back()

    def _export_panel(self) -> Gtk.Widget:
        panel = column(10)
        panel.append(text("Redact on export", "caption", muted=True))
        for name, label in (
            ("boot_id", "Boot ID"),
            ("identifiers", "Machine & hardware IDs"),
            ("secrets", "Secrets & keys"),
            ("urls", "Log URLs"),
        ):
            check = Gtk.CheckButton(label=label)
            check.set_active(getattr(self.redaction, name))
            check.connect("toggled", self._redaction_toggled, name)
            panel.append(check)
        export = Gtk.Button(label="Export snapshot")
        export.connect("clicked", self._export_clicked)
        panel.append(export)
        return panel

    def _redaction_toggled(self, button: Gtk.CheckButton, name: str) -> None:
        setattr(self.redaction, name, button.get_active())

    def _export_clicked(self, _button: Gtk.Button) -> None:
        self.export()

    # -- actions -----------------------------------------------------------

    def _place_activated(self, _list: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        if hasattr(row, "place_key"):
            self._go_place(row.place_key)

    def _go_place(self, key: str) -> None:
        if key not in {p.key for p in PAGES}:
            return
        changed = key != self.place
        self.place = key
        self.metric_page = None
        self.detail_page = None
        self.trail.start(Place(key, next(p.title for p in PAGES if p.key == key)))
        self.selected = None
        self._cancel_refresh()
        self._clear_lookup()
        self._balance_chrome()
        if changed:
            self._rebuild_foot()
        self._render()
        if changed:
            self._note_activity()

    def show_place(self, key: str) -> None:
        self._go_place(key)

    def rerender(self) -> None:
        """Rebuild the current island after a page-level view control changes."""
        self._render()

    def _clear_lookup(self) -> None:
        self.detail_lookup = "idle"
        self.detail_error = ""
        progress = getattr(self, "_lookup_progress", None)
        if progress is not None:
            progress.finish()
            self._lookup_progress = None

    def _item_resolvable(self, item: Item) -> bool:
        """Whether the current snapshot holds the record this item points at."""
        snap = self.snapshot
        if item.kind == "unit":
            return (any(u.scope + ":" + u.name == item.key for u in snap.units) or
                    any(r.unit == item.key for r in snap.resources))
        if item.kind == "pattern":
            return any(p.template == item.key for p in snap.patterns)
        if item.kind == "app":
            return any(a.app_id == item.key for a in snap.apps)
        if item.kind == "source":
            return any(s.name == item.key for s in snap.sources)
        return True

    def _balance_chrome(self) -> None:
        """Give the island room when the details pane and sidebar both show.

        Below roughly 1280 px the three columns cannot all fit a readable
        content measure, so the sidebar yields while a selection is open and
        comes back when it closes. The drawer on smaller screens is unaffected.
        """
        if self.phone or not self.sidebar_toggle.shown:
            return
        width = self.get_width() or int(os.environ.get("JUNO_WIDTH", "1180"))
        sidebar = self.sidebar_width or 248
        cramped = bool(self.selected) and self.details_wanted and width < sidebar + 320 + 720
        if cramped and not self._sidebar_hidden_for_details:
            self._sidebar_hidden_for_details = True
            self.sidebar_toggle.set_active(False)
        elif not cramped and self._sidebar_hidden_for_details:
            self._sidebar_hidden_for_details = False
            self.sidebar_toggle.set_active(True)

    def select(self, item: Item) -> None:
        self.selected = item
        self.details_wanted = True
        self._clear_lookup()
        self._balance_chrome()
        if self.phone:
            self.trail.open(Place("detail", item.title, (item.kind, item.key)))
        if self._item_resolvable(item):
            self._render()
        else:
            self._start_lookup()

    def _start_lookup(self) -> None:
        """A missing record triggers a real fetch with a visible progress state."""
        if self.selected is None:
            return
        self.detail_lookup = "loading"
        self.detail_error = ""
        self._render()
        self._lookup_progress = Toast.progress(
            self.host, "Looking up details", count=self.selected.title)
        self.refresh(lookup=True, force=True)

    def retry_details(self) -> None:
        self._start_lookup()

    def deselect(self) -> None:
        self.selected = None
        self._clear_lookup()
        self._balance_chrome()
        if self.detail_page is not None and self.trail.back():
            return
        self._render()

    def _details_closed(self) -> None:
        self.details_wanted = False
        self.deselect()

    def _search(self, value: str) -> None:
        self.query = self.query.with_search_value(value)
        self._rescope()

    def _filter(self, key: str) -> None:
        self.query = self.query.with_filter(key)
        self._render()
        self._note_activity()

    def _set_view(self, key: str) -> None:
        self.query = self.query.with_view(key)
        self._rescope()

    def _toggle_pause(self) -> None:
        self.poll.set_paused(not self.poll.paused)
        if self.poll.paused:
            self._cancel_refresh()
        self._schedule_poll()
        self._bar()
        state = "Polling paused" if self.poll.paused else "Live polling resumed"
        Toast.show(self.host, state, kind="paused" if self.poll.paused else "done")

    def _open_search(self) -> None:
        self.sidebar_toggle.reveal() if hasattr(self.sidebar_toggle, "reveal") else None
        if self.foot.entry is not None:
            self.foot.entry.grab_focus()

    def _tier_changed(self, *_args) -> None:
        self._balance_chrome()
        self._render()

    def _mapped_changed(self, mapped: bool):
        def handler(*_args):
            self._mapped = mapped
            self.poll.set_mapped(mapped)
            self._schedule_poll()
            if mapped and not self.no_refresh and not self.poll.paused:
                self.refresh()
        return handler

    def _note_activity(self) -> None:
        self.poll.note_activity()
        self._schedule_poll()

    def _schedule_poll(self) -> None:
        if self._poll_source is not None:
            GLib.source_remove(self._poll_source)
            self._poll_source = None
        if self.closed or self.no_refresh or not self.poll.running:
            return
        self._poll_source = GLib.timeout_add_seconds(self.poll.interval, self._poll)

    def _poll(self) -> bool:
        self._poll_source = None
        if self.closed:
            return GLib.SOURCE_REMOVE
        if self.poll.running:
            self.refresh()
        self._schedule_poll()
        return GLib.SOURCE_REMOVE

    # -- data --------------------------------------------------------------

    def refresh(self, *, lookup: bool = False, force: bool = False) -> None:
        if lookup or force:
            self._note_activity()
        token = self.gate.request()
        if token is not None:
            self._launch(token, lookup=lookup, force=force)

    def _launch(self, token: int, *, lookup: bool, force: bool) -> None:
        previous = self.raw_snapshot if self.raw_snapshot.mode == "live" else None
        query = self.query

        def operation() -> Snapshot:
            # Call directly so D-Bus can activate the helper on first use.
            try:
                result = collect_via_helper()
            except Exception as error:  # noqa: BLE001 - fall back honestly
                fallback = self.collector.collect(
                    previous=previous, window=query.window(), force=force,
                    matches=query.predicates)
                result = with_helper_status(fallback, ok=False, detail=str(error))
            return scope_snapshot(result, query)

        if not lookup and self._refresh_progress is None:
            self._refresh_progress = Toast.progress(
                self.host, "Refreshing", count="live sources")
        self._current_future = self.executor.submit(operation)
        self._current_future.add_done_callback(
            lambda future: GLib.idle_add(self._finish, future, token, lookup, force))

    def _finish(self, future, token: int, lookup: bool, force: bool) -> bool:
        if self.closed:
            return GLib.SOURCE_REMOVE
        current, fresh = self.gate.resolve(token)
        self._hide_busy()
        try:
            result = future.result()
        except Exception as error:  # noqa: BLE001 - report, never crash the UI
            if current:
                if lookup:
                    self.detail_lookup = "error"
                    self.detail_error = str(error) or "The lookup timed out."
                    self._finish_lookup_progress()
                    self._render()
                else:
                    Toast.show(self.host, "Refresh failed: %s" % error, kind="error")
            if fresh is not None:
                self._launch(fresh, lookup=lookup, force=force)
            return GLib.SOURCE_REMOVE
        if current:
            self._apply(result, lookup=lookup)
        if fresh is not None:
            self._launch(fresh, lookup=lookup, force=force)
        return GLib.SOURCE_REMOVE

    def _apply(self, result: Snapshot, *, lookup: bool) -> None:
        before = self.snapshot
        self.raw_snapshot = result
        self.snapshot = scope_snapshot(result, self.query)
        if lookup:
            if self.selected is not None:
                if self._item_resolvable(self.selected):
                    self.detail_lookup = "idle"
                    self.detail_error = ""
                else:
                    self.detail_lookup = "error"
                    self.detail_error = "No matching record in the available sources."
            self._finish_lookup_progress()
        elif self.selected and not self._still_present():
            self.selected = None
            if self.detail_page is not None:
                self.trail.back()
        changed = not before.visible_equal(self.snapshot, scope=self.place)
        self.poll.record(changed)
        self._render(refresh=True)
        self._schedule_poll()
        if changed and not lookup:
            Toast.show(self.host, "Updated from live sources" if result.mode == "live"
                       else "Updated from available sources", kind="done")
        self.gate.applied += 1

    def _finish_lookup_progress(self) -> None:
        progress = getattr(self, "_lookup_progress", None)
        if progress is not None:
            progress.finish()
            self._lookup_progress = None

    def _hide_busy(self) -> None:
        if self._refresh_progress is not None:
            self._refresh_progress.finish()
            self._refresh_progress = None

    def _cancel_refresh(self) -> None:
        """Make every outstanding sample stale on close, place change or pause."""
        self.gate.cancel()
        self.gate.discarded += 1
        if self._current_future is not None:
            self._current_future.cancel()
            self._current_future = None
        self._hide_busy()

    def _still_present(self) -> bool:
        page = next(p for p in PAGES if p.key == self.place)
        return any(item.key == self.selected.key for item in
                   page.items(self.snapshot))

    def export(self) -> None:
        path = Path(GLib.get_user_data_dir()) / "juno" / "snapshot.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(
            self.raw_snapshot.to_dict(redact=True, choices=self.redaction), indent=2))
        Toast.show(self.host, "Redacted snapshot exported", kind="saved")

    def copy(self) -> None:
        health = self.snapshot.health
        summary = ("%s — %s: %d units, %d failed, %d restarts" %
                   (self.snapshot.identity.hostname or "Juno", health.label,
                    health.units_total, health.units_failed, health.restarts))
        self._clipboard(summary)
        Toast.show(self.host, "Summary copied", kind="copied")

    def copy_details(self) -> None:
        item = self.selected
        if item is None:
            return
        if item.kind == "entry":
            entry = find_entry(self.snapshot.logs, item.key)
            value = entry_copy_text(entry) if entry is not None else item.title
        else:
            lines = [item.title]
            if item.subtitle:
                lines.append(item.subtitle)
            if item.meta:
                lines.append(item.meta)
            value = "\n".join(lines)
        self._clipboard(value)
        Toast.show(self.host, "Details copied", kind="copied")

    @staticmethod
    def _clipboard(value: str) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set_text(value)

    def _close(self, *_args) -> bool:
        self.closed = True
        self._cancel_refresh()
        if self._poll_source is not None:
            GLib.source_remove(self._poll_source)
            self._poll_source = None
        self.executor.shutdown(wait=False, cancel_futures=True)
        clear_list_cache()
        global _ACTIVE
        _ACTIVE = None
        return False
