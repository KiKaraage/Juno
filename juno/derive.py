"""Pure functions that turn journal entries into UI views.

These are deliberately separate from the collector: no I/O, no GTK, and cheap
to unit-test. ``build_*`` remains the full, reference rebuild. ``DerivedViews``
folds only new entries into the same views and subtracts evicted ones; both
paths must produce equal results on the same input.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Iterable

from . import model
from .model import (PATTERN_MEMBER_LIMIT, AppFootprint, BootInfo, BootRange,
                    Classification, Connectivity, EventGroup, FieldPredicate,
                    LogEntry, LogPattern, NetworkInfo, PatternUnit, SecurityEvent,
                    Snapshot, TimelineEvent, Unit, entry_identity)

BOOT_RANGE_LIMIT = 8
TIMELINE_LIMIT = 400

SECURITY_IDENTIFIERS = frozenset({
    "auditd", "sudo", "pkexec", "sshd", "firewalld", "nftables", "polkitd",
})
SECURITY_KINDS = {
    "AVC denial": "avc", "Failed authentication": "auth",
    "Privilege use": "privilege", "Firewall": "firewall",
}

DEVICE_TOKENS = (
    "iwlwifi", "amdgpu", "i915", "xe", "nvme", "usb", "bluetooth",
    "snd_hda", "snd-hda", "thunderbolt", "acpi", "thermal", "pcieport",
    "drm", "firmware",
)
INTERFACE_RE = re.compile(r"\b(wlan\d+|wlp\S+|enp\S+|eth\d+|wl\w+)\b")
# A token may touch punctuation ("thermal_zone", "[drm]"), but never a letter
# or a digit: that kept "pkexec" out of the "xe" device, "fixed" out of a
# false match, and the hex run "0xe0000000" out of the same device.
# Underscore counts as punctuation on purpose, because kernel drivers name
# families that way (snd_hda_intel).
DEVICE_TOKEN_RE = re.compile(
    r"(?<![a-z0-9])(" + "|".join(re.escape(token) for token in DEVICE_TOKENS) + r")(?![a-z0-9])"
)
RENAME_RE = re.compile(r"(?P<new>[a-z0-9_.-]+): renamed from (?P<old>[a-z0-9_.-]+)")
CLOCK_STEP_SLACK = 120.0
PLAUSIBLE_TIME_FLOOR = 1_000_000_000.0   # 2001-09-09, well after an unset clock

PHASE_COLORS = {
    "firmware": "#2666d6",
    "loader": "#8a5cdd",
    "kernel": "#2e9a4a",
    "initrd": "#d4a017",
    "userspace": "#1a7fdb",
}


def boot_phase_stops(phases: list[tuple[str, float]], total: float
                     ) -> list[tuple[str, float, float]]:
    """Pure: (name, secs) into (hex_color, start_pct, end_pct)."""
    if total <= 0 or not phases:
        return []
    stops: list[tuple[str, float, float]] = []
    acc = 0.0
    for name, secs in phases:
        frac = max(0.0, float(secs) / total) if total else 0
        if frac <= 0:
            continue
        nxt = min(1.0, acc + frac)
        col = PHASE_COLORS.get(name, "#888888")
        stops.append((col, acc * 100.0, nxt * 100.0))
        acc = nxt
        if acc >= 0.9999:
            break
    return stops

LIFECYCLE_BUCKETS = (
    ("active", "Active"),
    ("inactive", "Inactive"),
    ("masked", "Masked"),
    ("disabled", "Disabled"),
)


def lifecycle_bucket(unit: Unit) -> str:
    """One stable bucket per unit, shared by the Inventory groups and filters."""
    if (unit.load_state == "masked" or unit.active_state == "not-found" or
            unit.enabled.lower() == "masked"):
        return "masked"
    if unit.enabled.lower() == "disabled":
        return "disabled"
    if unit.active_state == "active":
        return "active"
    return "inactive"


def classify_units(units: Iterable[Unit]) -> dict[str, list[Unit]]:
    """Split units into the three lifecycle groups, preserving input order."""
    buckets: dict[str, list[Unit]] = {key: [] for key, _ in LIFECYCLE_BUCKETS}
    for unit in units:
        buckets[lifecycle_bucket(unit)].append(unit)
    return buckets


def current_boot(boots: Iterable[BootInfo], boot_id: str) -> BootInfo | None:
    return next((b for b in boots if b.boot_id == boot_id), None)


def started_in_boot(apps: Iterable[AppFootprint], boots: Iterable[BootInfo],
                    boot_id: str) -> list[AppFootprint]:
    """Apps whose recorded start falls inside the current boot's window."""
    boot = current_boot(boots, boot_id)
    if boot is None or not boot.kernel_start:
        return []
    return [app for app in apps if app.started and app.started >= boot.kernel_start]


BOOT_UNIT_LIMIT = 4


