"""Shared page contract and filtering."""
from __future__ import annotations

from abc import ABC, abstractmethod

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..model import Snapshot  # noqa: E402
from ..states import empty_text, log_unavailable  # noqa: E402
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


def busy() -> bool:
    from ..window import active_window
    window = active_window()
    return bool(window is not None and window.busy)


def note(kind: str, snapshot: Snapshot) -> str:
    return empty_text(kind, unavailable=log_unavailable(snapshot), busy=busy())


class Page(ABC):
    key: str
    title: str
    icon: str
    # The sidebar's filter picker is scoped to the place: a filter that means
    # nothing here must not be offered.
    filters: tuple[tuple[str, str, str], ...] = FILTERS

    @abstractmethod
    def items(self, snapshot: Snapshot, query: str = "", filter: str = "all") -> list[Item]:
        """Selectable items for this place, already filtered."""

    @abstractmethod
    def render(self, snapshot: Snapshot, query: str, filter: str,
               selected: Item | None) -> Gtk.Widget:
        """The island's content for this place."""

    @abstractmethod
    def details(self, snapshot: Snapshot, selected: Item | None) -> Gtk.Widget:
        """Facts about the selected item."""
