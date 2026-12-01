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
import os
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
    """One bounded log read; a deeper investigation asks for a wider window.

    The limit is the first screenful a place shows (Logs Timeline shows 250
    rows per load), so it must not cap what the read returns: the byte budget
    bounds the read and the retained total bounds memory.
    """
    limit: int = 8000
    max_bytes: int = 500_000
    since: float = 0.0
    until: float = 0.0
    boot_id: str = ""

    def widen(self, factor: int = 4) -> "ReadWindow":
        return ReadWindow(limit=self.limit * factor, max_bytes=self.max_bytes * factor,
                          since=self.since, until=self.until, boot_id=self.boot_id)


DEFAULT_LOG_WINDOW = ReadWindow()
RETAINED_LOG_LIMIT = DEFAULT_LOG_WINDOW.limit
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


SEARCH_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("message", "Message", "MESSAGE"),
    ("unit", "Unit", "_SYSTEMD_UNIT"),
    ("user_unit", "User unit", "_SYSTEMD_USER_UNIT"),
    ("identifier", "Process", "SYSLOG_IDENTIFIER"),
    ("executable", "Executable", "_COMM"),
    ("boot", "Boot", "_BOOT_ID"),
    ("audit_context", "Audit context", "SELINUX_CONTEXT"),
    ("pid", "Process ID", "_PID"),
    ("message_id", "Message ID", "MESSAGE_ID"),
    ("template", "Template", ""),
)
SEARCH_FIELD_LABELS = {key: label for key, label, _ in SEARCH_FIELDS}
FIELD_JOURNAL_KEYS = {key: journal for key, _, journal in SEARCH_FIELDS if journal}
FIELD_ALIASES = {
    "process": "identifier",
    "syslog_identifier": "identifier",
    "systemd_unit": "unit",
    "systemd_user_unit": "user_unit",
    "selinux_context": "audit_context",
    "boot_id": "boot",
}
MATCH_METHODS = {"contains": "Contains", "exact": "Exact"}


def normalize_field(field: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (field or "").strip().lower()).strip("_")