def boot_unit_span(unit: Unit, boot: BootInfo) -> tuple[float, float] | None:
    """Activation seconds after boot start and before graphical finish.

    The span starts at boot start, or at the unit's own InactiveExit stamp when
    that is later, so a long-running activation counts its whole duration.
    """
    if not boot.kernel_start or not unit.active_ts:
        return None
    starts = [boot.kernel_start]
    if unit.inactive_exit_ts > boot.kernel_start:
        starts.append(unit.inactive_exit_ts)
    start = max(starts)
    if unit.active_ts <= start:
        return None
    return start - boot.kernel_start, unit.active_ts - boot.kernel_start


def slowest_units(units: Iterable[Unit], boot: BootInfo, now: float,
                  *, limit: int = BOOT_UNIT_LIMIT) -> list[tuple[str, float, float]]:
    """Units that entered active during this boot, slowest activation first."""
    window = boot.boot_window(now)
    if window is None:
        return []
    start, finish = window
    spans = []
    for unit in units:
        if unit.scope != "system" or unit.active_state != "active":
            continue
        span = boot_unit_span(unit, boot)
        if span is None or not start <= unit.active_ts <= finish:
            continue
        spans.append((unit.name, span[0], span[1]))
    spans.sort(key=lambda row: row[2] - row[1], reverse=True)
    return spans[:limit]


def latest_units(units: Iterable[Unit], boot: BootInfo, now: float,
                 *, limit: int = BOOT_UNIT_LIMIT) -> list[tuple[str, float, float]]:
    """Units that entered a state after graphical finish, most recent first."""
    window = boot.boot_window(now)
    if window is None:
        return []
    entered = [(unit.name, unit.inactive_exit_ts, unit.active_ts) for unit in units
               if unit.inactive_exit_ts > window[1]]
    entered.sort(key=lambda row: row[2], reverse=True)
    return entered[:limit]


def boot_ranges(logs: Iterable[LogEntry], *, limit: int = BOOT_RANGE_LIMIT
                ) -> list[BootRange]:
    """Discover boots from the records actually present in the read window.

    Newest last-record first. Records without a boot ID or a time are skipped:
    they cannot be attributed to a boot, so inventing a range for them would
    break the honest-gap rule.
    """
    spans: dict[str, list] = {}
    for entry in logs:
        if not entry.boot_id or not entry.t:
            continue
        span = spans.setdefault(entry.boot_id, [entry.t, entry.t, 0])
        span[0] = min(span[0], entry.t)
        span[1] = max(span[1], entry.t)
        span[2] += 1
    ordered = sorted(spans.items(), key=lambda pair: -pair[1][1])
    return [BootRange(boot_id=boot_id, first=span[0], last=span[1], count=span[2])
            for boot_id, span in ordered[:limit]]


_TEMPLATE_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<id>"),
    (re.compile(r"\btskey-[A-Za-z0-9_-]+\b"), "<key>"),
    (re.compile(r"https?://\S+"), "<url>"),
    (re.compile(r"/[\w./@-]{3,}"), "<path>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "<ip>"),
    (re.compile(r"\b\d+(?:\.\d+)?(?:ms|s|min|h|MiB|GiB|M|K)?\b"), "<n>"),
    (re.compile(r"<n>:<n>"), "<n>"),  # times such as 12:34
    (re.compile(r"'(?:[^'\\]|\\.)*'"), "'<text>'"),
)


def template_of(message: str) -> str:
    """Collapse variable parts so 961 identical errors become one card."""
    text = " ".join(message.split())
    for pattern, replacement in _TEMPLATE_RULES:
        text = pattern.sub(replacement, text)
    return text or "(empty)"


def stable_message_id(entry: LogEntry) -> str:
    """MESSAGE_ID as captured from the journal, empty when not supplied."""
    for key, value in entry.fields.items():
        if key.upper() == "MESSAGE_ID" and value:
            return value
    return ""


def pattern_identity(entry: LogEntry) -> tuple[str, str, str]:
    """Group on a supplied MESSAGE_ID first, else on the template text."""
    unit = entry.unit or entry.identifier or "system"
    message_id = stable_message_id(entry)
    if message_id:
        return ("id", unit, message_id)
    return ("text", unit, template_of(entry.message))


def _pattern_sort(pattern: LogPattern):
    return (-pattern.count, pattern.unit, pattern.template)


def patterns_by_unit(patterns: Iterable[LogPattern]) -> list[PatternUnit]:
    """Group patterns under the unit that emitted them, loudest source first."""
    units: dict[str, PatternUnit] = {}
    for pattern in patterns:
        units.setdefault(pattern.unit, PatternUnit(unit=pattern.unit)).patterns.append(
            pattern)
    for group in units.values():
        group.patterns.sort(key=_pattern_sort)
        group.count = sum(pattern.count for pattern in group.patterns)
        group.errors = sum(pattern.errors for pattern in group.patterns)
    return sorted(units.values(), key=lambda group: (-group.count, group.unit))


def _entry_order(entry: LogEntry):
    return (-entry.t, repr(entry_identity(entry)))


