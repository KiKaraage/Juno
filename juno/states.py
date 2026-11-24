"""Pure wording for empty and busy states, kept out of the GTK pages.

A panel is never blank: while work runs it says so, and when no records match
it says whether that is because the source is unavailable or because the
current range has nothing to show.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Callable

from .model import (MATCH_METHODS, RANGE_PRESETS, SEARCH_FIELD_LABELS, VIEWS,
                    BootRange, Query, normalize_field)

LOG_SOURCE_NAMES = frozenset({"journalctl", "*.log files"})


def _clock(timestamp: float) -> str:
    if not timestamp:
        return "—"
    return datetime.datetime.fromtimestamp(timestamp).strftime("%m-%d %H:%M:%S")


def boot_range_label(boot: BootRange, current_boot_id: str = "") -> str:
    """A human-readable boot window, marking the current boot explicitly."""
    label = "%s to %s · %d records" % (_clock(boot.first), _clock(boot.last),
                                       boot.count)
    if boot.boot_id == current_boot_id:
        label += " · current"
    return label


def view_label(view: str) -> str:
    """The name of a semantic view, or a quiet fallback for an unknown key."""
    return next((label for key, label, _icon in VIEWS if key == view), "All")


def field_label(field: str) -> str:
    """The picker name of a searchable field, or the raw key for captured fields."""
    return SEARCH_FIELD_LABELS.get(normalize_field(field), field)


def predicate_caption(query: Query) -> str:
    """A short account of the active field predicates, or nothing when there are none."""
    parts = []
    for predicate in query.predicates:
        verb = MATCH_METHODS.get(predicate.match, "Contains").lower()
        part = "%s %s: %s" % (field_label(predicate.field), verb,
                              predicate.value or "any")
        if predicate.case_sensitive:
            part += " (case-sensitive)"
        parts.append(part)
    return " · ".join(parts)


def case_hint() -> str:
    """The one case-sensitivity rule shown in the search options popover."""
    return "An uppercase letter makes the value case-sensitive."


def query_window_label(query: Query) -> str:
    """The active range for a section heading, including any boot scope."""
    preset = next((label for key, label, _icon in RANGE_PRESETS
                   if key == query.range), "Custom range")
    parts = [preset]
    if query.boot_id:
        parts.append("one boot")
    if query.since:
        parts.append("from " + _clock(query.since))
    if query.until:
        parts.append("to " + _clock(query.until))
    return " · ".join(parts)


@dataclass(frozen=True)
class HeaderAction:
    """One trailing action of a page header; the callback owns the command."""
    label: str
    icon: str
    callback: Callable[[], None]
    enabled: bool = True
    tooltip: str = ""


def header_subtitle(kind: str, snapshot) -> str:
    """The page-header subtitle, derived from the current snapshot only."""
    if kind == "overview":
        host = snapshot.identity.hostname or "this host"
        return "%s · %s · %s" % (host, snapshot.health.label, snapshot.mode.title())
    if kind == "units":
        failing = sum(1 for unit in snapshot.units if unit.failing)
        flapping = sum(1 for unit in snapshot.units if unit.flapping)
        return "%d units · %d failing · %d flapping" % (
            len(snapshot.units), failing, flapping)
    if kind == "logs-timeline":
        return "%d entries · %d events in this read window" % (
            len(snapshot.logs), len(snapshot.timeline))
    if kind == "logs":
        occurrences = sum(pattern.count for pattern in snapshot.patterns)
        return "%d groups · %d occurrences · %d entries" % (
            len(snapshot.patterns), occurrences, len(snapshot.logs))
    if kind == "apps":
        flatpak = sum(1 for app in snapshot.apps if app.source == "flatpak")
        matched = sum(1 for app in snapshot.apps if app.source == "desktop" and app.scope)
        running = sum(1 for app in snapshot.apps if app.running)
        return "%d flatpak apps · %d matched desktop apps · %d running" % (
            flatpak, matched, running)
    if kind == "sources":
        available = sum(1 for status in snapshot.sources if status.ok)
        return "%s · %d of %d providers available" % (
            snapshot.mode.title(), available, len(snapshot.sources))
    return ""


def health_progress_tone(level: str) -> str:
    """Map a Health level to a ProgressLine tone accepted by runtime 44.

    The source-tree kit adds a ``warning`` tone that the installed runtime lacks.
    """
    return {"good": "good", "warn": "accent", "bad": "danger"}.get(level, "neutral")


def log_unavailable(snapshot) -> bool:
    """True only when there were log providers and none could be read."""
    sources = [s for s in snapshot.sources if s.name in LOG_SOURCE_NAMES]
    return bool(sources) and not any(s.ok for s in sources)


def redaction_note() -> str:
    """Where the export redaction facts are stated, including user choice."""
    return ("Exports remove serial numbers, UUIDs, machine IDs, secrets, keys "
            "and log URLs on a best-effort basis. Boot IDs are kept unless you "
            "select them in Export.")


def pattern_caption(groups: int, occurrences: int, top: int) -> str:
    """A factual line under a pattern list, or nothing when there are no groups."""
    if not groups:
        return ""
    return "%d groups · %d occurrences · top group %d×" % (groups, occurrences, top)


def pattern_metric_line(count: int, errors: int) -> str:
    """A compact row summary: reports, plus errors when there are any."""
    line = "%d report%s" % (count, "" if count == 1 else "s")
    if errors:
        line += ", %d error%s" % (errors, "" if errors == 1 else "s")
    return line


def cap_note(shown: int, total: int, noun: str = "entries") -> str:
    """An honest 'showing N of M' line when a bounded list hides rows."""
    if total <= shown:
        return ""
    return "Showing %d of %d %s" % (shown, total, noun)


def widen_step(current: int, total: int, factor: int = 4) -> int:
    """The next visible-row limit for a capped list, never past the total."""
    if total <= current:
        return total
    return min(max(1, current) * factor, total)


def match_method_label(method: str, source: str = "flatpak") -> str:
    """Name how a footprint was linked, without implying a match that did not happen."""
    if source != "desktop":
        return "Flatpak scope"
    return {
        "scope": "systemd scope",
        "cmdline": "process cmdline",
        "ambiguous": "ambiguous, not linked",
    }.get(method, "Not matched")


def empty_text(kind: str, *, unavailable: bool = False, busy: bool = False) -> str:
    if busy:
        return "Refreshing…"
    if unavailable:
        return {
            "entries": "Log sources are unavailable here. Other panels use the labelled demo snapshot.",
            "patterns": "No log source to derive repeated messages from.",
            "timeline": "No log source to build a timeline from.",
            "list": "This provider is unavailable on this host.",
        }.get(kind, "Source unavailable.")
    return {
        "entries": "No entries in this range. Clear the search or choose a wider window.",
        "patterns": "No repeated messages in this range.",
        "timeline": "No events in this range.",
        "list": "Nothing matches this filter.",
    }.get(kind, "Nothing here.")