@dataclass(frozen=True)
class FieldPredicate:
    """One structured search term against a captured field of a log record."""
    field: str
    value: str
    match: str = "exact"                 # exact | contains

    @property
    def label(self) -> str:
        return "%s: %s" % (self.field.replace("_", " ").title(), self.value)

    @property
    def case_sensitive(self) -> bool:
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
    """One composed filter: free text, place filter, range, boot and predicates.

    A preset is resolved into a fixed window when the Query is built, so a
    later render cannot silently move the "past hour" boundary. Text, the
    place filter and field predicates stay here too, which makes one object
    the single input to the collector, the derived views and every page.
    """
    text: str = ""
    filter: str = "all"
    range: str = "all"
    boot_id: str = ""
    since: float = 0.0
    until: float = 0.0
    predicates: tuple[FieldPredicate, ...] = ()

    @classmethod
    def build(cls, *, text: str = "", filter: str = "all", range: str = "all",
              now: float | None = None, boot_id: str = "",
              boot: BootRange | None = None, since: float = 0.0,
              until: float = 0.0,
              predicates: tuple[FieldPredicate, ...] = ()) -> "Query":
        """Resolve a range preset and a boot range into fixed bounds."""
        bounds = range_window(range, now)
        if range == "boot" and boot is not None and boot.boot_id == boot_id:
            since, until = boot.first, boot.last
        elif range != "custom":
            since, until = bounds.since, bounds.until
        return cls(text=text, filter=filter, range=range, boot_id=boot_id,
                   since=since, until=until, predicates=tuple(predicates))

    def window(self) -> ReadWindow:
        return ReadWindow(since=self.since, until=self.until,
                          boot_id=self.boot_id)

    def includes(self, entry: LogEntry) -> bool:
        """Whether a record is inside this query's time and boot window."""
        return in_window(entry, self.window())

    @property
    def _active_text(self) -> str:
        return "" if self.predicates else self.text

    def matches(self, *fields: object) -> bool:
        needle = self._active_text.strip().lower()
        return not needle or any(needle in str(field or "").lower()
                                 for field in fields)

    def free_text_active(self) -> bool:
        return not self.predicates

    def with_text(self, value: str) -> "Query":
        return self.with_search_value(value)

    def with_filter(self, value: str) -> "Query":
        return replace(self, filter=value or "all")

    def with_predicates(self, values: tuple[FieldPredicate, ...]) -> "Query":
        return replace(self, predicates=tuple(values))

    def with_search_value(self, value: str) -> "Query":
        text = value or ""
        if self.predicates:
            active = self.predicates[0]
            updated = (FieldPredicate(active.field, text, active.match),) + self.predicates[1:]
            return replace(self, text=text, predicates=updated)
        return replace(self, text=text)

    def clear(self) -> "Query":
        return Query()

    @property
    def free_text(self) -> str:
        return self._active_text

    def predicate(self, field: str) -> FieldPredicate | None:
        return next((p for p in self.predicates if p.field == field), None)

    def with_predicate(self, field: str, value: str, *,
                       match: str = "exact") -> "Query":
        """Set one field predicate in place, keeping the predicate order stable."""
        updated: list[FieldPredicate] = []
        seen = False
        for predicate in self.predicates:
            if predicate.field == field:
                seen = True
                if value:
                    updated.append(FieldPredicate(field, value, match))
            else:
                updated.append(predicate)
        if value and not seen:
            updated.append(FieldPredicate(field, value, match))
        return replace(self, predicates=tuple(updated))

    def without_predicates(self, *names: str) -> "Query":
        drop = set(names)
        return replace(self, predicates=tuple(p for p in self.predicates
                                              if p.field not in drop))

    def clear_predicates(self) -> "Query":
        return replace(self, predicates=())

    def with_range(self, key: str, *, now: float | None = None,
                   boot: BootRange | None = None) -> "Query":
        return Query.build(text=self.text, filter=self.filter, range=key,
                           now=now, boot_id=self.boot_id, boot=boot,
                           predicates=self.predicates)

    def with_boot(self, boot_id: str, *, boot: BootRange | None = None) -> "Query":
        if self.range == "boot":
            if not boot_id:
                return Query.build(text=self.text, filter=self.filter, range="all",
                                   predicates=self.predicates)
            return Query.build(text=self.text, filter=self.filter, range="boot",
                               boot_id=boot_id, boot=boot, predicates=self.predicates)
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


NON_ALERTING_SYSTEM_STATES = frozenset({"running", "ok", "", "starting"})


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
    failed_unit_names: list[str] = field(default_factory=list)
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
        if self.system_state.lower() not in NON_ALERTING_SYSTEM_STATES:
            reason = "system state %s" % self.system_state
            if self.system_state.lower() == "degraded" and self.failed_unit_names:
                names = ", ".join(self.failed_unit_names[:3])
                extra = len(self.failed_unit_names) - 3
                if extra > 0:
                    names += " +%d more" % extra
                reason += " by " + names
            result.append(reason)
        if self.restarts:
            result.append("%d restart%s since boot" %
                          (self.restarts, "" if self.restarts == 1 else "s"))
        return result

    @property
    def degraded(self) -> bool:
        """Whether any trigger has moved this Health off healthy."""
        return self.level in ("warn", "bad")

    @classmethod
    def derive(cls, state: str, counts: dict[str, int], restarts: int,
               errno_units: int, error_rate: float, total: int) -> Health:
        active = counts.get("active", 0)
        inactive = counts.get("inactive", 0)
        failed = counts.get("failed", 0)
        concrete = failed > 0 or errno_units > 0 or error_rate > 1.0
        starting = state.lower() == "starting"
        state_off = state.lower() not in NON_ALERTING_SYSTEM_STATES
        if concrete:
            level = "bad"
        elif starting:
            level = "good"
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


FAILURE_DETAIL_LIMIT = 120


