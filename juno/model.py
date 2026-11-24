"""Juno's data model.

One Snapshot is the only thing the UI reads.  It is assembled from journal,
systemd-report, systemctl, cgroupfs and flatpak sources; each source carries an
honest status so a missing provider is visible instead of being filled with
fabricated zeros.

Counters are cumulative since boot.  Keep ``(boot_id, t, value)`` samples and
compute deltas explicitly; a boot-ID change resets the series.
"""
from __future__ import annotations

import datetime
import re
import time
from dataclasses import asdict, dataclass, field, fields, replace
from typing import Any, Iterable

# Field groups an export can remove independently. Boot IDs are kept unless
# the caller asks for them: they are useful when comparing a report with logs.
BOOT_KEYS = frozenset({"bootid", "boot_id"})
HARDWARE_ID_KEYS = frozenset({"serial", "uuid", "machineid", "machine_id"})
SECRET_KEYS = frozenset({
    "tailscale_key", "tailscalekey", "secret", "token", "password",
})
SENSITIVE_KEYS = BOOT_KEYS | HARDWARE_ID_KEYS | SECRET_KEYS
SECRET_RE = re.compile(
    r"(?i)\b(tskey-[a-z0-9_-]+|sha256~[a-z0-9_-]+|[a-f0-9]{32,})\b"
)
URL_RE = re.compile(r"(?i)\bhttps?://[^\s\"'<>]+")
MAX_BOOT_SECONDS = 24 * 3600


@dataclass
class Redaction:
    """Which information an export removes."""
    boot_id: bool = False
    identifiers: bool = True
    secrets: bool = True
    urls: bool = True


def redact_secrets(text: str) -> str:
    return SECRET_RE.sub("<redacted>", text)


def redact_urls(text: str) -> str:
    return URL_RE.sub("<url-redacted>", text)


def redact_text(text: str) -> str:
    """Remove keys and log URLs from free text before export."""
    return redact_urls(redact_secrets(text))


@dataclass(frozen=True)
class ReadWindow:
    """One bounded log read; a deeper investigation asks for a wider window."""
    limit: int = 600
    max_bytes: int = 500_000
    since: float = 0.0
    until: float = 0.0
    boot_id: str = ""

    def widen(self, factor: int = 4) -> "ReadWindow":
        return ReadWindow(limit=self.limit * factor, max_bytes=self.max_bytes * factor,
                          since=self.since, until=self.until, boot_id=self.boot_id)


DEFAULT_LOG_WINDOW = ReadWindow()
RETAINED_LOG_LIMIT = 8000
PATTERN_MEMBER_LIMIT = 24
RANGE_PRESETS = (
    ("all", "All records", "list"),
    ("15m", "Past 15 minutes", "clock"),
    ("1h", "Past hour", "clock"),
    ("today", "Today", "calendar-days"),
    ("yesterday", "Yesterday", "calendar"),
    ("3d", "Last three days", "calendar-range"),
    ("boot", "Selected boot", "cpu"),
)
VIEWS: tuple[tuple[str, str, str], ...] = (
    ("all", "All", "list"),
    ("important", "Important", "triangle-alert"),
    ("system", "System", "server"),
    ("security", "Security", "shield"),
    ("hardware", "Hardware", "cpu"),
    ("applications", "Applications", "layout-grid"),
)
VIEW_KEYS = frozenset(key for key, _label, _icon in VIEWS)
VIEW_METHODS = {"field": "Captured field", "text": "Message text"}
MATCH_METHODS = {"contains": "Contains", "exact": "Exact"}
SEARCH_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("message", "Message", "MESSAGE"),
    ("unit", "Unit", "_SYSTEMD_UNIT"),
    ("user_unit", "User unit", "_SYSTEMD_USER_UNIT"),
    ("identifier", "Process", "SYSLOG_IDENTIFIER"),
    ("executable", "Executable", "_COMM"),
    ("boot", "Boot", "_BOOT_ID"),
    ("audit_context", "Audit context", "SELINUX_CONTEXT"),
    ("pid", "Process ID", "_PID"),
    ("job_type", "Job type", "JOB_TYPE"),
    ("code_func", "Code function", "CODE_FUNC"),
    ("message_id", "Message ID", "MESSAGE_ID"),
    ("source_file", "Source file", "SOURCE_FILE"),
)
SEARCH_FIELD_LABELS = {key: label for key, label, _journal in SEARCH_FIELDS}
FIELD_JOURNAL_KEYS = {key: journal for key, _label, journal in SEARCH_FIELDS}
FIELD_ALIASES = {
    "process": "identifier",
    "syslog_identifier": "identifier",
    "systemd_unit": "unit",
    "systemd_user_unit": "user_unit",
    "selinux_context": "audit_context",
    "boot_id": "boot",
}


