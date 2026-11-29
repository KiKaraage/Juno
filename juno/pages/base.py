"""Shared page contract and filtering."""
from __future__ import annotations

from abc import ABC, abstractmethod

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..model import Query, Snapshot  # noqa: E402
from ..states import HeaderAction, empty_text, log_unavailable  # noqa: E402
from ..widgets import Item  # noqa: E402

FILTERS = (
    ("all", "Everything", "list"),
    ("attention", "Needs attention", "circle-alert"),
    ("running", "Running", "check"),
    ("errors", "Errors", "triangle-alert"),
)


def matches(query: str, *fields: object) -> bool:
    needle = query.strip().lower()
    return not needle or any(needle in str(f or "").lower() for f in fields)


def refresh_action() -> HeaderAction:
    """The header's Refresh action, routed through the window's command path."""
    def run() -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.refresh(force=True)
    return HeaderAction("Refresh", "refresh-cw", run, tooltip="Refresh every source")


def copy_details_action(enabled: bool) -> HeaderAction:
    """Copy the detail page's subject, disabled without one."""
    def run() -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.copy_details()
    return HeaderAction("Copy details", "copy", run, enabled=enabled,
                        tooltip="Copy this record")


def view_entries_action() -> HeaderAction:
    """Jump from a pattern detail page to the raw records of that pattern."""
    def run() -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.show_pattern_entries()
    return HeaderAction("View entries", "list", run,
                        tooltip="Show the raw records of this pattern")


def event_entries_action() -> HeaderAction:
    """Jump from one folded event to the records that produced it."""
    def run() -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.show_event_entries()
    return HeaderAction("View entries", "list", run,
                        tooltip="Show the records behind this event")


def show_logs_action() -> HeaderAction:
    """Carry the unit or app on this detail page into the raw log place."""
    def run() -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.show_logs_for_selection()
    return HeaderAction("Show logs", "file-text", run,
                        tooltip="Show log records for this unit or app")


def unit_details_action() -> HeaderAction:
    """Carry a log entry back to the unit that emitted it."""
    def run() -> None:
        from ..window import active_window
        window = active_window()
        if window is not None:
            window.show_unit_for_entry()
    return HeaderAction("Unit details", "server", run,
                        tooltip="Open the page for the unit that emitted this record")


def busy() -> bool:
    from ..window import active_window
    window = active_window()
    return bool(window is not None and window.busy)


def note(kind: str, snapshot: Snapshot) -> str:
    scope = getattr(snapshot, "hardware_scope", None)
    source = ("demo" if snapshot.mode == "demo"
              else scope.source if scope is not None else "")
    return empty_text(kind, unavailable=log_unavailable(snapshot), busy=busy(),
                      source=source)


class Page(ABC):
    key: str
    title: str
    icon: str
    # The sidebar's filter picker is scoped to the place: a filter that means
    # nothing here must not be offered.
    filters: tuple[tuple[str, str, str], ...] = FILTERS

    @abstractmethod
    def items(self, snapshot: Snapshot, query: Query = Query()) -> list[Item]:
        """Selectable items for this place, already filtered."""

    def header(self, snapshot: Snapshot, item: Item | None
               ) -> tuple[str, tuple[HeaderAction, ...]]:
        """Subtitle and trailing actions for this place's in-island header."""
        return "", ()

    def detail_title(self, item: Item) -> str:
        """The detail header's title; a page may name its subject shorter."""
        return item.title

    @abstractmethod
    def render(self, snapshot: Snapshot, query: Query) -> Gtk.Widget:
        """The island's content for this place."""

    @abstractmethod
    def details(self, snapshot: Snapshot, item: Item | None) -> Gtk.Widget:
        """Facts about the detail page's subject."""