def _member_keys(entries: Iterable[LogEntry]) -> tuple[str, ...]:
    """Newest-first bounded references, shared by the full and folded paths."""
    ordered = sorted(entries, key=_entry_order)[:PATTERN_MEMBER_LIMIT]
    return tuple(repr(entry_identity(entry)) for entry in ordered)


def build_patterns(logs: Iterable[LogEntry]) -> list[LogPattern]:
    groups: dict[tuple[str, str, str], list[LogEntry]] = {}
    for entry in logs:
        groups.setdefault(pattern_identity(entry), []).append(entry)
    result = []
    for (method, unit, key), items in groups.items():
        representative = min(items, key=lambda e: (
            -len(e.message), -e.t, repr(entry_identity(e))))
        sample = representative.message
        result.append(LogPattern(
            template=template_of(sample), unit=unit, count=len(items),
            errors=sum(1 for e in items if e.error),
            first_seen=min(e.t for e in items), last_seen=max(e.t for e in items),
            sample=sample, member_keys=_member_keys(items),
            key=key if method == "id" else "", key_method=method,
        ))
    return sorted(result, key=_pattern_sort)


def pattern_occurrences(pattern: LogPattern,
                        logs: Iterable[LogEntry]) -> tuple[list[LogEntry], int]:
    """Resolve a pattern's bounded membership against the current read window.

    Stored references win when present. Fixtures and older snapshots have none,
    so they fall back to the same unit and template key the builders use. The
    returned count is the pattern's full occurrence count, of which the shown
    list is a bounded sample.
    """
    if pattern.member_keys:
        by_key = {repr(entry_identity(entry)): entry for entry in logs}
        shown = [by_key[key] for key in pattern.member_keys if key in by_key]
        return shown, pattern.count
    if pattern.key_method == "id" and pattern.key:
        matched = [entry for entry in logs
                   if pattern_identity(entry) == ("id", pattern.unit, pattern.key)]
    else:
        matched = [entry for entry in logs
                   if pattern_identity(entry) == ("text", pattern.unit, pattern.template)]
    return sorted(matched, key=_entry_order)[:PATTERN_MEMBER_LIMIT], pattern.count


def _captured_journal(entry: LogEntry, *keys: str) -> tuple[str, ...]:
    vals: list[str] = []
    for key in keys:
        val = entry.fields.get(key)
        if val:
            vals.append(val)
    return tuple(vals)


def field_values(entry: LogEntry, field: str) -> tuple[str, ...]:
    """Values of one searchable field, preferring captured journal fields."""
    from .model import normalize_field, FIELD_ALIASES
    canon = normalize_field(field)
    canon = FIELD_ALIASES.get(canon, canon)
    if canon == "message":
        vals = _captured_journal(entry, "MESSAGE")
        return vals or (entry.message,)
    if canon in ("unit", "systemd_unit"):
        journal = "_SYSTEMD_UNIT" in entry.fields or "SYSLOG_IDENTIFIER" in entry.fields
        return _captured_journal(entry, "_SYSTEMD_UNIT") if journal else (entry.unit or entry.identifier or "system",)
    if canon in ("user_unit", "systemd_user_unit"):
        vals = _captured_journal(entry, "_SYSTEMD_USER_UNIT", "USER_UNIT")
        return vals or (entry.user_unit,)
    if canon in ("identifier", "process", "syslog_identifier"):
        vals = _captured_journal(entry, "SYSLOG_IDENTIFIER")
        return vals or tuple(v for v in (entry.identifier,) if v)
    if canon == "executable":
        return _captured_journal(entry, "_COMM", "COMM", "EXE", "EXECUTABLE")
    if canon in ("boot", "boot_id"):
        vals = _captured_journal(entry, "_BOOT_ID")
        return vals or (entry.boot_id,)
    if canon in ("audit_context", "selinux_context"):
        return _captured_journal(entry, "SELINUX_CONTEXT", "AUDIT_CONTEXT")
    if canon == "template":
        return (template_of(entry.message),)
    if canon == "message_id":
        return tuple(v for v in (entry.fields.get("MESSAGE_ID", ""), entry.fields.get("message_id", "")) if v)
    if canon == "identifier":
        return tuple(v for v in (entry.identifier, entry.fields.get("SYSLOG_IDENTIFIER", "")) if v)
    values = tuple(value for key, value in entry.fields.items() if normalize_field(key) == canon and value)
    if values:
        return values
    low = field.strip().lower()
    if low == "unit":
        return (entry.unit or entry.identifier or "system",)
    return tuple(value for key, value in entry.fields.items() if key.lower() == low and value)


def audit_context(entry: LogEntry) -> str:
    """A captured SELinux or audit context, never inferred from message text."""
    return (entry.fields.get("SELINUX_CONTEXT", "") or
            entry.fields.get("AUDIT_CONTEXT", ""))


def _device_from_fields(entry: LogEntry) -> str | None:
    """A process or unit named after a device, matched as a whole name."""
    for value in (entry.identifier, entry.fields.get("SYSLOG_IDENTIFIER", ""),
                  entry.fields.get("_COMM", "")):
        low = (value or "").strip().lower()
        if not low:
            continue
        match = DEVICE_TOKEN_RE.fullmatch(low) or INTERFACE_RE.fullmatch(low)
        if match:
            return match.group(0)
    return None