def normalize_field(field: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (field or "").strip().lower()).strip("_")

SECURITY_IDENTIFIERS = frozenset({
    "audit", "auditd", "sudo", "pkexec", "sshd", "firewalld", "nftables", "polkitd",
})
HARDWARE_IDENTIFIERS = frozenset({
    "kernel", "systemd-udevd", "systemd-modules-load", "systemd-fsckd", "thermald",
})
SECURITY_TEXT = (
    ("avc", "denied"), ("failed password",), ("authentication failure",),
    ("sudo:",), ("pkexec",), ("firewall",),
)
HARDWARE_TEXT = ("firmware", "pci", "usb", "thermal", "disk error",
                 "bad blocks", "memory error", "smart attribute")
APP_SCOPE_RE = re.compile(r"^app-[a-z0-9.-]+-\d+\.scope$", re.IGNORECASE)


def normalize_view(view: str) -> str:
    return view if view in VIEW_KEYS else "all"


def range_window(preset: str, now: float | None = None) -> ReadWindow:
    """Turn a range preset into a bounded read window."""
    moment = time.time() if now is None else now
    if preset == "15m":
        return ReadWindow(since=moment - 900)
    if preset == "1h":
        return ReadWindow(since=moment - 3600)
    if preset == "today":
        start = datetime.datetime.fromtimestamp(moment).replace(
            hour=0, minute=0, second=0, microsecond=0)
        return ReadWindow(since=start.timestamp())
    if preset == "yesterday":
        today = datetime.datetime.fromtimestamp(moment).replace(
            hour=0, minute=0, second=0, microsecond=0)
        return ReadWindow(since=(today - datetime.timedelta(days=1)).timestamp(),
                          until=today.timestamp())
    if preset == "3d":
        return ReadWindow(since=moment - 3 * 86400)
    return ReadWindow()


@dataclass(frozen=True)
class BootRange:
    """The first and last record of one boot inside the active read window."""
    boot_id: str
    first: float
    last: float
    count: int = 0


@dataclass(frozen=True)
class FieldPredicate:
    """One structured search term against a captured field of a log record."""
    field: str
    match: str = "contains"
    value: str = ""

    @property
    def case_sensitive(self) -> bool:
        """An uppercase letter in the value is an explicit case-sensitive hint."""
        return any(char.isupper() for char in self.value)

    @property
    def journal_field(self) -> str:
        key = normalize_field(self.field)
        key = FIELD_ALIASES.get(key, key)
        known = FIELD_JOURNAL_KEYS.get(key)
        if known:
            return known
        raw = self.field.strip()
        return raw if re.fullmatch(r"[A-Z][A-Z0-9_]*", raw) else ""


