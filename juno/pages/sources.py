"""Sources: which providers are live, partial, cached, demo or unavailable."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
from luma_appkit import Card  # noqa: E402

from ..model import Query, Snapshot, SourceStatus  # noqa: E402
from ..states import HeaderAction, header_subtitle, redaction_note  # noqa: E402
from ..widgets import (Item, column, facts, format_seconds,  # noqa: E402
                       heading, pill, row, select_list, text)
from .base import Page, busy, copy_details_action, note, refresh_action  # noqa: E402


class SourcesPage(Page):
    key = "sources"
    title = "Sources"
    icon = "database"
    filters = (("all", "Everything", "list"),
               ("running", "Available", "check"),
               ("errors", "Unavailable", "triangle-alert"))

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        subtitle = header_subtitle("sources", snapshot)
        return subtitle, (refresh_action(), copy_details_action(item is not None))

    @staticmethod
    def _tone(status: SourceStatus) -> str:
        if not status.ok and status.mode == "demo":
            return "off"
        if not status.ok:
            return "bad"
        return "good" if status.mode == "live" else "warn"

    @staticmethod
    def _sample_age(snapshot: Snapshot, status: SourceStatus) -> str:
        if not status.cached or not status.sampled_at:
            return ""
        age = max(0, (snapshot.taken or 0) - status.sampled_at)
        return format_seconds(age)

    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        result = []
        for status in snapshot.sources:
            if query.filter == "running" and not status.ok:
                continue
            if query.filter == "errors" and status.ok:
                continue
            if query.filter == "attention" and status.ok:
                continue
            if not query.matches(status.name, status.detail, status.mode):
                continue
            age = self._sample_age(snapshot, status)
            meta = status.mode.title() + (" · cached" if status.cached else "")
            if age:
                meta += " · %s old" % age
            result.append(Item("source", status.name, status.name, status.detail,
                               meta, self._tone(status)))
        return result

    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        page = column(14)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(24)
        page.set_margin_bottom(96)

        summary = column(6)
        label = heading("Data sources", len(snapshot.sources))
        tone = {"live": "good", "partial": "warn", "cached": "warn",
                "demo": "off", "unavailable": "off"}.get(snapshot.mode, "off")
        label.append(pill(snapshot.mode.title(), tone))
        if busy():
            label.append(pill("Refreshing", "busy"))
        summary.append(label)
        summary.append(text(
            "Live data is used where the sandbox and the host allow it. "
            "A missing provider is labelled, never filled with invented zeros.",
            "body", muted=True, wrap=True))
        if snapshot.mode == "cached":
            summary.append(text(
                "No source could be read now. This is the last saved snapshot; "
                "each provider keeps its sample age from that read.",
                "caption", muted=True, wrap=True))
        cached = [s for s in snapshot.sources if s.cached]
        if cached:
            summary.append(text(
                "%d slow provider(s) reuse their last good sample between reads. "
                "Health, counters and logs are never cached." % len(cached),
                "caption", muted=True, wrap=True))
        summary.append(text(redaction_note(), "caption", muted=True, wrap=True))
        page.append(Card(child=summary))

        section = column(6)
        section.append(heading("Providers"))
        section.append(select_list(self.items(snapshot, query), self._pick,
                                   self._source_row, label="Sources",
                                   key="sources-list", empty_text=note("list", snapshot)))
        page.append(Card(child=section))

        return page

    @staticmethod
    def _source_row(item: Item) -> Gtk.Widget:
        """A provider row with its full detail wrapped below the name."""
        line = column(4)
        line.add_css_class("juno-row-card")
        top = row(10)
        name = text(item.title, "row-title")
        name.set_hexpand(True)
        top.append(name)
        top.append(text(item.meta, "caption", muted=True))
        line.append(top)
        if item.subtitle:
            line.append(text(item.subtitle, "caption", muted=True, wrap=True))
        return line

    @staticmethod
    def _pick(item: Item) -> None:
        from ..window import active_window
        window = active_window()
        if window:
            window.open_detail(item)

    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        body = column(10)
        if item is None or item.kind != "source":
            body.append(text("No provider on this page.", "body", muted=True))
            return body
        status = next((s for s in snapshot.sources if s.name == item.key), None)
        if status is None:
            return body
        body.append(Card(child=facts([
            ("Name", status.name),
            ("Mode", status.mode),
            ("Available", status.ok),
            (status.noun.title(), status.count),
            ("Detail", status.detail),
            ("Snapshot mode", snapshot.mode),
            ("Sampled", "yes" if status.sampled else "no"),
            ("Bytes read", status.bytes_read),
            ("Cached", "yes" if status.cached else "no"),
            ("Sample age", self._sample_age(snapshot, status) or "—"),
        ])))
        return body