def _device_from_message(entry: LogEntry) -> str | None:
    """The first token or interface name in a kernel record's message."""
    low = entry.message.lower()
    match = DEVICE_TOKEN_RE.search(low) or INTERFACE_RE.search(low)
    return match.group(0) if match else None


def _is_kernel(entry: LogEntry) -> bool:
    return ((entry.unit or "").lower() == "kernel" or
            trusted_identifier(entry) == "kernel")


def _hardware_device(entry: LogEntry) -> str | None:
    """A device named by a trusted field, or by a kernel record's message.

    Daemon chatter is not a hardware event: bluetoothd registering a media
    endpoint says nothing about the adapter, and pkexec is not an "xe" GPU.
    """
    device = _device_from_fields(entry)
    if device is not None:
        return device
    if _is_kernel(entry):
        return _device_from_message(entry)
    return None


def _hardware_origin(entry: LogEntry) -> str:
    if _device_from_fields(entry) is not None:
        return "field"
    return "heuristic"


def trusted_identifier(entry: LogEntry) -> str:
    """The emitting process named by a journal field, lowercased."""
    return (entry.identifier or entry.fields.get("SYSLOG_IDENTIFIER", "") or
            entry.fields.get("_COMM", "")).lower()


def classify_entry(entry: LogEntry) -> tuple[Classification, ...]:
    """Label security, hardware and origin, recording how each was decided."""
    result: list[Classification] = []
    low = entry.message.lower()
    context = audit_context(entry)
    ident = trusted_identifier(entry)
    if context and ("avc" in low or "denied" in low):
        result.append(Classification("security", "AVC denial", "field", context))
    elif ident in SECURITY_IDENTIFIERS:
        if "failed password" in low or "authentication failure" in low:
            result.append(Classification("security", "Failed authentication",
                                         "field", ident))
        elif "sudo:" in low or "pkexec" in low:
            result.append(Classification("security", "Privilege use", "field", ident))
        elif "firewall" in low or "nftables" in low:
            result.append(Classification("security", "Firewall", "field", ident))

    device_id = _hardware_device(entry)
    if device_id is not None:
        origin = _hardware_origin(entry)
        if origin == "field":
            result.append(Classification("hardware", "Hardware event", "field", device_id))
        else:
            result.append(Classification("hardware", "Hardware event", "heuristic",
                                         entry.message))

    user_unit = entry.fields.get("_SYSTEMD_USER_UNIT")
    system_unit = entry.fields.get("_SYSTEMD_UNIT")
    if user_unit or system_unit:
        result.append(Classification(
            "origin", "User unit" if user_unit else "System unit", "field",
            user_unit or system_unit))
    elif entry.unit:
        result.append(Classification("origin", "Unit", "field", entry.unit))
    return tuple(result)


def matches_predicates(entry: LogEntry, query) -> bool:
    """Every field predicate must match a value the record actually carries."""
    for predicate in query.predicates:
        values = field_values(entry, predicate.field)
        if not values:
            return False
        needle = predicate.value
        if not needle:
            continue
        sensitive = getattr(predicate, "case_sensitive", False)
        if predicate.match == "exact":
            if sensitive:
                if not any(needle == value for value in values):
                    return False
            else:
                low = needle.lower()
                if not any(low == value.lower() for value in values):
                    return False
        else:
            if sensitive:
                if not any(needle in value for value in values):
                    return False
            else:
                low = needle.lower()
                if not any(low in value.lower() for value in values):
                    return False
    return True


# A level filter key maps to the level word the record rows show. Anything
# else, including "all", leaves every level in view.
LEVEL_FILTERS = {"info": "INFO", "warn": "WARN", "errors": "ERROR"}


def entry_matches(entry: LogEntry, query) -> bool:
    """One record-level rule, shared by the timeline and any future entry view."""
    level = LEVEL_FILTERS.get(query.filter)
    return (query.includes(entry)
            and (level is None or entry.level == level)
            and query.matches(entry.message, entry.unit, entry.identifier)
            and matches_predicates(entry, query))


def unit_predicates(unit: Unit) -> tuple[FieldPredicate, ...]:
    """The one predicate that narrows logs to a selected unit."""
    return (FieldPredicate("unit", unit.name, "contains"),)


def app_predicates(app: AppFootprint) -> tuple[FieldPredicate, ...]:
    """Scope names are the most precise identifier an app has; fall back to its ID."""
    return (FieldPredicate("unit", app.scope or app.app_id, "contains"),)


def hardware_predicates(group) -> tuple[FieldPredicate, ...]:
    """Narrow logs to one hardware device by its resolved name.

    A field-based group is named by the emitting process; a kernel group is
    named only in the message, which is where its records are found.
    """
    field = "identifier" if group.method == "field" else "message"
    return (FieldPredicate(field, group.device, "contains"),)