@dataclass(frozen=True)
class Query:
    """One composed filter: free text, place filter, view, time range and boot.

    A preset is resolved into a fixed window when the Query is built, so a
    later render cannot silently move the "past hour" boundary. Text, the
    place filter and the semantic view stay here too, which makes one object
    the single input to the collector, the derived views and every page.
    """
    text: str = ""
    filter: str = "all"
    range: str = "all"
    view: str = "all"
    boot_id: str = ""
    since: float = 0.0
    until: float = 0.0
    predicates: tuple[FieldPredicate, ...] = ()

    @classmethod
    def build(cls, *, text: str = "", filter: str = "all", range: str = "all",
              now: float | None = None, boot_id: str = "",
              boot: BootRange | None = None, since: float = 0.0,
              until: float = 0.0, view: str = "all",
              predicates: tuple[FieldPredicate, ...] = ()) -> "Query":
        """Resolve a range preset and a boot range into fixed bounds."""
        bounds = range_window(range, now)
        if range == "boot" and boot is not None and boot.boot_id == boot_id:
            since, until = boot.first, boot.last
        elif range != "custom":
            since, until = bounds.since, bounds.until
        return cls(text=text, filter=filter, range=range, view=normalize_view(view),
                   boot_id=boot_id, since=since, until=until,
                   predicates=tuple(predicates))

    def window(self) -> ReadWindow:
        return ReadWindow(since=self.since, until=self.until,
                          boot_id=self.boot_id)

    def includes(self, entry: LogEntry) -> bool:
        """Whether a record is inside this query's time and boot window."""
        return in_window(entry, self.window())

    @property
    def free_text(self) -> str:
        """Free text is inactive while structured predicates own the entry value."""
        return "" if self.predicates else self.text

    def matches(self, *fields: object) -> bool:
        needle = self.free_text.strip().lower()
        return not needle or any(needle in str(field or "").lower()
                                 for field in fields)

    def matches_fields(self, entry: "LogEntry") -> bool:
        return all(field_matches(entry, predicate) for predicate in self.predicates)

    def with_text(self, value: str) -> "Query":
        return replace(self, text=value or "")

    def with_filter(self, value: str) -> "Query":
        return replace(self, filter=value or "all")

    def with_view(self, value: str) -> "Query":
        return replace(self, view=normalize_view(value))

    def with_predicates(self, values: tuple[FieldPredicate, ...]) -> "Query":
        return replace(self, predicates=tuple(values))

    def with_search_value(self, value: str) -> "Query":
        value = value or ""
        return replace(self, text=value,
                       predicates=tuple(replace(predicate, value=value)
                                        for predicate in self.predicates))

    def clear(self) -> "Query":
        return Query()

    def matches_view(self, entry: "LogEntry") -> bool:
        return in_view(entry, self.view)

    def with_range(self, key: str, *, now: float | None = None,
                   boot: BootRange | None = None) -> "Query":
        return Query.build(text=self.text, filter=self.filter, range=key,
                           now=now, boot_id=self.boot_id, boot=boot,
                           view=self.view, predicates=self.predicates)

    def with_boot(self, boot_id: str, *, boot: BootRange | None = None) -> "Query":
        if self.range == "boot":
            if not boot_id:
                return Query.build(text=self.text, filter=self.filter, range="all",
                                   view=self.view, predicates=self.predicates)
            return Query.build(text=self.text, filter=self.filter, range="boot",
                               boot_id=boot_id, boot=boot, view=self.view,
                                predicates=self.predicates)
        return replace(self, boot_id=boot_id)


def in_window(entry: LogEntry, window: ReadWindow) -> bool:
    """Whether a record belongs to the active time and boot window."""
    if window.since and entry.t < window.since:
        return False
    if window.until and entry.t > window.until:
        return False
    if window.boot_id and entry.boot_id and entry.boot_id != window.boot_id:
        return False
    return True


@dataclass
class SourceStatus:
    name: str
    ok: bool
    mode: str = "unavailable"          # live | partial | demo | unavailable
    detail: str = ""
    count: int = 0
    noun: str = "records"
    sampled: bool = False
    bytes_read: int = 0
    cached: bool = False
    sampled_at: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SourceResult:
    value: Any
    status: SourceStatus


@dataclass
class CounterSample:
    """One cumulative counter reading, stamped with its boot."""
    boot_id: str
    t: float
    value: int

    def delta_since(self, previous: CounterSample | None) -> int | None:
        """A delta only makes sense inside one boot and when time moves forward."""
        if previous is None or previous.boot_id != self.boot_id:
            return None
        if self.t < previous.t or self.value < previous.value:
            return None
        return self.value - previous.value


@dataclass
class Identity:
    hostname: str = ""
    os_name: str = ""
    os_version: str = ""
    os_variant: str = ""
    kernel: str = ""
    architecture: str = ""
    cpus: int = 0
    memory_bytes: int = 0
    hardware: str = ""
    firmware_date: str = ""
    virtualization: str = ""
    boot_id: str = ""
    uptime_seconds: int = 0