def failure_detail(name: str, snapshot: Snapshot, *,
                   limit: int | None = FAILURE_DETAIL_LIMIT) -> str:
    """All recorded facts for one failing unit, newest error message last."""
    unit = next((u for u in snapshot.units
                 if u.name == name and u.scope == "system"), None)
    if unit is None:
        unit = next((u for u in snapshot.units if u.name == name), None)
    if unit is None:
        return "No unit record in this snapshot."
    parts: list[str] = []
    if unit.description:
        parts.append(unit.description)
    if unit.active_state:
        parts.append(unit.active_state)
    if unit.status_errno:
        try:
            reason = os.strerror(unit.status_errno)
        except (ValueError, OverflowError):
            reason = ""
        label = "errno %d" % unit.status_errno
        if reason:
            label += " (%s)" % reason
        parts.append(label)
    latest = max((entry for entry in snapshot.logs
                  if entry.error and (entry.unit == name or
                                      entry.fields.get("_SYSTEMD_UNIT") == name)),
                 key=lambda entry: entry.t, default=None)
    if latest is not None:
        message = " ".join(latest.message.split())
        if limit is not None and len(message) > limit:
            message = message[:limit - 3] + "..."
        parts.append(message)
    return " · ".join(parts)


def health_copy_text(snapshot: Snapshot) -> str:
    """The full health verdict with every failing unit's record detail."""
    health = snapshot.health
    lines = ["Health: " + health.label]
    if health.system_state:
        lines.append("System state: " + health.system_state)
    lines.extend(health.reasons)
    for name in health.failed_unit_names:
        lines.append(name + ": " + failure_detail(name, snapshot, limit=None))
    return "\n".join(lines)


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
    inactive_exit_ts: float = 0.0
    changes_last_hour: int = 0
    flapping: bool = False
    security_score: float | None = None
    security_label: str = ""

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
    monotonic: float = 0.0              # seconds since boot, from the journal

    @property
    def error(self) -> bool:
        return self.priority <= 3

    @property
    def level(self) -> str:
        return "ERROR" if self.priority <= 3 else "WARN" if self.priority <= 4 else "INFO"

    @property
    def tone(self) -> str:
        return "bad" if self.priority <= 3 else "warn" if self.priority <= 4 else "good"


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


TRACEBACK_HEADER = "Traceback (most recent call last):"


def _seqnum(entry: LogEntry) -> int | None:
    try:
        return int(entry.fields.get("__SEQNUM", ""))
    except (TypeError, ValueError):
        return None


def _same_stream(a: LogEntry, b: LogEntry) -> bool:
    """Two journal records from one process's stream, not two processes."""
    return (a.unit == b.unit and a.user_unit == b.user_unit
            and a.identifier == b.identifier
            and a.fields.get("_PID") == b.fields.get("_PID")
            and a.fields.get("__SEQNUM_ID") == b.fields.get("__SEQNUM_ID"))


def _merge_traceback(block: list[LogEntry]) -> LogEntry:
    """One record from a traceback's lines, oldest first in ``block``."""
    header = block[0]
    newest = block[-1]
    fields = dict(newest.fields)
    fields["MESSAGE"] = "\n".join(entry.message for entry in block)
    return LogEntry(
        t=header.t, unit=header.unit, user_unit=header.user_unit,
        priority=header.priority, message=fields["MESSAGE"],
        identifier=header.identifier, boot_id=header.boot_id,
        cursor=newest.cursor, fields=fields,
    )