def unit_for_entry(entry: LogEntry | None,
                   units: Iterable[Unit]) -> Unit | None:
    """Resolve an entry back to a unit in the snapshot, never by guessing."""
    if entry is None:
        return None
    names = (
        (entry.fields.get("_SYSTEMD_UNIT", ""), "system"),
        (entry.fields.get("_SYSTEMD_USER_UNIT", "") or entry.user_unit, "user"),
        (entry.unit, "system"),
    )
    by_key = {unit.scope + ":" + unit.name: unit for unit in units}
    by_name = {unit.name: unit for unit in units}
    for name, scope in names:
        if not name:
            continue
        found = by_key.get(scope + ":" + name) or by_name.get(name)
        if found is not None:
            return found
    return None


FAILURE_LABELS = frozenset({"Failed", "Failed authentication", "Out of memory",
                            "AVC denial"})
FAILURE_KINDS = frozenset({"oom", "avc", "auth"})


def severity_of(priority: int) -> str:
    """The journal's own priority, in the three words Juno shows."""
    return "fail" if priority <= 3 else "warn" if priority <= 4 else "info"


def event_severity(event: TimelineEvent) -> str:
    """A stored severity, with the label and kind as the floor for older data."""
    if event.severity:
        return event.severity
    if event.label in FAILURE_LABELS or event.kind in FAILURE_KINDS:
        return "fail"
    return "info"


def _highlight(entry: LogEntry, kind: str, label: str, unit: str, detail: str,
               method: str) -> TimelineEvent:
    severity = ("fail" if label in FAILURE_LABELS or kind in FAILURE_KINDS
                else severity_of(entry.priority))
    return TimelineEvent(entry.t, kind, label, unit, detail, method, severity)


def timeline_for_entry(entry: LogEntry) -> list[TimelineEvent]:
    msg = entry.message
    unit = entry.user_unit or entry.unit
    low = msg.lower()
    events: list[TimelineEvent] = []
    if "started " in low or entry.fields.get("JOB_TYPE") == "start":
        field = entry.fields.get("JOB_TYPE") == "start"
        events.append(_highlight(entry, "unit", "Started", unit, msg,
                                 "field" if field else "heuristic"))
    elif "stopped " in low or "consumed" in low:
        events.append(_highlight(entry, "unit", "Stopped", unit, msg, "heuristic"))
    elif "failed" in low or (entry.error and unit):
        events.append(_highlight(entry, "unit", "Failed", unit, msg, "heuristic"))
    if "session" in low and ("opened" in low or "new session" in low):
        events.append(_highlight(entry, "session", "Session opened", "", msg,
                                 "heuristic"))
    if "wifi" in low or "wlan" in low or "associate" in low:
        events.append(_highlight(entry, "wifi", "Network change", "", msg,
                                 "heuristic"))
    if "dns" in low and ("fallback" in low or "server" in low):
        events.append(_highlight(entry, "dns", "DNS change", "", msg, "heuristic"))
    if "clock" in low and ("synchron" in low or "ntp" in low):
        events.append(_highlight(entry, "ntp", "Clock sync", "", msg, "heuristic"))
    if "out of memory" in low or "oom" in low or "killed process" in low:
        events.append(_highlight(entry, "oom", "Out of memory", unit, msg,
                                 "heuristic"))
    if audit_context(entry) and ("avc" in low or "denied" in low):
        events.append(_highlight(entry, "avc", "AVC denial", unit, msg, "field"))
    return events


def _timeline_sort(event: TimelineEvent):
    return (-event.t, event.kind, event.label, event.unit, event.detail)


def build_timeline(logs: Iterable[LogEntry]) -> list[TimelineEvent]:
    events: list[TimelineEvent] = []
    for entry in logs:
        events.extend(timeline_for_entry(entry))
    return sorted(events, key=_timeline_sort)[:TIMELINE_LIMIT]


def event_identity(group: EventGroup) -> str:
    """The row key of a folded event, unique across units and templates."""
    return "\x1f".join((group.kind, group.label, group.unit, group.template))


def group_events(events: Iterable[TimelineEvent]) -> list[EventGroup]:
    """Fold repeats of one event, keeping the newest detail and the full span.

    The journal's own priority decides severity. A label that already names a
    failure stays a failure even when the emitter logged it at a lower level.
    """
    groups: dict[tuple[str, str, str, str], EventGroup] = {}
    for event in events:
        template = template_of(event.detail)
        key = (event.kind, event.label, event.unit, template)
        group = groups.get(key)
        if group is None:
            groups[key] = EventGroup(
                kind=event.kind, label=event.label, unit=event.unit,
                detail=event.detail, severity=event_severity(event),
                method=event.method, count=1, first=event.t, last=event.t,
                template=template, occurrences=((event.t, event.detail),))
            continue
        if event.t >= group.last:
            group.detail = event.detail
            group.method = event.method
            group.severity = event_severity(event)
        group.count += 1
        group.first = min(group.first, event.t)
        group.last = max(group.last, event.t)
        group.occurrences = group.occurrences + ((event.t, event.detail),)
    for group in groups.values():
        group.occurrences = tuple(sorted(group.occurrences,
                                         key=lambda pair: pair[0], reverse=True))
    return sorted(groups.values(),
                  key=lambda group: (-group.last, group.kind, group.label,
                                     group.unit, group.detail))