@dataclass
class Health:
    system_state: str = ""
    units_total: int = 0
    units_active: int = 0
    units_inactive: int = 0
    units_failed: int = 0
    jobs_queued: int = 0
    reloads: int = 0
    restarts: int = 0
    status_errno_units: int = 0
    error_log_rate: float = 0.0
    level: str = "unknown"             # good | warn | bad | unknown
    label: str = "Unknown"

    @property
    def reasons(self) -> list[str]:
        """The active triggers behind this level, each with its own value."""
        result: list[str] = []
        if self.units_failed:
            result.append("%d failed unit%s" %
                          (self.units_failed, "" if self.units_failed == 1 else "s"))
        if self.status_errno_units:
            result.append("%d unit%s with errno" %
                          (self.status_errno_units, "" if self.status_errno_units == 1 else "s"))
        if self.error_log_rate > 0:
            result.append("error rate %.1f/min" % self.error_log_rate)
        if self.system_state.lower() not in ("running", "ok", ""):
            result.append("system state %s" % self.system_state)
        if self.restarts:
            result.append("%d restart%s since boot" %
                          (self.restarts, "" if self.restarts == 1 else "s"))
        return result

    @classmethod
    def derive(cls, state: str, counts: dict[str, int], restarts: int,
               errno_units: int, error_rate: float, total: int) -> Health:
        active = counts.get("active", 0)
        inactive = counts.get("inactive", 0)
        failed = counts.get("failed", 0)
        concrete = failed > 0 or errno_units > 0 or error_rate > 1.0
        state_off = state.lower() not in ("running", "ok", "")
        if concrete:
            level = "bad"
        elif state_off or restarts or error_rate > 0:
            level = "warn"
        else:
            level = "good"
        label = {"good": "Healthy", "warn": "Needs a look",
                 "bad": "Degraded", "unknown": "Unknown"}[level]
        return cls(system_state=state, units_total=total, units_active=active,
                   units_inactive=inactive, units_failed=failed, restarts=restarts,
                   status_errno_units=errno_units, error_log_rate=error_rate,
                   level=level, label=label)


@dataclass
class Resource:
    """Per-unit resource row; values are cumulative since boot."""
    unit: str
    slice: str = ""
    cpu_total_ns: int = 0
    cpu_user_ns: int = 0
    cpu_system_ns: int = 0
    memory_current: int = 0
    memory_peak: int = 0
    io_read_bytes: int = 0
    io_read_ops: int = 0
    tasks: int = 0
    cpu_peak_ns: int = 0
    io_read_peak_bytes: int = 0
    tasks_peak: int = 0
    cpu_samples: list[CounterSample] = field(default_factory=list)

    def record_cpu(self, boot_id: str, t: float, value: int) -> int | None:
        sample = CounterSample(boot_id, t, value)
        delta = sample.delta_since(self.cpu_samples[-1] if self.cpu_samples else None)
        self.cpu_samples.append(sample)
        if len(self.cpu_samples) > 64:
            self.cpu_samples.pop(0)
        return delta


@dataclass
class Unit:
    name: str
    scope: str = "system"              # system | user
    active_state: str = ""
    load_state: str = ""
    enabled: str = ""
    description: str = ""
    n_restarts: int = 0
    status_errno: int = 0
    state_change_ts: float = 0.0
    active_ts: float = 0.0
    changes_last_hour: int = 0
    flapping: bool = False

    @property
    def failing(self) -> bool:
        return self.active_state == "failed" or self.status_errno != 0

    @property
    def restarting(self) -> bool:
        return self.n_restarts > 0 or self.flapping


@dataclass
class LogEntry:
    t: float
    unit: str
    priority: int
    message: str
    identifier: str = ""
    boot_id: str = ""
    cursor: str = ""
    user_unit: str = ""
    fields: dict[str, str] = field(default_factory=dict)

    @property
    def error(self) -> bool:
        return self.priority <= 3

    @property
    def level(self) -> str:
        return "ERROR" if self.priority <= 3 else "WARN" if self.priority <= 4 else "INFO"

    @property
    def tone(self) -> str:
        return "bad" if self.priority <= 3 else "warn" if self.priority <= 4 else "good"


@dataclass(frozen=True)
class ViewClassification:
    """Which views claim one record, and which of them used a text heuristic."""
    views: tuple[str, ...]
    trusted: tuple[str, ...]
    heuristic: tuple[str, ...]


