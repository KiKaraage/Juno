"""Pure wording for empty and busy states, kept out of the GTK pages.

A panel is never blank: while work runs it says so, and when no records match
it says whether that is because the source is unavailable or because the
current range has nothing to show.
"""
from __future__ import annotations

LOG_SOURCE_NAMES = frozenset({"journalctl", "*.log files"})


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


def cap_note(shown: int, total: int, noun: str = "entries") -> str:
    """An honest 'showing N of M' line when a bounded list hides rows."""
    if total <= shown:
        return ""
    return "Showing %d of %d %s" % (shown, total, noun)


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