def extract_after(message: str, keys: tuple[str, ...]) -> str:
    for key in keys:
        index = message.find(key)
        if index >= 0:
            tail = message[index + len(key):].lstrip(" := ")
            return tail.split(",")[0].split()[0] if tail else ""
    return ""


def connectivity_for_entry(entry: LogEntry) -> Connectivity:
    """One entry's contribution to connectivity, as it would hit an empty view."""
    conn = model.Connectivity()
    low = entry.message.lower()
    if "ssid" in low or ("connected to" in low and "wifi" in low):
        conn.ssid = conn.ssid or extract_after(entry.message, ("SSID", "ssid")) or "Connected"
    if "fallback dns" in low or "using fallback" in low:
        conn.dns_fallback = "active"
    elif "dns server" in low and not conn.dns:
        conn.dns.append(extract_after(entry.message, ("DNS", "nameserver")) or "configured")
    if "tailscale" in low:
        conn.tailscale = conn.tailscale or (
            "down" if "down" in low or "error" in low else "connected")
        if "relay" in low or "derp" in low:
            conn.derp = conn.derp or (
                "degraded" if "could not" in low or "error" in low else "connected")
    if "chrony" in low or "system clock" in low:
        conn.ntp = conn.ntp or ("synchronized" if "synchron" in low else "syncing")
        if "rate limit" in low:
            conn.rate_limited = True
    return conn


def merge_connectivity(target: Connectivity, part: Connectivity) -> Connectivity:
    """Fold one contribution into an accumulated view, newest contribution first."""
    if not target.ssid and part.ssid:
        target.ssid = part.ssid
    if part.dns_fallback:
        target.dns_fallback = part.dns_fallback
    if not target.dns and part.dns:
        target.dns = list(part.dns)
    if not target.tailscale and part.tailscale:
        target.tailscale = part.tailscale
    if not target.derp and part.derp:
        target.derp = part.derp
    if not target.ntp and part.ntp:
        target.ntp = part.ntp
    if part.rate_limited:
        target.rate_limited = True
    return target


def build_connectivity(logs: Iterable[LogEntry]) -> Connectivity:
    conn = model.Connectivity()
    for entry in logs:
        merge_connectivity(conn, connectivity_for_entry(entry))
    conn.available = bool(conn.ssid or conn.dns or conn.tailscale or conn.ntp)
    return conn


def merge_network(conn: Connectivity, net: NetworkInfo) -> Connectivity:
    """Overlay live host state on the log-derived connectivity view."""
    result = replace(conn)
    if net.ssid:
        result.ssid = net.ssid
    if net.access_point:
        result.access_point = net.access_point
    result.ethernet = net.ethernet or result.ethernet or "Wired"
    if net.dns:
        result.dns = list(net.dns)
    if net.tailscale:
        result.tailscale = net.tailscale
    if net.derp:
        result.derp = net.derp
    if net.ntp:
        result.ntp = net.ntp
    result.available = bool(result.ssid or result.dns or result.tailscale or
                            result.ntp or result.ethernet.startswith("Connected"))
    return result


def security_for_entry(entry: LogEntry) -> list[SecurityEvent]:
    """Security events come from captured fields, never from a bare keyword."""
    return [SecurityEvent(entry.t, SECURITY_KINDS[item.label], item.label,
                          entry.message, item.detail, "field")
            for item in classify_entry(entry)
            if item.category == "security" and item.label in SECURITY_KINDS]


def _security_sort(event: SecurityEvent):
    return (-event.t, event.kind, event.label, event.detail, event.context)


def build_security(logs: Iterable[LogEntry]) -> list[SecurityEvent]:
    events: list[SecurityEvent] = []
    for entry in logs:
        events.extend(security_for_entry(entry))
    return sorted(events, key=_security_sort)[:80]


def hardware_for_entry(entry: LogEntry, aliases: dict[str, str] | None = None):
    device = _hardware_device(entry)
    if device is None:
        return None
    if aliases:
        device = aliases.get(device, device)
    origin = _hardware_origin(entry)
    return model.HardwareGroup(
        device=device, count=1, errors=int(entry.error),
        first=entry.t, last=entry.t, method=origin,
        occurrences=((entry.t, entry.message, entry.error),),
    )


def interface_aliases(logs: Iterable[LogEntry]) -> dict[str, str]:
    """Old interface names mapped to the current one, from kernel rename lines."""
    aliases: dict[str, str] = {}
    for entry in logs:
        for match in RENAME_RE.finditer(entry.message.lower()):
            old, new = match.group("old"), match.group("new")
            if INTERFACE_RE.fullmatch(old) and INTERFACE_RE.fullmatch(new):
                aliases[old] = new
    for old in list(aliases):
        name, seen = old, set()
        while name in aliases and name not in seen:
            seen.add(name)
            name = aliases[name]
        aliases[old] = name
    return aliases