def classify_entry(entry: LogEntry) -> ViewClassification:
    """Assign semantic views from captured fields first, then labelled text rules."""
    views: list[str] = []
    trusted: list[str] = []
    heuristic: list[str] = []

    def add(view: str, method: str) -> None:
        if view not in views:
            views.append(view)
            (trusted if method == "field" else heuristic).append(view)

    message = entry.message.lower()
    identifier = entry.identifier.lower()
    unit = entry.unit.lower()
    user_unit = entry.user_unit.lower()
    fields = {key.lower(): value for key, value in entry.fields.items()}

    if entry.priority <= 3:
        add("important", "field")

    if (fields.get("selinux_context") or identifier in SECURITY_IDENTIFIERS
            or unit in SECURITY_IDENTIFIERS):
        add("security", "field")
    elif any(all(part in message for part in parts) for parts in SECURITY_TEXT):
        add("security", "text")

    if (identifier in HARDWARE_IDENTIFIERS or unit in HARDWARE_IDENTIFIERS
            or any(key in fields for key in ("device", "subsystem", "udev"))):
        add("hardware", "field")
    elif any(part in message for part in HARDWARE_TEXT):
        add("hardware", "text")

    app_scope = bool(APP_SCOPE_RE.match(unit) or APP_SCOPE_RE.match(user_unit))
    if user_unit or app_scope:
        add("applications", "field")
    elif "app-flatpak-" in message:
        add("applications", "text")

    if not user_unit and not app_scope and not unit.startswith("user@") and (unit or identifier):
        add("system", "field")

    return ViewClassification(tuple(views), tuple(trusted), tuple(heuristic))


def in_view(entry: LogEntry, view: str) -> bool:
    """Whether a record belongs to a view; the All view never narrows."""
    return view == "all" or view in classify_entry(entry).views


def _captured(entry: LogEntry, *keys: str) -> tuple[str, ...]:
    values: list[str] = []
    for key in keys:
        value = entry.fields.get(key)
        if value:
            values.append(value)
    return tuple(values)


def field_values(entry: LogEntry, field: str) -> tuple[str, ...]:
    """Values of one searchable field, preferring the captured journal field."""
    key = normalize_field(field)
    if key == "message":
        values = _captured(entry, "MESSAGE") or (entry.message,)
    elif key in ("unit", "systemd_unit"):
        journal_record = "_SYSTEMD_UNIT" in entry.fields or "SYSLOG_IDENTIFIER" in entry.fields
        values = (_captured(entry, "_SYSTEMD_UNIT") if journal_record else (entry.unit,))
    elif key in ("user_unit", "systemd_user_unit"):
        values = _captured(entry, "_SYSTEMD_USER_UNIT", "USER_UNIT") or (entry.user_unit,)
    elif key in ("identifier", "process", "syslog_identifier"):
        values = _captured(entry, "SYSLOG_IDENTIFIER") or (entry.identifier,)
    elif key == "executable":
        values = _captured(entry, "_COMM", "COMM", "EXE", "EXECUTABLE")
    elif key in ("boot", "boot_id"):
        values = _captured(entry, "_BOOT_ID") or (entry.boot_id,)
    elif key in ("audit_context", "selinux_context"):
        values = _captured(entry, "SELINUX_CONTEXT", "AUDIT_CONTEXT")
    else:
        values = tuple(value for name, value in entry.fields.items()
                       if normalize_field(name) == key)
    return tuple(value for value in values if value)


def field_matches(entry: LogEntry, predicate: FieldPredicate) -> bool:
    """Whether one record satisfies a field predicate."""
    values = field_values(entry, predicate.field)
    if not values:
        return False
    needle = predicate.value
    if not needle:
        return True
    if predicate.match == "exact":
        return any(needle == value if predicate.case_sensitive
                   else needle.lower() == value.lower() for value in values)
    return any(needle in value if predicate.case_sensitive
               else needle.lower() in value.lower() for value in values)


