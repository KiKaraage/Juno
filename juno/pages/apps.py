"""Apps: installed Flatpaks, live scopes and session footprints."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
from luma_appkit import Card, CountBadge, Disclosure, ListEmptyState  # noqa: E402

from ..derive import started_in_boot  # noqa: E402
from ..model import AppFootprint, Query, Snapshot  # noqa: E402
from ..states import HeaderAction, header_subtitle, match_method_label  # noqa: E402
from ..widgets import (Item, cap_footer, column, facts,  # noqa: E402
                       format_bytes, format_ns, format_seconds, format_time,
                       heading, item_row, leader, leader_header, leader_widths,
                       pill, row, select_list, text, widen_limit)
from .base import (Page, copy_details_action, note, refresh_action,  # noqa: E402
                   show_logs_action)


class AppsPage(Page):
    key = "apps"
    title = "Apps"
    icon = "grid-2x2"
    filters = (("all", "Everything", "list"),
               ("running", "Running", "check"),
               ("errors", "With errors", "triangle-alert"))
    INSTALLED_LIMIT = 20
    DESKTOP_LIMIT = 20

    def __init__(self) -> None:
        self._installed_open = False
        self._desktop_open = False
        self._limits: dict[str, int] = {}

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("apps", snapshot)
        actions = [refresh_action(), copy_details_action(item is not None)]
        if item is not None and item.kind == "app":
            actions.append(show_logs_action())
        return subtitle, tuple(actions)

    @staticmethod
    def _tone(app: AppFootprint) -> str:
        if app.errors:
            return "bad"
        if app.running:
            return "good"
        return "off"

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        result = []
        for app in snapshot.apps:
            if query.filter == "running" and not app.running:
                continue
            if query.filter == "errors" and not app.errors:
                continue
            if query.filter == "attention" and not (app.running or app.errors):
                continue
            if not query.matches(app.app_id, app.name, app.scope):
                continue
            result.append(Item("app", app.app_id, app.name or app.app_id, app.app_id,
                               format_bytes(app.memory_peak) if app.memory_peak else "—",
                               self._tone(app), data=app))
        return result

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        active = [a for a in snapshot.apps if a.running]
        top = sorted(active, key=lambda a: a.memory_peak, reverse=True)[:6]
        section = column(6)
        section.append(heading("Active apps", len(active)))
        if len(active) > len(top):
            section.append(text("Showing top %d by memory" % len(top),
                                "caption", muted=True))
        if top:
            peak = max(a.memory_peak for a in top) or 1
            peak_text = format_bytes(peak)
            values = {a.app_id: a.memory_peak for a in top}
            shown = [format_bytes(values[a.app_id]) for a in top]
            widths = leader_widths([a.name or a.app_id for a in top], shown,
                                   [peak_text])
            key = "apps-active"
            section.append(select_list(
                [Item("app", a.app_id, a.name or a.app_id, a.app_id,
                      format_bytes(values[a.app_id])) for a in top],
                self._pick,
                lambda item: leader(item.title, item.meta,
                                    values.get(item.key, 0) / peak,
                                    peak=peak_text, tone="good", key=key,
                                    widths=widths),
                key=key, empty_text=note("list", snapshot),
                header=leader_header(widths)))
        else:
            section.append(ListEmptyState("No active apps in this snapshot."))
        page.append(Card(child=section))

        opened = started_in_boot(snapshot.apps, snapshot.boots, snapshot.boot_id)
        section = column(6)
        section.append(heading("Opened during this boot", len(opened)))
        recent = sorted(opened, key=lambda a: -a.started)[:6]
        if recent:
            for app in recent:
                line = row(10)
                line.append(text(format_time(app.started), "caption", muted=True))
                line.append(text(app.name or app.app_id, "row-title"))
                line.set_hexpand(True)
                if app.wall_seconds:
                    line.append(text(format_seconds(app.wall_seconds), "caption", muted=True))
                line.append(CountBadge(app.errors, attention=bool(app.errors)))
                section.append(line)
        else:
            boot = next((b for b in snapshot.boots if b.boot_id == snapshot.boot_id), None)
            section.append(ListEmptyState(
                "No app starts recorded in this boot." if boot and boot.kernel_start
                else "Boot times are unavailable in this snapshot."))
        page.append(Card(child=section))

        items = self.items(snapshot, query)
        flatpak = [item for item in items if item.data.source == "flatpak"]
        desktop = [item for item in items if item.data.source == "desktop"]
        page.append(Disclosure(
            "Installed Flatpak apps (%d)" % len(flatpak),
            content=self._listing(snapshot, flatpak, "apps-installed",
                                  self.INSTALLED_LIMIT),
            form="card", expanded=self._installed_open,
            on_toggled=self._set_installed_open))

        page.append(Disclosure(
            "Desktop apps (%d)" % len(desktop),
            content=self._listing(snapshot, desktop, "apps-desktop",
                                  self.DESKTOP_LIMIT),
            form="card", expanded=self._desktop_open,
            on_toggled=self._set_desktop_open))
        note_label = text(
            "Ordinary desktop entries are linked to a running process or "
            "systemd scope on a best-effort basis. The match method is shown "
            "in details; unmatched entries have no footprint.",
            "caption", muted=True, wrap=True)
        note_label.set_hexpand(True)
        note_label.label.set_hexpand(True)
        page.append(note_label)
        return page

    def _listing(self, snapshot: Snapshot, items: list[Item],
                 key: str, limit: int) -> Gtk.Widget:
        """A bounded app list with an honest cap note and a widen control."""
        limit = self._limits.get(key, limit)
        shown = items[:limit]
        body = column(4)
        body.append(select_list(shown, self._pick, item_row, label="Apps",
                                key=key, empty_text=note("list", snapshot)))
        footer = cap_footer(
            widen_limit(self._limits, key, limit, len(items)),
            remaining=len(items) - len(shown))
        if footer is not None:
            body.append(footer)
        return body

    def _set_installed_open(self, opened: bool) -> None:
        self._installed_open = opened

    def _set_desktop_open(self, opened: bool) -> None:
        self._desktop_open = opened

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.open_detail(item)

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "app":
            body.append(text("No app on this page.", "body", muted=True))
            return body
        app = next((a for a in snapshot.apps if a.app_id == item.key), None)
        if app is None:
            return body
        try:
            from ..icons import app_icon_image
            img = app_icon_image(app.icon or "", app.app_id, size=64)
            if img is not None:
                img.set_pixel_size(64)
                img.set_halign(Gtk.Align.START)
                body.append(img)
        except Exception:
            pass
        state = pill("Running" if app.running else "Not running",
                     "good" if app.running else "off")
        body.append(state)
        body.append(Card(child=facts([
            ("Source", "Flatpak" if app.source == "flatpak" else "Desktop file"),
            ("Match method", match_method_label(app.match_method, app.source)),
            ("Application ID", app.app_id),
            *([("Exec", app.exec_cmd or "—")] if app.source == "desktop" else []),
            ("Scope", app.scope or "—"),
            ("CPU since boot", format_ns(app.cpu_ns)),
            ("CPU peak session", format_ns(app.cpu_peak_ns)),
            ("Memory current", format_bytes(app.memory_current)),
            ("Memory peak", format_bytes(app.memory_peak)),
            ("IO read", format_bytes(app.io_read_bytes)),
            ("Tasks", app.tasks),
            ("Started", format_time(app.started)),
            ("Last session", format_seconds(app.wall_seconds) if app.wall_seconds else "—"),
            ("Log errors", app.errors),
        ])))
        if app.source == "desktop" and not app.scope:
            body.append(text(
                "No single matching process or scope was found, so this entry "
                "has no CPU or memory footprint.",
                "caption", muted=True, wrap=True))
        return body