def group_tracebacks(entries: Iterable[LogEntry]) -> list[LogEntry]:
    """Join a Python traceback that journald split into one record per line.

    A service writes a traceback to stderr, and journald stores each line as
    its own record with consecutive ``__SEQNUM`` values and the same PID. A
    contiguous run that carries ``Traceback (most recent call last):`` is
    rebuilt into one entry from that header to the end of the run, so the
    timeline shows the exception once. The header keeps the time and the
    newest line keeps the cursor and the fields, so an incremental read
    skips the whole block.
    """
    items = list(entries)
    numbered = [(seq, entry) for entry in items
                if (seq := _seqnum(entry)) is not None]
    numbered.sort(key=lambda pair: pair[0])
    groups: dict[int, LogEntry] = {}
    index = 0
    while index < len(numbered):
        end = index + 1
        while (end < len(numbered)
               and numbered[end][0] == numbered[end - 1][0] + 1
               and _same_stream(numbered[end - 1][1], numbered[end][1])):
            end += 1
        run = [entry for _seq, entry in numbered[index:end]]
        start = next((at for at, entry in enumerate(run)
                      if entry.message.startswith(TRACEBACK_HEADER)), None)
        if start is not None and len(run) - start > 1:
            block = run[start:]
            merged = _merge_traceback(block)
            for entry in block:
                groups[_seqnum(entry)] = merged
        index = end
    if not groups:
        return items
    result: list[LogEntry] = []
    emitted: set[int] = set()
    for entry in items:
        merged = groups.get(_seqnum(entry))
        if merged is None:
            result.append(entry)
        elif id(merged) not in emitted:
            emitted.add(id(merged))
            result.append(merged)
    return result


@dataclass
class LogPattern:
    """A repeated message template, shown as one table row with a count.

    ``member_keys`` are bounded references to the newest matching entries.
    They let the details view show real occurrences without retaining another
    copy of each record; the full and folded derive paths build them the same
    way. Fixtures without references fall back to a key match over the logs.
    ``key_method`` names the grouping basis: a supplied MESSAGE_ID is stable
    across locales and numbering, otherwise the template text is the honest
    fallback. ``template`` is always a representative sample, not the key.
    """
    template: str
    unit: str
    count: int
    errors: int = 0
    first_seen: float = 0.0
    last_seen: float = 0.0
    sample: str = ""
    member_keys: tuple[str, ...] = ()
    key: str = ""                      # MESSAGE_ID when the emitter supplied one
    key_method: str = "text"           # id | text

    @property
    def ratio(self) -> float:
        return self.errors / self.count if self.count else 0.0

    @property
    def identity(self) -> str:
        """A row key that stays unique when two units share a template."""
        return self.unit + "\x1f" + (
            self.key if self.key_method == "id" and self.key else self.template)


@dataclass
class Classification:
    """One labelled fact about a record, with the method that produced it."""
    category: str                      # security | hardware | origin
    label: str
    method: str                        # field | heuristic
    detail: str = ""


@dataclass
class TimelineEvent:
    t: float
    kind: str                          # unit | session | wifi | dns | ntp | oom | avc | app
    label: str
    unit: str = ""
    detail: str = ""
    method: str = ""                   # field | heuristic | ""
    severity: str = ""                 # fail | warn | info, from the record priority


@dataclass
class EventGroup:
    """Repeated highlights folded into one row, newest group first.

    ``template`` collapses the newest detail so two different messages from one
    unit stay apart. It is a grouping key, never a replacement for the detail.
    """
    kind: str
    label: str
    unit: str
    detail: str
    severity: str = "info"
    method: str = ""
    count: int = 1
    first: float = 0.0
    last: float = 0.0
    template: str = ""
    occurrences: tuple[tuple[float, str], ...] = ()  # newest first: stamp, message

    @property
    def recurring(self) -> bool:
        return self.count > 1


@dataclass
class PatternUnit:
    """One message source: its patterns, totals and share of the read window."""
    unit: str
    patterns: list[LogPattern] = field(default_factory=list)
    count: int = 0
    errors: int = 0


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
    icon: str = ""                     # Icon= value from a desktop file or app-id
    match_method: str = ""             # scope | cmdline | ambiguous | ""


@dataclass
class Connectivity:
    ssid: str = ""
    access_point: str = ""
    ethernet: str = ""
    dns: list[str] = field(default_factory=list)
    dns_fallback: str = ""
    tailscale: str = ""
    derp: str = ""
    ntp: str = ""
    rate_limited: bool = False
    available: bool = False