def entry_matches(entry: LogEntry, query: Query) -> bool:
    """One entry-level predicate shared by the timeline and the view counts.

    The ``attention`` filter is pattern-level in Logs Analysis, so it does not
    narrow individual records here; view counts stay counts of records.
    """
    if not query.includes(entry):
        return False
    if query.filter == "errors" and not entry.error:
        return False
    return (query.matches(entry.message, entry.unit, entry.identifier)
            and query.matches_fields(entry))


def view_counts(entries: Iterable[LogEntry], query: Query) -> dict[str, int]:
    """How many records each view would show for the current query."""
    counts = {key: 0 for key, _label, _icon in VIEWS}
    for entry in entries:
        if not entry_matches(entry, query):
            continue
        counts["all"] += 1
        for view in classify_entry(entry).views:
            if view in counts:
                counts[view] += 1
    return counts


def entry_identity(entry: LogEntry) -> tuple[Any, ...]:
    """Stable identity for one record, used to deduplicate overlapping reads.

    A journal cursor is unique and survives message edits. File-sourced records
    have no cursor, so they fall back to boot, time, process and message; the
    source file is included because two files can log the same event.
    """
    if entry.cursor:
        return ("cursor", entry.cursor)
    process = ":".join(part for part in
                       (entry.identifier, entry.fields.get("_PID", "")) if part)
    return ("record", entry.boot_id, round(entry.t, 6), process,
            entry.message, entry.fields.get("SOURCE_FILE", ""))


def find_entry(entries: Iterable[LogEntry], key: str) -> LogEntry | None:
    """Resolve an entry item's key back to the record in the current snapshot."""
    return next((entry for entry in entries if repr(entry_identity(entry)) == key), None)


def format_full_time(timestamp: float) -> str:
    """An unambiguous time for details and copied records, unlike a row clock."""
    if not timestamp:
        return "—"
    return datetime.datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S.%f")


def entry_copy_text(entry: LogEntry) -> str:
    """The whole underlying record, not just a row title, for Copy details."""
    lines = ["Time: " + format_full_time(entry.t), "Level: " + entry.level]
    for name, value in (("Unit", entry.unit), ("User unit", entry.user_unit),
                        ("Identifier", entry.identifier), ("Boot ID", entry.boot_id),
                        ("Cursor", entry.cursor)):
        if value:
            lines.append("%s: %s" % (name, value))
    for key, value in sorted(entry.fields.items()):
        lines.append("%s: %s" % (key, value))
    lines.extend(("", entry.message))
    return "\n".join(lines)


def merge_logs(old: Iterable[LogEntry], new: Iterable[LogEntry], *,
               max_entries: int = RETAINED_LOG_LIMIT) -> list[LogEntry]:
    """Merge two windows without duplicates, newest first and bounded in size."""
    seen: set[tuple[Any, ...]] = set()
    merged: list[LogEntry] = []
    for entry in (*new, *old):
        key = entry_identity(entry)
        if key in seen:
            continue
        seen.add(key)
        merged.append(entry)
    merged.sort(key=lambda entry: (-entry.t, repr(entry_identity(entry))))
    return merged[:max(0, max_entries)]


@dataclass
class LogPattern:
    """A repeated message template, shown as one table row with a count.

    ``member_keys`` are bounded references to the newest matching entries.
    They let the details view show real occurrences without retaining another
    copy of each record; the full and folded derive paths build them the same
    way. Fixtures without references fall back to a key match over the logs.
    """
    template: str
    unit: str
    count: int
    errors: int = 0
    first_seen: float = 0.0
    last_seen: float = 0.0
    sample: str = ""
    member_keys: tuple[str, ...] = ()

    @property
    def ratio(self) -> float:
        return self.errors / self.count if self.count else 0.0


@dataclass
class TimelineEvent:
    t: float
    kind: str                          # unit | session | wifi | dns | ntp | oom | avc | app
    label: str
    unit: str = ""
    detail: str = ""


@dataclass
class AppFootprint:
    app_id: str
    name: str = ""
    scope: str = ""
    running: bool = False
    cpu_ns: int = 0
    cpu_peak_ns: int = 0
    memory_current: int = 0
    memory_peak: int = 0
    io_read_bytes: int = 0
    tasks: int = 0
    started: float = 0.0
    wall_seconds: float = 0.0
    errors: int = 0
    source: str = "flatpak"            # flatpak | desktop
    exec_cmd: str = ""                 # Exec line from a desktop file
    match_method: str = ""             # scope | cmdline | ambiguous | ""