def _hardware_sort(group):
    return (-group.last, group.device)


def build_hardware(logs: Iterable[LogEntry]):
    rows = list(logs)
    aliases = interface_aliases(rows)
    groups: dict[str, model.HardwareGroup] = {}
    for entry in rows:
        resolved = hardware_for_entry(entry, aliases)
        if resolved is None:
            continue
        key = resolved.device
        existing = groups.get(key)
        if existing is None:
            groups[key] = resolved
            continue
        existing.count += 1
        existing.errors += int(entry.error)
        existing.first = min(existing.first, entry.t)
        existing.last = max(existing.last, entry.t)
        # keep the more trusted method: field wins over heuristic
        if existing.method == "heuristic" and resolved.method == "field":
            existing.method = "field"
        existing.occurrences = existing.occurrences + ((entry.t, entry.message, entry.error),)
    for group in groups.values():
        group.occurrences = tuple(sorted(group.occurrences, key=lambda p: p[0], reverse=True))
    return sorted(groups.values(), key=_hardware_sort)


def corrected_boot_times(entries: Iterable[LogEntry], *, now: float = 0.0,
                         uptime: float = 0.0, slack: float = CLOCK_STEP_SLACK
                         ) -> tuple[list[LogEntry], int]:
    """Rebuild record times from the boot clock when the recorded clock was unset.

    The journal keeps the realtime stamp the kernel had at boot. Before NTP
    steps in that stamp can be months off, which would make every boot-time
    device record look old and fall outside any time range. The monotonic
    stamp is unaffected by the step, so one anchor from the newest synced
    record places all of them, and both stamps come from the journal so a
    suspend cannot skew the anchor. Only when the whole journal clock is off
    does uptime supply the anchor instead.
    """
    rows = list(entries)
    synced = [entry for entry in rows
              if entry.monotonic > 0 and entry.t >= PLAUSIBLE_TIME_FLOOR]
    newest = max(synced, key=lambda entry: entry.monotonic, default=None)
    if newest is not None:
        anchor = newest.t - newest.monotonic
        if now and uptime and abs(newest.t - now) > 3600:
            anchor = now - uptime
    elif now and uptime:
        anchor = now - uptime
    else:
        return rows, 0
    result: list[LogEntry] = []
    corrected = 0
    for entry in rows:
        if entry.monotonic <= 0:
            result.append(entry)
            continue
        expected = anchor + entry.monotonic
        if abs(entry.t - expected) > slack:
            result.append(replace(entry, t=expected))
            corrected += 1
        else:
            result.append(entry)
    return result, corrected


def scope_snapshot(snapshot: Snapshot, query) -> Snapshot:
    """Apply one composed query to the log-derived views of a snapshot.

    The collector already narrows its reads on the direct path; scoping here
    makes the helper path and every client-side range or boot change obey the
    same query. When the window selects everything, the very same snapshot is
    returned and no derivation work happens.

    The device table is boot-scoped, not window-scoped: only the collector can
    rebuild it from the boot journal, so scoping leaves it untouched.
    """
    logs = [entry for entry in snapshot.logs
            if query.includes(entry) and matches_predicates(entry, query)]
    if logs == snapshot.logs:
        return snapshot
    return replace(snapshot, logs=logs,
                   patterns=build_patterns(logs),
                   timeline=build_timeline(logs),
                   connectivity=build_connectivity(logs),
                   security=build_security(logs))


@dataclass
class _PatternGroup:
    count: int = 0
    errors: int = 0
    first: float = 0.0
    last: float = 0.0
    sample: str = ""
    sample_canon: tuple = ()
    sample_ident: tuple | None = None
    template: str = ""
    key: str = ""
    method: str = "text"
    members: dict[tuple, tuple[float, str, bool]] = field(default_factory=dict)


