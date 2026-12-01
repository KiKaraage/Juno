"""Apps: installed Flatpaks, live scopes and session footprints."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402
from luma_appkit import Card, CountBadge, Disclosure, Inset, ListEmptyState  # noqa: E402

from ..derive import started_in_boot  # noqa: E402
from ..model import AppFootprint, LogEntry, Query, Snapshot  # noqa: E402
from ..states import HeaderAction, header_subtitle, match_method_label  # noqa: E402
from ..widgets import (Item, cap_footer, column, facts,  # noqa: E402
                       format_bytes, format_ns, format_seconds, format_time,
                       heading, item_row, leader, leader_header, leader_widths,
                       pill, row, select_list, text, table_rows, widen_limit)
from .base import (Page, copy_details_action, note, refresh_action,  # noqa: E402
                   show_logs_action)


def _app_icon(item_or_app, size: int = 20):
    try:
        from ..icons import app_icon_image
        if isinstance(item_or_app, Item):
            data = getattr(item_or_app, "data", None)
            icon_val = getattr(data, "icon", "") if data is not None else ""
            app_id = getattr(data, "app_id", "") if data is not None else item_or_app.key
        else:
            icon_val = getattr(item_or_app, "icon", "")
            app_id = getattr(item_or_app, "app_id", "")
        img = app_icon_image(icon_val or "", app_id, size=size)
        if img is not None:
            img.set_pixel_size(size)
            img.set_valign(Gtk.Align.CENTER)
            return img
    except Exception:
        pass
    return None


def _app_log_entries(app: AppFootprint, logs: list[LogEntry],
                     *, limit: int = 20) -> list[LogEntry]:
    if not app.app_id:
        return []
    app_id = app.app_id.lower()
    scope = (app.scope or "").lower()
    matched: list[LogEntry] = []
    for entry in logs:
        unit = (entry.unit or "").lower()
        ident = (entry.identifier or "").lower()
        msg = (entry.message or "").lower()
        if scope and scope in unit:
            matched.append(entry)
        elif app_id and (app_id in unit or app_id in ident or app_id in msg):
            matched.append(entry)
    matched.sort(key=lambda e: -e.t)
    return matched[:limit]


def _group_app_logs(snapshot: Snapshot) -> list[tuple[AppFootprint, list[LogEntry]]]:
    groups: list[tuple[AppFootprint, list[LogEntry]]] = []
    for app in snapshot.apps:
        entries = _app_log_entries(app, snapshot.logs, limit=200)
        if entries:
            groups.append((app, entries))
    groups.sort(key=lambda pair: len(pair[1]), reverse=True)
    return groups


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
            total_mem = snapshot.identity.memory_bytes or 1
            currents = {a.app_id: a.memory_current for a in top}
            peaks = {a.app_id: max(a.memory_peak, a.memory_current, 1) for a in top}
            shown = [format_bytes(currents[a.app_id]) for a in top]
            peak_labels = [format_bytes(peaks[a.app_id]) for a in top]
            widths = leader_widths([a.name or a.app_id for a in top], shown, peak_labels)
            key = "apps-active"
            icon_map = {a.app_id: _app_icon(a, size=18) for a in top}
            items_for_list = [Item("app", a.app_id, a.name or a.app_id, a.app_id,
                                   format_bytes(currents[a.app_id]), data=a) for a in top]
            section.append(select_list(
                items_for_list,
                self._pick,
                lambda item: leader(item.title, item.meta,
                                    currents.get(item.key, 0) / total_mem,
                                    peak=format_bytes(peaks.get(item.key, 0)),
                                    tone="good", key=key,
                                    widths=widths,
                                    leading=icon_map.get(item.key)),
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
            inset = Inset(padding="list")
            inner = column(6)
            for app in recent:
                line = row(12)
                line.set_margin_top(2)
                line.set_margin_bottom(2)
                ic = _app_icon(app, size=20)
                if ic is not None:
                    line.append(ic)
                name_w = text(app.name or app.app_id, "row-title")
                name_w.set_hexpand(True)
                name_w.label.set_ellipsize(Pango.EllipsizeMode.END)
                line.append(name_w)
                line.set_hexpand(True)
                ts = text(format_time(app.started), "caption", muted=True)
                ts.set_size_request(72, -1)
                line.append(ts)
                dur_val = format_seconds(app.wall_seconds) if app.wall_seconds else "—"
                dur = text(dur_val, "caption", muted=True)
                dur.set_size_request(64, -1)
                line.append(dur)
                if app.errors:
                    line.append(CountBadge(app.errors, attention=True))
                inner.append(line)
            inset.append(inner)
            section.append(inset)
        else:
            boot = next((b for b in snapshot.boots if b.boot_id == snapshot.boot_id), None)
            section.append(ListEmptyState(
                "No app starts recorded in this boot." if boot and boot.kernel_start
                else "Boot times are unavailable in this snapshot."))
        page.append(Card(child=section))

        grouped_logs = _group_app_logs(snapshot)
        if grouped_logs:
            log_sec = column(6)
            log_sec.append(heading("Logs from apps in this boot", len(grouped_logs)))
            inset = Inset(padding="list")
            inner = column(6)
            for app, entries in grouped_logs[:8]:
                app_row = column(6)
                app_row.set_margin_top(4)
                app_row.set_margin_bottom(4)

                top_line = row(10)
                ic = _app_icon(app, size=20)
                if ic is not None:
                    top_line.append(ic)
                name_label = text(app.name or app.app_id, "row-title")
                name_label.label.set_ellipsize(Pango.EllipsizeMode.END)
                top_line.append(name_label)
                count_label = text("%d log%s" % (len(entries), "" if len(entries) == 1 else "s"),
                                   "caption", muted=True)
                top_line.append(count_label)
                top_line.set_hexpand(True)
                app_row.append(top_line)

                for le in entries[:5]:
                    snippet = (le.message or "").strip().replace("\n", " ")
                    if len(snippet) > 160:
                        snippet = snippet[:157] + "..."
                    log_line = text(snippet, "caption", muted=True)
                    log_line.set_hexpand(True)
                    log_line.label.set_ellipsize(Pango.EllipsizeMode.END)
                    log_line.set_margin_start(30)
                    app_row.append(log_line)
                if len(entries) > 5:
                    more = text("+%d more" % (len(entries) - 5), "caption", muted=True)
                    more.set_margin_start(30)
                    app_row.append(more)

                button = Gtk.Button()
                button.add_css_class("juno-app-log-row")
                button.set_child(app_row)
                button.connect("clicked", lambda _b, a=app: self._open_app(a))
                inner.append(button)
            inset.append(inner)
            log_sec.append(inset)
            if len(grouped_logs) > 8:
                log_sec.append(text("Showing 8 of %d apps with logs" % len(grouped_logs),
                                    "caption", muted=True))
            page.append(Card(child=log_sec))

        items = self.items(snapshot, query)
        flatpak = [item for item in items if item.data.source == "flatpak"]
        desktop = [item for item in items if item.data.source == "desktop"]
        page.append(Disclosure(
            "Flatpak apps (%d)" % len(flatpak),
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

    @staticmethod
    def _open_app(app: AppFootprint) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            item = Item("app", app.app_id, app.name or app.app_id, app.app_id,
                        "", "", data=app)
            window.open_detail(item)

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "app":
            body.append(text("No app on this page.", "body", muted=True))
            return body
        app = next((a for a in snapshot.apps if a.app_id == item.key), None)
        if app is None:
            try:
                from ..window import active_window as _aw
                win = _aw()
                lg = win.last_good if win is not None else None
                if lg is not None:
                    app = next((a for a in lg.apps if a.app_id == item.key), None)
                    if app is not None:
                        body.append(text("Showing last saved details; live source transiently empty.",
                                        "caption", muted=True, wrap=True))
            except Exception:
                app = None
        if app is None:
            return body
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

        entries = _app_log_entries(app, snapshot.logs, limit=500)
        if entries:
            log_section = column(6)
            log_section.append(heading("Logs", len(entries)))
            cols = [("Time", 72, "caption"), ("Level", 48, "caption"), ("Message", 240, "row-wrap")]
            rows = []
            for e in entries:
                level = "ERROR" if e.error else "INFO"
                rows.append([format_time(e.t), level, e.message[:300]])
            log_section.append(table_rows(cols, rows))
            body.append(Card(child=log_section))
        else:
            empty = column(4)
            empty.append(heading("Logs", 0))
            empty.append(text("No log records matched this app in the current read window.",
                              "caption", muted=True, wrap=True))
            body.append(Card(child=empty))
        return body