@dataclass
class Connectivity:
    ssid: str = ""
    access_point: str = ""
    dns: list[str] = field(default_factory=list)
    dns_fallback: str = ""
    tailscale: str = ""
    derp: str = ""
    ntp: str = ""
    rate_limited: bool = False
    available: bool = False


@dataclass
class SecurityEvent:
    t: float
    kind: str                          # avc | auth | privilege | firewall
    label: str
    detail: str = ""
    context: str = ""


@dataclass
class BootInfo:
    boot_id: str
    kernel_start: float = 0.0
    graphical: float = 0.0
    slowest: list[tuple[str, float]] = field(default_factory=list)
    finish_monotonic: float = 0.0
    clock_stepped: bool = False

    @property
    def time_to_graphical(self) -> float | None:
        if self.finish_monotonic > 0:
            return self.finish_monotonic / 1_000_000.0
        if self.clock_stepped:
            return None
        if not self.kernel_start or not self.graphical:
            return None
        elapsed = self.graphical - self.kernel_start
        if 0 < elapsed <= MAX_BOOT_SECONDS:
            return elapsed
        return None


@dataclass
class Snapshot:
    taken: float = 0.0
    mode: str = "demo"                 # live | partial | demo
    boot_id: str = ""
    identity: Identity = field(default_factory=Identity)
    health: Health = field(default_factory=Health)
    resources: list[Resource] = field(default_factory=list)
    units: list[Unit] = field(default_factory=list)
    logs: list[LogEntry] = field(default_factory=list)
    patterns: list[LogPattern] = field(default_factory=list)
    timeline: list[TimelineEvent] = field(default_factory=list)
    apps: list[AppFootprint] = field(default_factory=list)
    connectivity: Connectivity = field(default_factory=Connectivity)
    security: list[SecurityEvent] = field(default_factory=list)
    boots: list[BootInfo] = field(default_factory=list)
    sources: list[SourceStatus] = field(default_factory=list)
    cursor: str = ""

    @property
    def source_ok(self) -> bool:
        return any(s.ok for s in self.sources)

    def status_for(self, name: str) -> SourceStatus | None:
        return next((s for s in self.sources if s.name == name), None)

    def visible_equal(self, other: "Snapshot | None", *, scope: str = "all") -> bool:
        """Whether a refresh changed anything the active place can show.

        ``taken`` and the cursor are metadata, not content, so they are
        excluded. A narrower scope still checks the sidebar counts, which are
        shared by every place.
        """
        if other is None:
            return False
        if self is other:
            return True
        counts = lambda s: (len(s.resources), len(s.units), len(s.patterns),
                            len(s.apps), len(s.sources))
        if counts(self) != counts(other):
            return False
        if scope == "all":
            fields = ("mode", "boot_id", "identity", "health", "resources", "units",
                      "logs", "patterns", "timeline", "apps", "connectivity",
                      "security", "boots", "sources")
        else:
            fields = {
                "overview": ("identity", "health", "resources", "units",
                             "connectivity", "boots", "mode"),
                "units": ("units", "health", "mode"),
                "logs": ("logs", "patterns", "timeline", "connectivity", "security",
                         "sources", "mode"),
                "logs-timeline": ("logs", "sources", "mode"),
                "apps": ("apps", "logs", "mode"),
                "sources": ("sources", "mode"),
            }.get(scope, ())
        return all(getattr(self, field) == getattr(other, field) for field in fields)

    def to_dict(self, *, redact: bool = True,
                choices: Redaction | None = None) -> dict[str, Any]:
        """Export as JSON-ready data, removing the chosen information."""
        data = asdict(self)
        if not redact:
            return data
        choices = choices or Redaction()

        def scrub(text: str) -> str:
            if choices.secrets:
                text = redact_secrets(text)
            if choices.urls:
                text = redact_urls(text)
            return text

        if choices.boot_id:
            data["boot_id"] = "<redacted>"
            if "boot_id" in data["identity"]:
                data["identity"]["boot_id"] = "<redacted>"
            for boot in (data.get("boots") or []):
                boot["boot_id"] = "<redacted>"
        for col in (data.get("logs") or []):
            col["message"] = scrub(col.get("message", ""))
            if choices.boot_id:
                col["boot_id"] = "<redacted>"
            if choices.secrets:
                col["cursor"] = "<redacted>"
        for pat in (data.get("patterns") or []):
            pat["template"] = scrub(pat.get("template", ""))
            pat["sample"] = scrub(pat.get("sample", ""))
            # Member keys are internal record references, not export data.
            pat["member_keys"] = []
        for event in (data.get("timeline") or []):
            event["detail"] = scrub(event.get("detail", ""))
            event["label"] = scrub(event.get("label", ""))
        for src in (data.get("security") or []):
            src["detail"] = scrub(src.get("detail", ""))
        _strip_sensitive(data, choices)
        return data