@dataclass
class NetworkInfo:
    ssid: str = ""
    access_point: str = ""
    ethernet: str = ""
    dns: list[str] = field(default_factory=list)
    tailscale: str = ""
    derp: str = ""
    ntp: str = ""


@dataclass
class HardwareGroup:
    """One device: its records, error count and span in the current window."""
    device: str
    count: int = 0
    errors: int = 0
    first: float = 0.0
    last: float = 0.0
    method: str = ""                   # field | heuristic
    occurrences: tuple[tuple[float, str, bool], ...] = ()  # t, message, error


@dataclass
class HardwareScope:
    """What the device table folded, and how complete that read was.

    ``source`` is ``boot`` when the table came from the selected boot's
    journal, or ``window`` when the boot read failed and the bounded log
    window is all there is. ``corrected`` counts records whose recorded time
    came from an unsynced clock and was rebuilt from the boot clock.
    """
    source: str = "window"             # boot | window
    boot_id: str = ""
    records: int = 0
    corrected: int = 0
    first: float = 0.0
    last: float = 0.0
    complete: bool = False
    detail: str = ""


@dataclass
class SecurityEvent:
    t: float
    kind: str                          # avc | auth | privilege | firewall
    label: str
    detail: str = ""
    context: str = ""
    method: str = ""                   # field | ""


@dataclass
class BootInfo:
    boot_id: str
    kernel_start: float = 0.0
    graphical: float = 0.0
    slowest: list[tuple[str, float, float]] = field(default_factory=list)
    finish_monotonic: float = 0.0
    clock_stepped: bool = False
    steps: list[tuple[str, float, float]] = field(default_factory=list)
    firmware_monotonic: float = 0.0
    loader_monotonic: float = 0.0
    initrd_monotonic: float = 0.0
    userspace_monotonic: float = 0.0
    blame: list[tuple[str, float]] = field(default_factory=list)
    critical_chain: list[dict[str, object]] = field(default_factory=list)
    user_blame: list[tuple[str, float]] = field(default_factory=list)
    user_critical_chain: list[dict[str, object]] = field(default_factory=list)

    @property
    def kernel_time(self) -> float | None:
        if self.initrd_monotonic > 0:
            return self.initrd_monotonic / 1_000_000.0
        if self.userspace_monotonic > 0 and self.finish_monotonic > 0:
            return None
        return None

    @property
    def initrd_time(self) -> float | None:
        if self.initrd_monotonic > 0 and self.userspace_monotonic > 0:
            val = (self.userspace_monotonic - self.initrd_monotonic) / 1_000_000.0
            return val if val >= 0 else None
        return None

    @property
    def userspace_time(self) -> float | None:
        if self.userspace_monotonic > 0 and self.finish_monotonic > 0:
            val = (self.finish_monotonic - self.userspace_monotonic) / 1_000_000.0
            return val if val >= 0 else None
        return None

    @property
    def firmware_time(self) -> float | None:
        if self.firmware_monotonic > 0:
            return self.firmware_monotonic / 1_000_000.0
        return None

    @property
    def loader_time(self) -> float | None:
        if self.loader_monotonic > 0:
            return self.loader_monotonic / 1_000_000.0
        return None

    @property
    def boot_phases(self) -> list[tuple[str, float]]:
        phases: list[tuple[str, float]] = []
        ft = self.firmware_time
        lt = self.loader_time
        kt = self.kernel_time
        it = self.initrd_time
        ut = self.userspace_time
        if ft is not None:
            phases.append(("firmware", ft))
        if lt is not None:
            phases.append(("loader", lt))
        if kt is not None:
            phases.append(("kernel", kt))
        if it is not None:
            phases.append(("initrd", it))
        if ut is not None:
            phases.append(("userspace", ut))
        return phases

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

    def start_is_recent(self, now: float) -> bool:
        """Whether boot start sits in the 24 h window ending at the snapshot."""
        if not self.kernel_start or not now:
            return False
        age = now - self.kernel_start
        return 0 <= age <= MAX_BOOT_SECONDS

    def boot_window(self, now: float) -> tuple[float, float] | None:
        """The wall-clock span from kernel start to graphical finish.

        None when boot start is missing, older than MAX_BOOT_SECONDS, or not
        before the finish. A wider span means two clocks were mixed, and a span
        that runs backwards means a synthetic start, so neither is evidence for
        ranking units.
        """
        if not (self.kernel_start and self.graphical and now):
            return None
        if not 0 < now - self.kernel_start <= MAX_BOOT_SECONDS:
            return None
        if self.graphical <= self.kernel_start:
            return None
        return self.kernel_start, self.graphical


