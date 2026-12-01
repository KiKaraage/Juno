"""Juno's window shell: places, one island each, a bar and a trail detail page."""
from __future__ import annotations

import json
import os
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")

from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402
from luma_appkit import (  # noqa: E402
    ActionCenter, AppWindow, BarAction, BarChip, Command, CommandGroup,
    CommandRegistry, EmptyState, Island, ListEmptyState,
    NavigationSidebar, NavigationTrail, PanelRow, Place, RowLead,
    ScrollView, SidebarFoot, SidebarRow,
    SidebarToggle, Toast, ToastHost, TypeLabel, add_style_sheet, lumaui_icon,
    panel_list,
)

from . import APP_ID  # noqa: E402
from . import snapshot_cache  # noqa: E402
from .about import show_about  # noqa: E402
from .clipboard import write_text  # noqa: E402
from .collector import Collector, load_fixture  # noqa: E402
from .derive import (BOOT_RANGE_LIMIT, app_predicates, boot_ranges,  # noqa: E402
                     group_events, scope_snapshot, unit_for_entry,
                     unit_predicates)
from .host_client import collect_via_helper, with_helper_status  # noqa: E402
from .model import (MATCH_METHODS, RANGE_PRESETS, SEARCH_FIELDS,  # noqa: E402
                    AppFootprint, BootRange, EventGroup, FieldPredicate,
                    LogPattern, Query, ReadWindow, Redaction, Snapshot,
                    empty_snapshot, entry_copy_text, find_entry, health_copy_text)
from .paths import data_path, icon_path  # noqa: E402
from .poll import PollScheduler  # noqa: E402
from .refresh import RefreshGate  # noqa: E402
from .shortcuts import show_shortcuts  # noqa: E402
from .states import boot_range_label, cap_note, predicate_label  # noqa: E402
from .pages.apps import AppsPage  # noqa: E402
from .pages.hardware import HardwarePage  # noqa: E402
from .pages.base import Page  # noqa: E402
from .pages.events import EventsPage  # noqa: E402
from .pages.help import HelpPage  # noqa: E402
from .pages.log_timeline import LogsTimelinePage  # noqa: E402
from .pages.logs import LogsPage  # noqa: E402
from .pages.overview import OverviewPage  # noqa: E402
from .pages.sources import SourcesPage  # noqa: E402
from .pages.units import UnitsPage  # noqa: E402
from .widgets import (Item, clear_list_cache, column, descendants, page_header,  # noqa: E402
                      text)

PAGES: tuple[Page, ...] = (OverviewPage(), LogsTimelinePage(), EventsPage(),
                            LogsPage(), HardwarePage(), AppsPage(), UnitsPage(), SourcesPage(),
                            HelpPage())
BOTTOM_PLACES: frozenset[str] = frozenset({"sources", "help"})
_ACTIVE: weakref.ReferenceType[JunoWindow] | None = None


def active_window() -> JunoWindow | None:
    return _ACTIVE() if _ACTIVE is not None else None