def _strip_sensitive(value: Any, choices: Redaction) -> None:
    """Recursively drop the field groups selected for redaction."""
    if isinstance(value, dict):
        for key in list(value):
            name = key.lower().replace("-", "").replace("_", "")
            if (name in BOOT_KEYS and choices.boot_id or
                    name in HARDWARE_ID_KEYS and choices.identifiers or
                    name in SECRET_KEYS and choices.secrets):
                value[key] = "<redacted>"
            else:
                _strip_sensitive(value[key], choices)
    elif isinstance(value, list):
        for item in value:
            _strip_sensitive(item, choices)


# --- fixture decoding -----------------------------------------------------

def _decode_list(value: Any, cls: type, **extra: Any) -> list:
    result = []
    for item in value or []:
        if isinstance(item, cls):
            result.append(item)
            continue
        kwargs = dict(item)
        allowed = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in kwargs.items() if k in allowed}
        # Counter samples are nested dicts; rebuild them.
        if cls is Resource and "cpu_samples" in kwargs:
            kwargs["cpu_samples"] = [CounterSample(**s) for s in kwargs["cpu_samples"]]
        for key, val in extra.items():
            kwargs.setdefault(key, val)
        result.append(cls(**kwargs))
    return result


def snapshot_from_dict(data: dict[str, Any]) -> Snapshot:
    """Load a snapshot from JSON (fixture or exported data)."""
    if data.get("schema") not in (None, "juno-snapshot-1"):
        raise ValueError("unknown snapshot schema: %r" % data.get("schema"))
    ident = Identity(**{k: v for k, v in (data.get("identity") or {}).items()
                        if k in {f.name for f in fields(Identity)}})
    health = Health(**{k: v for k, v in (data.get("health") or {}).items()
                       if k in {f.name for f in fields(Health)}})
    conn = Connectivity(**{k: v for k, v in (data.get("connectivity") or {}).items()
                           if k in {f.name for f in fields(Connectivity)}})
    patterns = _decode_list(data.get("patterns"), LogPattern)
    for pattern in patterns:
        pattern.member_keys = tuple(pattern.member_keys)
    boots = []
    for item in data.get("boots") or []:
        item = dict(item)
        item["slowest"] = [tuple(x) for x in item.get("slowest", [])]
        allowed = {f.name for f in fields(BootInfo)}
        boots.append(BootInfo(**{k: v for k, v in item.items() if k in allowed}))
    return Snapshot(
        taken=float(data.get("taken", 0.0)),
        mode=data.get("mode", "demo"),
        boot_id=data.get("boot_id", ""),
        identity=ident,
        health=health,
        resources=_decode_list(data.get("resources"), Resource),
        units=_decode_list(data.get("units"), Unit),
        logs=_decode_list(data.get("logs"), LogEntry),
        patterns=patterns,
        timeline=_decode_list(data.get("timeline"), TimelineEvent),
        apps=_decode_list(data.get("apps"), AppFootprint),
        connectivity=conn,
        security=_decode_list(data.get("security"), SecurityEvent),
        boots=boots,
        sources=_decode_list(data.get("sources"), SourceStatus),
        cursor=data.get("cursor", ""),
    )


def timestamp_us(value: Any) -> float:
    """systemd-report timestamps are microseconds since the epoch."""
    try:
        return float(value) / 1_000_000.0
    except (TypeError, ValueError):
        return 0.0


def now() -> float:
    return time.time()