@dataclass
class Snapshot:
    taken: float = 0.0
    mode: str = "unavailable"          # live | partial | cached | demo | unavailable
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
    network: NetworkInfo = field(default_factory=NetworkInfo)
    security: list[SecurityEvent] = field(default_factory=list)
    hardware: list[HardwareGroup] = field(default_factory=list)
    hardware_scope: HardwareScope = field(default_factory=HardwareScope)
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
                      "network", "security", "hardware", "hardware_scope", "boots",
                      "sources")
        else:
            fields = {
                "overview": ("identity", "health", "resources", "units",
                             "connectivity", "network", "boots", "mode"),
                "units": ("units", "health", "mode"),
                "logs": ("logs", "patterns", "timeline", "connectivity", "security", "hardware",
                         "sources", "mode"),
                "hardware": ("logs", "hardware", "hardware_scope", "sources", "mode"),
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


def empty_snapshot() -> Snapshot:
    """An honest starting snapshot before any source has been read."""
    return Snapshot(taken=time.time(), mode="unavailable")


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
    network = NetworkInfo(**{k: v for k, v in (data.get("network") or {}).items()
                             if k in {f.name for f in fields(NetworkInfo)}})
    patterns = _decode_list(data.get("patterns"), LogPattern)
    for pattern in patterns:
        pattern.member_keys = tuple(pattern.member_keys)
    hardware_raw = _decode_list(data.get("hardware"), HardwareGroup)
    for group in hardware_raw:
        group.occurrences = tuple(tuple(row) for row in group.occurrences)
    scope_raw = data.get("hardware_scope") or {}
    hardware_scope = HardwareScope(**{
        k: v for k, v in scope_raw.items()
        if k in {f.name for f in fields(HardwareScope)}})
    boots = []
    for item in data.get("boots") or []:
        item = dict(item)
        for key, width in (("slowest", 3), ("steps", 3)):
            item[key] = [tuple(row) for row in item.get(key, [])
                         if isinstance(row, (list, tuple)) and len(row) == width]
        item["blame"] = [tuple(row) for row in item.get("blame", [])
                          if isinstance(row, (list, tuple)) and len(row) == 2]
        item["user_blame"] = [tuple(row) for row in item.get("user_blame", [])
                              if isinstance(row, (list, tuple)) and len(row) == 2]
        for key in ("critical_chain", "user_critical_chain"):
            if key in item:
                chain = item.get(key) or []
                item[key] = [dict(row) for row in chain if isinstance(row, dict)]
        allowed = {f.name for f in fields(BootInfo)}
        boots.append(BootInfo(**{k: v for k, v in item.items() if k in allowed}))
    return Snapshot(
        taken=float(data.get("taken", 0.0)),
        mode=data.get("mode", "unavailable"),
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
        network=network,
        security=_decode_list(data.get("security"), SecurityEvent),
        hardware=hardware_raw,
        hardware_scope=hardware_scope,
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


def boot_start(logs: Iterable[LogEntry]) -> float:
    """The earliest plausible journal stamp, or 0 when none is plausible.

    The kernel logs before the clock is set, so a first record stamped near the
    epoch is the unset clock rather than the boot. Such a stamp would otherwise
    stretch every boot span by decades.
    """
    found = [entry.t for entry in logs if entry.t and entry.t > MAX_BOOT_SECONDS]
    return min(found, default=0.0)


def now() -> float:
    return time.time()