class _SearchField(Gtk.Box):
    """Search entry with an options button; SidebarFoot reads its ``entry``."""

    def __init__(self, placeholder: str, on_search) -> None:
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
            Command("juno.shortcuts", "Keyboard Shortcuts", self._show_shortcuts,
                    "keyboard", shortcut=("F1",)),
            Command("juno.about", "About Juno", self._show_about, "info"),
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
        # Dev-only hooks: pin the bundled fixture so a selection survives a
        # capture. Normal launches start from the last good snapshot.
        self.no_refresh = os.environ.get("JUNO_NO_REFRESH") == "1"
        self.gate = RefreshGate()
        self._refresh_progress = None
        self._current_future = None
        self.poll = PollScheduler()
        self._poll_source: int | None = None
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="juno-io")
        self.collector = Collector()
        self.raw_snapshot: Snapshot
        self.last_good: Snapshot | None = None
        self._cache_saved_at = 0.0
        if self.no_refresh or os.environ.get("JUNO_FIXTURE"):
            self.raw_snapshot = load_fixture()
        else:
            self.last_good = snapshot_cache.load()
            self.raw_snapshot = (snapshot_cache.mark_cached(self.last_good)
                                 if self.last_good is not None else empty_snapshot())
        self.query = Query()
        self.snapshot: Snapshot = scope_snapshot(self.raw_snapshot, self.query)
        self.place = PAGES[0].key
        self.trail = NavigationTrail(
            Place(self.place, PAGES[0].title), on_change=self._trail_changed)
        self.detail_item: Item | None = None
        self._drill_return: tuple[str, Item | None, str, str] | None = None
        self.metric_page: str | None = None
        self.boot_analysis: str | None = None
        self.detail_page: tuple[str, str] | None = None
        self._return_scroll: float | None = None
        self._scroll_restore_gen = 0
        self.redaction = Redaction()
        self.detail_lookup = "idle"          # idle | loading | error
        self.detail_error = ""
        self._mapped = False
        self._drawn_tier = self.tier
        self._render_key: tuple = ()
        self._rendered_snapshot: Snapshot | None = None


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
        self.bottom_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.bottom_list.add_css_class("luma-navigation-list")
        self.bottom_list.add_css_class("juno-sidebar-bottom")
        self.bottom_list.set_name("juno-sidebar-bottom")
        self.bottom_list.connect("row-activated", self._place_activated)
        self.sidebar.footer.prepend(self.bottom_list)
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

        body = Gtk.Box(hexpand=True, vexpand=True)
        body.append(self.sidebar)
        body.append(self.host)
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
        """Width left for the island once the sidebar is paid for."""
        width = self.get_width() or int(os.environ.get("JUNO_WIDTH", "1180"))
        return max(320, width - self.sidebar_width)

    @property
    def content_narrow(self) -> bool:
        """Reflow facts and margins when the island itself is squeezed."""
        return self.phone or self.content_width < 720

    def _scroll_offset(self) -> float:
        """The island's current vertical scroll offset."""
        adj = Gtk.ScrolledWindow.get_vadjustment(self.scrolls[self.place])
        return adj.get_value()

    def _set_scroll_offset(self, value: float) -> None:
        adj = Gtk.ScrolledWindow.get_vadjustment(self.scrolls[self.place])
        adj.set_value(value)

    def _restore_scroll(self, scroll: ScrollView, value: float, gen: int,
                        attempts: int = 0) -> bool:
        """Apply a saved offset once the returned list has been allocated."""
        if gen != self._scroll_restore_gen:
            return GLib.SOURCE_REMOVE
        adj = Gtk.ScrolledWindow.get_vadjustment(scroll)
        bottom = max(0.0, adj.get_upper() - adj.get_page_size())
        if bottom >= value - 1 or attempts >= 20:
            adj.set_value(min(value, bottom))
            return GLib.SOURCE_REMOVE
        GLib.idle_add(self._restore_scroll, scroll, value, gen, attempts + 1)
        return GLib.SOURCE_REMOVE

    def _make_foot(self) -> SidebarFoot:
        """The search/filter foot belongs to the current place."""
        page = next(p for p in PAGES if p.key == self.place)
        if self.query.filter not in {f[0] for f in page.filters}:
            self.query = self.query.with_filter("all")
        field = _SearchField("Search", self._search)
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
               self.boot_analysis, self.detail_page,
               ((self.detail_item.kind, self.detail_item.key)
                if self.detail_item else None))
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
                   page.render(self.snapshot, self.query))
        self._tune_margins(content)
        self.clamps[self.place].set_child(content)
        self.stack.set_visible_child_name(self.place)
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
        while child := self.bottom_list.get_first_child():
            self.bottom_list.remove(child)
        for item in PAGES:
            row = SidebarRow(item.title, lead=RowLead.icon(item.icon))
            row.place_key = item.key
            if item.key in BOTTOM_PLACES:
                self.bottom_list.append(row)
                if item.key == self.place:
                    self.bottom_list.select_row(row)
            else:
                self.sidebar.append_row(row)
                if item.key == self.place:
                    self.sidebar.list.select_row(row)
        # The list sits close to the sidebar's rounded top edge; give the
        # first row's selected chip room so it is not shaved off (worst in the
        # phone drawer, but visible on the desktop too).
        self.sidebar.list.set_margin_top(1)
        if self.foot.entry is not None and self.foot.entry.get_text() != self.query.text:
            self.foot.entry.set_text(self.query.text)

    def _detail_view(self, page: Page) -> Gtk.Widget:
        """The one in-island detail page, used by every place on every tier."""
        subtitle, actions = page.header(self.snapshot, self.detail_item)
        view = column(14)
        view.append(page_header(
            self.trail, subtitle=subtitle, actions=actions,
            title=page.detail_title(self.detail_item) if self.detail_item else None))
        view.append(self._detail_body(page))
        return view

    def _detail_body(self, page: Page) -> Gtk.Widget:
        """Facts or an honest state for this page's subject."""
        if self.detail_item is None:
            return TypeLabel("Nothing selected", role="body")
        if self.detail_lookup == "loading":
            return ListEmptyState("Looking up details…")
        if self.detail_lookup == "error":
            return EmptyState(
                "Couldn't load details",
                self.detail_error or "The source did not answer in time.",
                lumaui_icon("circle-alert"),
                primary=("Retry", self.retry_details), compact=True)
        return page.details(self.snapshot, self.detail_item)

    def _pause_action(self) -> BarAction:
        if self.poll.paused:
            return BarAction("play", "Live", on_activate=self._toggle_pause, primary=True)
        return BarAction("pause", "Pause", on_activate=self._toggle_pause)

    def _chip_tooltip(self, chip: BarChip, label: str, *,
                      dismiss_label: str = "Clear") -> None:
        for widget in descendants(self.center):
            if getattr(widget, "bar_item", None) is chip:
                widget.set_tooltip_text(label)
                for child in descendants(widget):
                    if isinstance(child, Gtk.Button):
                        child.set_tooltip_text(dismiss_label)
                        child.update_property(
                            [Gtk.AccessibleProperty.LABEL], [dismiss_label])
                return

    def _more_export(self, label: str) -> BarAction:
        """The export key when it lives under ⋯ instead of the bar's row."""
        return BarAction("download", label,
                         on_activate=lambda: self.center.grow("export", self._export_panel))

    def _bar(self) -> None:
        """The bar is about the place, never about the detail page's subject."""
        more: list[object] = [BarAction("search", "Search", on_activate=self._open_search)]
        filter_chip: BarChip | None = None
        if self.query.predicates:
            filter_chip = BarChip(predicate_label(self.query), icon="list-filter",
                                  on_dismiss=self.clear_predicates)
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
        copy = BarAction("copy", "Copy summary", on_activate=self.copy)
        if self.content_narrow:
            more.extend((self._more_export("Export"), copy))
        else:
            actions.extend((
                BarAction("download", "Export", key="export", panel=self._export_panel),
                copy,
            ))
        actions.append(self._pause_action())
        if self._drill_return is not None:
            title = next((p.title for p in PAGES
                          if p.key == self._drill_return[0]), "Back")
            actions.insert(0, BarAction(
                "arrow-left", "Back to " + title, on_activate=self.back_from_drill))
        if filter_chip is not None:
            actions.insert(0, filter_chip)
        self.center.show_bar(actions, more=tuple(more))
        if filter_chip is not None:
            self._chip_tooltip(filter_chip, predicate_label(self.query),
                               dismiss_label="Clear filter")

    def _filter_panel(self) -> Gtk.Widget:
        page = next(p for p in PAGES if p.key == self.place)
        rows = []
        for key, label, glyph in page.filters:
            rows.append(PanelRow(label, icon=glyph, current=self.query.filter == key,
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
        self.refresh(force=True)

    def _clear_search(self) -> None:
        self.query = Query()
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
        # The device table reads one boot; a boot change needs a new read.
        self.refresh(force=True)

    def _rescope(self) -> None:
        """Apply a range or boot change to the snapshot before re-rendering."""
        self.snapshot = scope_snapshot(self.raw_snapshot, self.query)
        self._render()
        self._note_activity()

    def _trail_changed(self, place: Place, _direction: str) -> None:
        subpage = place.view in ("detail", "metric", "boot-analysis")
        was_subpage = self.metric_page is not None or self.detail_page is not None or self.boot_analysis is not None
        self._scroll_restore_gen += 1
        if subpage and not was_subpage:
            self._return_scroll = self._scroll_offset()
        self.metric_page = place.subject if place.view == "metric" else None
        self.boot_analysis = place.subject if place.view == "boot-analysis" else None
        self.detail_page = place.subject if place.view == "detail" else None
        if self.detail_page is None:
            self.detail_item = None
            self._clear_lookup()
        self._render()
        if subpage:
            self._set_scroll_offset(0)
        elif was_subpage:
            saved = self._return_scroll or 0
            self._return_scroll = None
            GLib.idle_add(self._restore_scroll, self.scrolls[self.place], saved,
                          self._scroll_restore_gen)

    def open_metric_page(self, key: str) -> None:
        from .pages.overview import LEADER_METRICS
        title = next((m[1] for m in LEADER_METRICS if m[0] == key), "Table")
        self.trail.open(Place("metric", title, key))

    def close_metric_page(self) -> None:
        self.trail.back()

    def open_boot_analysis(self) -> None:
        self.boot_analysis = "boot-analysis"
        self.trail.open(Place("boot-analysis", "Boot analysis", "boot-analysis"))

    def close_boot_analysis(self) -> None:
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
        was_refreshing = self._current_future is not None and not self._current_future.done()
        changed = key != self.place
        self.place = key
        self.metric_page = None
        self.boot_analysis = None
        self.detail_page = None
        self._return_scroll = None
        self._scroll_restore_gen += 1
        self.trail.start(Place(key, next(p.title for p in PAGES if p.key == key)))
        self.detail_item = None
        if was_refreshing:
            self.gate.cancel()
            self.gate.discarded += 1
            if self._current_future is not None:
                self._current_future.cancel()
                self._current_future = None
            self._hide_busy()
        self._clear_lookup()
        if changed:
            self._rebuild_foot()
        self._render()
        self._set_scroll_offset(0)
        if changed:
            self._note_activity()
        if was_refreshing and not self.no_refresh:
            self.refresh(force=True)

    def show_place(self, key: str) -> None:
        self._go_place(key)

    def rerender(self) -> None:
        """Rebuild the current island after a page-level view control changes."""
        self._render()

    def rerender_and_read(self, window: ReadWindow | None = None) -> None:
        """Rebuild now, then read again so the window can supply new rows.

        A place that only shows a bounded slice of entries grows its slice in
        memory; the snapshot still holds what earlier reads merged, so the new
        slice is on screen before the slower read completes.
        """
        if window is not None:
            self.query = replace(self.query, since=window.since,
                                 until=window.until)
        self.snapshot = scope_snapshot(self.raw_snapshot, self.query)
        self._render()
        self.refresh(force=True)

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
            return any(p.identity == item.key for p in snap.patterns)
        if item.kind == "app":
            return any(a.app_id == item.key for a in snap.apps)
        if item.kind == "source":
            return any(s.name == item.key for s in snap.sources)
        return True

    def open_detail(self, item: Item) -> None:
        """Open one detail page for the item, on every tier."""
        self.detail_item = item
        self._clear_lookup()
        self.trail.open(Place("detail", item.title, (item.kind, item.key)))
        if self._item_resolvable(item):
            self._render()
        else:
            self._start_lookup()

    def _start_lookup(self) -> None:
        """A missing record triggers a real fetch with a visible progress state."""
        if self.detail_item is None:
            return
        self.detail_lookup = "loading"
        self.detail_error = ""
        self._render()
        self._lookup_progress = Toast.progress(
            self.host, "Looking up details", count=self.detail_item.title)
        self.refresh(lookup=True, force=True)

    def retry_details(self) -> None:
        self._start_lookup()

    def _search(self, value: str) -> None:
        self.query = self.query.with_search_value(value)
        self._rescope()

    def _filter(self, key: str) -> None:
        self.query = self.query.with_filter(key)
        # The bar's Filter panel and the sidebar picker are two doors to one
        # value; keep the picker's check in step when the panel chooses.
        self.foot.set_filter(key)
        self._render()
        self._note_activity()

    def clear_predicates(self) -> None:
        """Remove the active drill-down in one step, keeping range and search."""
        self.query = self.query.clear_predicates()
        self._render()
        self._note_activity()

    def _pattern_query(self, pattern: LogPattern) -> Query:
        """A stable ID narrows translated variants; text is the fallback."""
        query = (self.query
                 .without_predicates("unit", "template", "message_id")
                 .with_predicate("unit", pattern.unit, match="exact"))
        if pattern.key_method == "id" and pattern.key:
            return query.with_predicate("message_id", pattern.key)
        return query.with_predicate("template", pattern.template, match="exact")

    def filter_pattern(self, pattern: LogPattern) -> None:
        """Narrow every entry view to one global pattern without breaking grouping."""
        self.query = self._pattern_query(pattern)
        self._render()
        self._note_activity()

    def show_pattern_entries(self) -> None:
        """Jump from the grouped card to the raw records of that pattern."""
        item = self.detail_item
        if item is None or item.kind != "pattern":
            return
        pattern = (item.data if isinstance(item.data, LogPattern) else
                   next((p for p in self.snapshot.patterns if p.identity == item.key),
                        None))
        if pattern is None:
            return
        self.query = self._pattern_query(pattern)
        self._note_activity()
        self.show_place("logs-timeline")

    def show_event_entries(self) -> None:
        """Jump from one folded event to the records that produced it."""
        item = self.detail_item
        if item is None or item.kind != "event":
            return
        group = item.data
        if not isinstance(group, EventGroup):
            return
        query = self.query.without_predicates("unit", "template", "message_id")
        if group.unit:
            query = query.with_predicate("unit", group.unit, match="exact")
        query = query.with_predicate("template", group.template, match="exact")
        self.query = query
        self._note_activity()
        self.show_place("logs-timeline")

    def drill_to(self, key: str, predicates: tuple, *,
                 select: Item | None = None) -> None:
        """Switch place with one active predicate and a way back to the origin."""
        if self._drill_return is None:
            self._drill_return = (self.place, self.detail_item,
                                  self.query.text, self.query.filter)
        self.query = self.query.without_predicates(
            "unit", "template", "message_id", "identifier").with_text("").with_filter("all")
        for predicate in predicates:
            self.query = self.query.with_predicate(
                predicate.field, predicate.value, match=predicate.match)
        self._note_activity()
        self.show_place(key)
        if select is not None:
            self.open_detail(select)

    def back_from_drill(self) -> None:
        """Return to the place and detail subject the drill-down started from."""
        if self._drill_return is None:
            return
        key, item, text, filter_key = self._drill_return
        self._drill_return = None
        self.query = (self.query
                      .without_predicates("unit", "template", "message_id", "identifier")
                      .with_text(text).with_filter(filter_key))
        self._note_activity()
        self.show_place(key)
        if item is not None:
            self.open_detail(item)

    def show_logs_for_selection(self) -> None:
        """Carry the unit, app or hardware device into Logs Timeline.

        Hardware records live in the boot journal, not in the bounded window,
        so the drill carries the boot scope alongside the device predicate.
        Boot-scoped reads return every record from that boot, so iwlwifi boot
        records appear alongside wlp3s0 in Logs Timeline.
        """
        item = self.detail_item
        if item is None:
            return
        if item.kind == "unit":
            unit = next((u for u in self.snapshot.units
                         if u.scope + ":" + u.name == item.key), None)
            if unit is None:
                return
            self.drill_to("logs-timeline", unit_predicates(unit))
            return
        if item.kind == "app":
            app = (item.data if isinstance(item.data, AppFootprint) else
                   next((a for a in self.snapshot.apps if a.app_id == item.key), None))
            if app is None:
                return
            self.drill_to("logs-timeline", app_predicates(app))
            return
        if item.kind == "hardware":
            from .derive import hardware_predicates
            from .states import hardware_class as _hw_class
            groups: list = item.data if isinstance(item.data, list) and item.data else []
            if not groups:
                single = next((g for g in self.snapshot.hardware
                               if g.device == item.key), None)
                if single is None:
                    single = next((g for g in self.snapshot.hardware
                                   if _hw_class(g.device) == item.key), None)
                if single is None:
                    return
                groups = [single]
            first_pred = hardware_predicates(groups[0])
            predicates = first_pred
            for extra in groups[1:]:
                for pred in hardware_predicates(extra):
                    if pred not in predicates:
                        predicates = predicates + (pred,)
            scope = getattr(self.snapshot, "hardware_scope", None)
            boot_id = getattr(scope, "boot_id", "") if scope is not None else ""
            if not boot_id:
                boot_id = getattr(self.snapshot, "boot_id", "")
            boot_range = next((b for b in boot_ranges(self.snapshot.logs)
                                 if b.boot_id == boot_id), None) if boot_id and self.snapshot.logs else None
            clean = self.query.without_predicates(
                "unit", "template", "message_id", "identifier", "message").with_text("").with_filter("all")
            if boot_id:
                if boot_range is not None:
                    clean = clean.with_boot(boot_id, boot=boot_range)
                else:
                    clean = clean.with_boot(boot_id)
            if scope is not None and scope.first and scope.last:
                clean = replace(clean, since=scope.first, until=scope.last, range="boot")
            else:
                clean = replace(clean, range="boot" if boot_id else clean.range)
            for predicate in predicates:
                clean = clean.with_predicate(
                    predicate.field, predicate.value, match=predicate.match)
            self.query = clean
            self._drill_return = (self.place, self.detail_item,
                                  self.query.text, self.query.filter)
            self._note_activity()
            self.show_place("logs-timeline")
            self.refresh(force=True)
            return

    def show_unit_for_entry(self) -> None:
        """Carry a log entry back to the unit that actually emitted it."""
        item = self.detail_item
        if item is None or item.kind != "entry":
            return
        unit = unit_for_entry(find_entry(self.snapshot.logs, item.key),
                              self.snapshot.units)
        if unit is None:
            return
        target = next((candidate for candidate in
                       next(p for p in PAGES if p.key == "units").items(self.snapshot)
                       if candidate.key == unit.scope + ":" + unit.name), None)
        if target is not None:
            self.drill_to("units", (), select=target)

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

    def _show_about(self) -> None:
        show_about(self)

    def _show_shortcuts(self) -> None:
        show_shortcuts(self, self.commands)

    def _tier_changed(self, *_args) -> None:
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

    def _resolved(self, result: Snapshot) -> Snapshot:
        resolved = snapshot_cache.resolve(result, self.last_good)
        if resolved is result and snapshot_cache.usable(result):
            self.last_good = result
            self._save_cache(result)
        return resolved

    def _save_cache(self, snapshot: Snapshot) -> None:
        if time.time() - self._cache_saved_at < snapshot_cache.CACHE_INTERVAL:
            return
        if snapshot_cache.save(snapshot):
            self._cache_saved_at = time.time()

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

        if self.place != "help" and not lookup and self._refresh_progress is None:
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

    def _last_scoped_still_has_detail(self) -> bool:
        if self.last_good is None or self.detail_item is None:
            return False
        scoped = scope_snapshot(self.last_good, self.query)
        page = next((p for p in PAGES if p.key == self.place), None)
        if page is None:
            return False
        return any(it.key == self.detail_item.key for it in page.items(scoped))

    def _apply(self, result: Snapshot, *, lookup: bool) -> None:
        resolved = self._resolved(result)
        before = self.snapshot
        self.raw_snapshot = resolved
        self.snapshot = scope_snapshot(resolved, self.query)
        if lookup:
            if self.detail_item is not None:
                if self._item_resolvable(self.detail_item):
                    self.detail_lookup = "idle"
                    self.detail_error = ""
                elif self._last_scoped_still_has_detail():
                    self.detail_lookup = "idle"
                    self.detail_error = ""
                else:
                    self.detail_lookup = "error"
                    self.detail_error = "No matching record in the available sources."
            self._finish_lookup_progress()
        elif self.detail_item and not self._still_present():
            if self.detail_page is not None and self._last_scoped_still_has_detail():
                pass
            else:
                self.detail_item = None
                self._clear_lookup()
                if self.detail_page is not None:
                    self.trail.back()
        changed = not before.visible_equal(self.snapshot, scope=self.place)
        self.poll.record(changed)
        self._render(refresh=True)
        self._schedule_poll()
        if changed and not lookup and self.place != "help":
            label = ("Updated from live sources" if result.mode == "live" else
                     "Showing last saved data" if result.mode == "cached" else
                     "Updated from available sources")
            Toast.show(self.host, label, kind="done")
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
        return any(item.key == self.detail_item.key for item in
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

    def copy_health(self) -> None:
        self._clipboard(health_copy_text(self.snapshot))
        Toast.show(self.host, "Health details copied", kind="copied")

    def copy_details(self) -> None:
        item = self.detail_item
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
        write_text(value)

    def _close(self, *_args) -> bool:
        self.closed = True
        self._cancel_refresh()
        if self._poll_source is not None:
            GLib.source_remove(self._poll_source)
            self._poll_source = None
        if self.last_good is not None:
            snapshot_cache.save(self.last_good)
        self.executor.shutdown(wait=False, cancel_futures=True)
        clear_list_cache()
        global _ACTIVE
        _ACTIVE = None
        return False
