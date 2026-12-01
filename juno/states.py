"""Pure wording for empty and busy states, kept out of the GTK pages.

A panel is never blank: while work runs it says so, and when no records match
it says whether that is because the source is unavailable or because the
current range has nothing to show.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Callable

from .model import (MATCH_METHODS, RANGE_PRESETS, SEARCH_FIELD_LABELS, BootRange,
                    Query, normalize_field)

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


def field_label(field: str) -> str:
    return SEARCH_FIELD_LABELS.get(normalize_field(field), field)


def predicate_caption(query: Query) -> str:
    parts = []
    for predicate in query.predicates:
        verb = MATCH_METHODS.get(predicate.match, "Contains").lower()
        part = "%s %s: %s" % (field_label(predicate.field), verb,
                              predicate.value or "any")
        if getattr(predicate, "case_sensitive", False):
            part += " (case-sensitive)"
        parts.append(part)
    return " \u00b7 ".join(parts)


def case_hint() -> str:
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


def predicate_label(query: Query) -> str:
    """A short name for the active drill-down, used by the bar chip."""
    pattern = query.predicate("template") or query.predicate("message_id")
    if pattern is not None:
        return "Pattern: " + pattern.value
    unit = query.predicate("unit")
    if unit is not None:
        return "Unit: " + unit.value
    return query.predicates[0].label if query.predicates else ""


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
    if kind == "events":
        from .derive import group_events
        groups = group_events(snapshot.timeline)
        recurring = sum(1 for group in groups if group.recurring)
        failures = sum(1 for group in groups if group.severity == "fail")
        return "%d events · %d recurring · %d failures" % (
            len(snapshot.timeline), recurring, failures)
    if kind == "apps":
        flatpak = sum(1 for app in snapshot.apps if app.source == "flatpak")
        matched = sum(1 for app in snapshot.apps if app.source == "desktop" and app.scope)
        running = sum(1 for app in snapshot.apps if app.running)
        return "%d flatpak apps · %d matched desktop apps · %d running" % (
            flatpak, matched, running)
    if kind == "hardware":
        return hardware_scope_line(snapshot)
    if kind == "sources":
        available = sum(1 for status in snapshot.sources if status.ok)
        return "%s · %d of %d providers available" % (
            snapshot.mode.title(), available, len(snapshot.sources))
    return ""


WIFI_DRIVERS = frozenset({
    "iwlwifi", "iwlegacy", "iwlmvm", "ath5k", "ath9k", "ath10k", "ath11k",
    "ath12k", "mt76", "rtw88", "rtw89", "rtl8xxxu", "brcmfmac",
})
DEVICE_CLASS_LABELS = {
    "wifi": "WiFi", "ethernet": "Ethernet", "usb": "USB", "bluetooth": "Bluetooth",
    "acpi": "ACPI", "thermal": "Thermal", "firmware": "Firmware",
    "audio": "Audio", "display": "Display", "storage": "Storage",
    "thunderbolt": "Thunderbolt", "pcie": "PCIe",
}
DEVICE_CLASS_TOKENS = {
    "snd_hda": "audio", "snd-hda": "audio",
    "i915": "display", "drm": "display", "amdgpu": "display", "xe": "display",
    "nvme": "storage", "pcieport": "pcie",
}


def hardware_class(device: str) -> str:
    """The hardware type a device name belongs to, for one section per type."""
    low = device.lower()
    if low in WIFI_DRIVERS or low.startswith("wl"):
        return "wifi"
    if low.startswith(("enp", "eth", "eno", "ens", "enx")):
        return "ethernet"
    return DEVICE_CLASS_TOKENS.get(low, low)


def hardware_class_label(group: str) -> str:
    """The display label for a hardware type, leaving unknown names unchanged."""
    return DEVICE_CLASS_LABELS.get(group, group)


def hardware_device_label(device: str) -> str:
    """A display name for one device name, through its hardware type."""
    return hardware_class_label(hardware_class(device))


def hardware_scope_line(snapshot) -> str:
    """What the device table holds: a count even when there is nothing."""
    scope = getattr(snapshot, "hardware_scope", None)
    if getattr(snapshot, "mode", "") == "demo":
        where = "the bundled sample"
    elif scope is not None and scope.source == "boot":
        current = getattr(snapshot, "boot_id", "")
        where = ("this boot" if not scope.boot_id or scope.boot_id == current
                 else "the selected boot")
    else:
        where = "the log read window"
    return "%d devices · %d events · %d errors in %s" % (
        len(snapshot.hardware),
        sum(group.count for group in snapshot.hardware),
        sum(group.errors for group in snapshot.hardware),
        where)


def hardware_scope_note(snapshot) -> str:
    """How the device table was read, and what bounded that read."""
    scope = getattr(snapshot, "hardware_scope", None)
    if scope is None or not scope.records:
        return ""
    if scope.source == "boot":
        line = "Boot journal · %d records" % scope.records
        if scope.first and scope.last:
            line += " · %s to %s" % (_short_clock(scope.first),
                                     _short_clock(scope.last))
        if not scope.complete:
            line += " · sampled"
    else:
        line = "Log read window · %d records · %s" % (
            scope.records, scope.detail or "boot journal unavailable")
    if scope.corrected:
        line += " · %d clock-stepped times rebuilt from the boot clock" % scope.corrected
    return line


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


def pattern_caption(groups: int, occurrences: int, top: int, units: int = 0) -> str:
    """A factual line under a pattern list, or nothing when there are no groups."""
    if not groups:
        return ""
    line = "%d groups · %d occurrences · top group %d×" % (groups, occurrences, top)
    if units:
        line += " · %d units" % units
    return line


def _span_text(seconds: float) -> str:
    if seconds < 1:
        return "%d ms" % int(seconds * 1000)
    if seconds < 10:
        return "%.1f s" % seconds
    if seconds < 60:
        return "%d s" % int(seconds)
    if seconds < 3600:
        return "%d min" % int(seconds // 60)
    if seconds < 86400:
        return "%d h" % int(seconds // 3600)
    return "%d d" % int(seconds // 86400)


def _short_clock(timestamp: float) -> str:
    if not timestamp:
        return "—"
    return datetime.datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")


def pattern_metric_line(count: int, errors: int, first: float = 0.0,
                        last: float = 0.0) -> str:
    """A compact row summary: reports, their span, plus errors when there are any."""
    line = "%d report%s" % (count, "" if count == 1 else "s")
    if first and last > first:
        line += " in " + _span_text(last - first)
    if errors:
        line += ", %d error%s" % (errors, "" if errors == 1 else "s")
    return line


SEVERITY_WORDS = {"fail": "Fail", "warn": "Warn", "info": "Info"}
SEVERITY_TONES = {"fail": "bad", "warn": "warn", "info": "good"}


def severity_label(severity: str) -> str:
    """The one word a severity pill and its filter share."""
    return SEVERITY_WORDS.get(severity, "Info")


def severity_tone(severity: str) -> str:
    """The pill tone that belongs to a severity word."""
    return SEVERITY_TONES.get(severity, "good")


def event_repeat_label(count: int, first: float, last: float) -> str:
    """How often a folded event repeats, empty for a one-off."""
    if count < 2:
        return ""
    interval = (last - first) / (count - 1) if last > first else 0.0
    if not interval:
        return "%d×" % count
    return "%d× · every %s · since %s" % (count, _span_text(interval),
                                          _short_clock(first))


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


def load_more_step(current: int, total: int, step: int) -> int:
    """The next limit when a screenful is one page, never past the total."""
    return min(max(1, current) + step, max(total, current))


def classification_method_label(method: str) -> str:
    """Name how a record was classified, without implying a field that was absent."""
    return {"field": "Captured field", "heuristic": "Message text"}.get(
        method, "Not recorded")


def match_method_label(method: str, source: str = "flatpak") -> str:
    """Name how a footprint was linked, without implying a match that did not happen."""
    if source != "desktop":
        return "Flatpak scope"
    return {
        "scope": "systemd scope",
        "cmdline": "process cmdline",
        "ambiguous": "ambiguous, not linked",
    }.get(method, "Not matched")


def empty_text(kind: str, *, unavailable: bool = False, busy: bool = False,
               source: str = "") -> str:
    if busy:
        return "Refreshing…"
    if unavailable:
        return {
            "entries": "Log sources are unavailable here. Other panels use the last saved sample when one exists.",
            "patterns": "No log source to derive repeated messages from.",
            "timeline": "No log source to build a timeline from.",
            "events": "No log source to build events from.",
            "hardware": "No log source to read device records from.",
            "list": "This provider is unavailable on this host.",
        }.get(kind, "Source unavailable.")
    if kind == "hardware":
        if source == "boot":
            return "No device records in this boot journal."
        if source == "demo":
            return "No device records in the bundled sample."
        return "No device records in the log read window."
    return {
        "entries": "No entries in this range. Clear the search or choose a wider window.",
        "patterns": "No repeated messages in this range.",
        "timeline": "No events in this range.",
        "events": "No events in this range.",
        "list": "Nothing matches this filter.",
    }.get(kind, "Nothing here.")