class DerivedViews:
    """Fold new entries into the derived views; subtract evicted ones.

    Templates, timeline events and security events are computed once per
    entry. An update with nothing added or evicted returns False and hands back
    the very same result objects, so no derivation work happens at all. The
    pure builders above stay the reference for tests and full reloads.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._entries: dict[tuple, LogEntry] = {}
        self._pattern_keys: dict[tuple, tuple[str, str, str]] = {}
        self._groups: dict[tuple[str, str], _PatternGroup] = {}
        self._timeline: dict[tuple, list[TimelineEvent]] = {}
        self._connectivity: dict[tuple, Connectivity] = {}
        self._security: dict[tuple, list[SecurityEvent]] = {}
        self._logs: list[LogEntry] = []
        self._cache: dict[str, object] = {}
        self.rebuilds = 0
        self.folds = 0

    def update(self, logs: Iterable[LogEntry]) -> bool:
        """Fold a merged, newest-first entry list. True means work was done."""
        ordered: list[LogEntry] = []
        current: dict[tuple, LogEntry] = {}
        for entry in logs:
            ident = entry_identity(entry)
            if ident in current:
                continue
            current[ident] = entry
            ordered.append(entry)
        added = [entry for entry in ordered
                 if entry_identity(entry) not in self._entries]
        gone = [ident for ident in self._entries if ident not in current]
        if not added and not gone and self._logs:
            return False
        if self._entries:
            self.folds += 1
        else:
            self.rebuilds += 1
        for ident in gone:
            self._remove(ident)
        for entry in added:
            self._add(entry)
        self._entries.update(current)
        self._logs = ordered
        self._cache.clear()
        return True

    def _add(self, entry: LogEntry) -> None:
        ident = entry_identity(entry)
        if ident in self._entries:
            return
        self._entries[ident] = entry
        key = pattern_identity(entry)
        self._pattern_keys[ident] = key
        group = self._groups.get(key)
        if group is None:
            group = _PatternGroup(method=key[0], key=key[2] if key[0] == "id" else "")
            self._groups[key] = group
        group.members[ident] = (entry.t, entry.message, entry.error)
        group.count += 1
        group.errors += int(entry.error)
        if not group.first or entry.t < group.first:
            group.first = entry.t
        if entry.t > group.last:
            group.last = entry.t
        canon = (-entry.t, repr(ident))
        if (group.sample_ident is None or
                len(entry.message) > len(group.sample) or
                (len(entry.message) == len(group.sample) and canon < group.sample_canon)):
            group.sample, group.sample_canon, group.sample_ident = (
                entry.message, canon, ident)
            group.template = template_of(group.sample)
        self._timeline[ident] = timeline_for_entry(entry)
        self._connectivity[ident] = connectivity_for_entry(entry)
        self._security[ident] = security_for_entry(entry)

    def _remove(self, ident: tuple) -> None:
        self._entries.pop(ident, None)
        key = self._pattern_keys.pop(ident, None)
        group = self._groups.get(key) if key is not None else None
        if group is not None:
            t, message, error = group.members.pop(ident)
            group.count -= 1
            group.errors -= int(error)
            if not group.members:
                del self._groups[key]
            elif t == group.first or t == group.last or message == group.sample:
                self._resync(group)
        self._timeline.pop(ident, None)
        self._connectivity.pop(ident, None)
        self._security.pop(ident, None)

    @staticmethod
    def _resync(group: _PatternGroup) -> None:
        """Recompute extrema after an eviction in the full rebuild's order."""
        ordered = sorted(group.members.items(),
                         key=lambda pair: (-pair[1][0], repr(pair[0])))
        group.last, group.first = ordered[0][1][0], ordered[-1][1][0]
        best_ident: tuple | None = None
        best = ""
        for member_ident, member in ordered:
            if best_ident is None or len(member[1]) > len(best):
                best, best_ident = member[1], member_ident
        group.sample = best
        group.sample_ident = best_ident
        group.sample_canon = ((-group.members[best_ident][0], repr(best_ident))
                              if best_ident is not None else ())
        group.template = template_of(group.sample)

    def _result(self, name: str, build):
        if name not in self._cache:
            self._cache[name] = build()
        return self._cache[name]

    @property
    def patterns(self) -> list[LogPattern]:
        return self._result("patterns", self._build_patterns)  # type: ignore[return-value]

    def _build_patterns(self) -> list[LogPattern]:
        result = []
        for (_method, unit, _key), group in self._groups.items():
            ordered = sorted(group.members.items(),
                             key=lambda pair: (-pair[1][0], repr(pair[0])))
            keys = tuple(repr(ident) for ident, _ in ordered[:PATTERN_MEMBER_LIMIT])
            result.append(LogPattern(template=group.template, unit=unit,
                                     count=group.count, errors=group.errors,
                                     first_seen=group.first, last_seen=group.last,
                                     sample=group.sample, member_keys=keys,
                                     key=group.key, key_method=group.method))
        return sorted(result, key=_pattern_sort)

    @property
    def timeline(self) -> list[TimelineEvent]:
        return self._result("timeline", self._build_timeline)  # type: ignore[return-value]

    def _build_timeline(self) -> list[TimelineEvent]:
        events: list[TimelineEvent] = []
        for entry in self._logs:
            events.extend(self._timeline.get(entry_identity(entry), ()))
        return sorted(events, key=_timeline_sort)[:120]

    @property
    def connectivity(self) -> Connectivity:
        return self._result("connectivity", self._build_connectivity)  # type: ignore[return-value]

    def _build_connectivity(self) -> Connectivity:
        conn = model.Connectivity()
        for entry in self._logs:
            part = self._connectivity.get(entry_identity(entry))
            if part is not None:
                merge_connectivity(conn, part)
        conn.available = bool(conn.ssid or conn.dns or conn.tailscale or conn.ntp)
        return conn

    @property
    def security(self) -> list[SecurityEvent]:
        return self._result("security", self._build_security)  # type: ignore[return-value]

    def _build_security(self) -> list[SecurityEvent]:
        events: list[SecurityEvent] = []
        for entry in self._logs:
            events.extend(self._security.get(entry_identity(entry), ()))
        return sorted(events, key=_security_sort)[:80]
