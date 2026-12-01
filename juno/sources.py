"""Real data providers.

Every provider takes an injected command runner and filesystem roots so the
tests can drive it with fake commands and fake /proc and /sys trees.  A missing
or denied source returns an honest, failed SourceStatus — never fabricated
zeros.  Heavy I/O stays out of the GTK thread; the collector calls these.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Sequence

from .model import (DEFAULT_LOG_WINDOW, LogEntry, NetworkInfo, ReadWindow,
                    RETAINED_LOG_LIMIT, Resource, SourceResult, SourceStatus,
                    group_tracebacks, in_window, merge_logs)

Runner = Callable[[list[str], int], tuple[int, str, str]]


@dataclass
class _Cached:
    """One last-good result for a slow-changing provider."""
    value: Any
    status: SourceStatus
    at: float

JOURNAL_FIELDS = (
    "MESSAGE", "PRIORITY", "_PID", "_COMM", "_SYSTEMD_UNIT",
    "_SYSTEMD_USER_UNIT", "SYSLOG_IDENTIFIER", "MESSAGE_ID", "_BOOT_ID",
    "__CURSOR", "__REALTIME_TIMESTAMP", "_SOURCE_REALTIME_TIMESTAMP",
    "__MONOTONIC_TIMESTAMP", "USER_UNIT", "CODE_FUNC", "SELINUX_CONTEXT",
)

# A bounded journal read keeps a refresh cheap; the noise leaderboard needs a
# sample, not the whole boot. Callers can raise it for a deep investigation.
JOURNAL_LIMIT = 1500

# A full read triggers one wider read so a burst is captured instead of being
# left behind; this is the hard ceiling for that catch-up read.
JOURNAL_MAX_LIMIT = 8000

# The journal is the primary log source: one time-ordered stream across every
# unit and session. Plain *.log files are read only when the journal is
# unreadable (or on request with JUNO_USE_JOURNAL=0); a tail per file keeps
# that fallback bounded.
LOG_FILE_ROOTS = ("/var/log",)
LOG_FILE_LIMIT = 300

# The device table reads one whole boot, not the glance-sized log window:
# device records cluster at boot and would otherwise scroll out of reach. The
# caps keep one pathological boot from eating memory; a read that hits either
# cap is labelled sampled.
BOOT_SCAN_LIMIT = 100_000
BOOT_SCAN_MAX_BYTES = 24_000_000

# Connectivity is read from a few bounded host commands; none of them scans
# logs or blocks on a daemon that is not running.
NETWORK_COMMANDS = (
    ("nmcli", ("nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status")),
    ("wifi", ("nmcli", "-t", "-f", "IN-USE,BSSID,SSID", "device", "wifi", "list")),
    ("dns", ("resolvectl", "dns")),
    ("tailscale", ("tailscale", "status", "--json", "--peers=false")),
    ("ntp", ("timedatectl", "show", "-p", "NTPSynchronized", "-p", "NTP")),
)

# Installed apps and unit-file enablement cannot change several times inside a
# glance. They are read at most once per window and reused in between, with the
# fetch time carried on the status so the UI can show the sample age.
SLOW_PROVIDER_TTL = 180.0

# Desktop entries are a slow inventory. Flatpak export directories are left out
# on purpose: those apps already come from the primary flatpak scope provider.
DESKTOP_ROOTS = ("/usr/share/applications", "/usr/local/share/applications",
                 "~/.local/share/applications")
DESKTOP_FILE_LIMIT = 400

_LEVELS = {
    "EMERG": 0, "ALERT": 1, "CRIT": 2, "CRITICAL": 2, "ERR": 3, "ERROR": 3,
    "WARNING": 4, "WARN": 4, "NOTICE": 5, "INFO": 6, "DEBUG": 7, "TRACE": 7,
}
_SYSLOG_RE = re.compile(
    r"^(?P<month>[A-Z][a-z]{2})\s+(?P<day>\d{1,2})\s+(?P<clock>\d{2}:\d{2}:\d{2})\s+"
    r"(?P<host>\S+)\s+(?P<tag>[\w./@-]+?)(?:\[(?P<pid>\d+)\])?:\s+(?P<message>.*)$"
)
_ISO_RE = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})[T ](?P<clock>\d{2}:\d{2}:\d{2})"
    r"(?:[.,]\d+)?(?P<zone>Z|[+-]\d{2}:?\d{2})?\s+"
    r"(?:\[(?P<pid>\d+)\]\s+)?(?:(?P<level>[A-Z]+)\s+)?(?P<message>.*)$"
)
_MONTHS = {name: index for index, name in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}


def parse_log_line(line: str, *, source: str = "") -> LogEntry | None:
    """Parse one syslog or ISO-8601 *.log line into a LogEntry.

    Returns None for unrecognised or blank lines so a file with a mixed format
    still yields its useful entries instead of failing the whole provider.
    """
    text = line.strip()
    if not text:
        return None
    tag, message, priority, t, pid = "", text, 6, 0.0, ""
    match = _ISO_RE.match(text)
    if match:
        stamp = match.group("date") + "T" + match.group("clock")
        zone = match.group("zone") or ""
        if zone in ("Z", ""):
            stamp += "+00:00" if zone else ""
        else:
            stamp += zone
        try:
            parsed = datetime.datetime.fromisoformat(stamp)
            t = parsed.timestamp() if parsed.tzinfo else parsed.replace(
                tzinfo=datetime.timezone.utc).timestamp()
        except ValueError:
            t = 0.0
        level = (match.group("level") or "").upper()
        priority = _LEVELS.get(level, 6)
        message = match.group("message")
        pid = match.group("pid") or ""
    else:
        match = _SYSLOG_RE.match(text)
        if not match:
            return None
        month = _MONTHS.get(match.group("month"), 1)
        day = int(match.group("day"))
        hour, minute, second = (int(part) for part in match.group("clock").split(":"))
        try:
            t = datetime.datetime(datetime.datetime.now().year, month, day,
                                  hour, minute, second).timestamp()
        except ValueError:
            t = 0.0
        tag = match.group("tag")
        message = match.group("message")
        pid = match.group("pid") or ""
    low = message.lower()
    if "error" in low or "failed" in low or "denied" in low:
        priority = min(priority, 3)
    elif "warning" in low or "warn" in low:
        priority = min(priority, 4)
    fields = {"SOURCE_FILE": source} if source else {}
    if pid:
        fields["_PID"] = pid
    return LogEntry(t=t, unit=tag, priority=priority, message=message[:2000],
                    identifier=tag, fields=fields)


def default_report_binary() -> str:
    """systemd-report is often installed outside PATH on Fedora derivatives."""
    found = shutil.which("systemd-report")
    if found:
        return found
    for candidate in ("/usr/lib/systemd/systemd-report",
                      "/usr/libexec/systemd/systemd-report"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return "systemd-report"  # reported honestly as unavailable if absent


def system_runner(argv: list[str], timeout: int) -> tuple[int, str, str]:
    """The production runner: one bounded subprocess per call."""
    completed = subprocess.run(
        argv, capture_output=True, text=True, errors="replace", timeout=timeout,
        check=False,
    )
    return completed.returncode, completed.stdout, completed.stderr


def valid_cursor(value: str | None) -> bool:
    """A structurally usable cursor: bounded, printable and free of whitespace.

    This checks shape, not authenticity. A cursor that is well-formed but from
    another boot is handled by the collector, which drops it on boot change.
    """
    if not value or len(value) > 4096:
        return False
    return not any(char.isspace() or ord(char) < 32 for char in value)


def decode_unit(name: str) -> str:
    """systemd escapes dashes as \\x2d and spaces as \\x20 in object names."""
    def replace(match: re.Match[str]) -> str:
        return bytes([int(match.group(1), 16)]).decode("utf-8", "replace")
    return re.sub(r"\\x([0-9a-fA-F]{2})", replace, name)


def desktop_exec_name(exec_line: str) -> str:
    """Executable basename from a desktop file's Exec command."""
    command = re.sub(r"%+[a-zA-Z]", " ", exec_line or "").strip()
    if not command:
        return ""
    return os.path.basename(command.split()[0]).lower()


def parse_desktop_file(path: Path) -> dict[str, str] | None:
    """Name, Exec and desktop id from one file; None when it is not usable.

    Only the primary ``[Desktop Entry]`` group is read, so an action's Exec
    line cannot be mistaken for the app's command. Hidden entries, non-app
    types and entries without a name or command are ignored.
    """
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return None
    fields: dict[str, str] = {}
    in_group = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            in_group = line == "[Desktop Entry]"
            continue
        if not in_group or "=" not in line:
            continue
        key, _, value = line.partition("=")
        fields.setdefault(key.strip(), value.strip())
    if fields.get("Hidden", "").lower() == "true":
        return None
    if fields.get("NoDisplay", "").lower() == "true":
        return None
    if fields.get("Type", "Application") != "Application":
        return None
    name = fields.get("Name", "")
    exec_line = fields.get("Exec", "")
    if not name or not exec_line:
        return None
    return {"app_id": path.name, "name": name, "exec_cmd": exec_line,
            "exec_name": desktop_exec_name(exec_line),
            "icon": fields.get("Icon", "")}


def match_name(value: str) -> str:
    """Normalise a scope, executable or desktop command for comparison.

    Trailing numeric suffixes and the ``app-`` prefix are unit and PID churn,
    not identity. Separators are folded so ``foo-bar`` and ``foo.bar`` agree.
    """
    text = (value or "").lower()
    text = re.sub(r"\.(appimage|flatpak)$", "", text)
    text = re.sub(r"\.(scope|service)$", "", text)
    text = re.sub(r"@\d+$", "", text)
    text = re.sub(r"-\d+$", "", text)
    if text.startswith("app-"):
        text = text[4:]
    return text.replace("_", "-").replace(".", "-")


def _nmcli_fields(line: str) -> list[str]:
    parts = re.split(r"(?<!\\):", line)
    return [re.sub(r"\\(.)", r"\1", part) for part in parts]


def parse_network(replies: dict[str, str]) -> NetworkInfo:
    net = NetworkInfo()
    devices = []
    for line in (replies.get("nmcli") or "").splitlines():
        parts = _nmcli_fields(line)
        if len(parts) < 4:
            continue
        devices.append((parts[0], parts[1], parts[2], ":".join(parts[3:])))
    wifi_device = ""
    wired: list[tuple[str, str]] = []
    for device, kind, state, connection in devices:
        if kind == "wifi":
            if state.startswith("connected"):
                wifi_device = device
                net.ssid = connection or "Connected"
            elif not net.ssid:
                net.ssid = "disconnected"
        elif kind == "ethernet":
            wired.append((device, state))
    net.ethernet = next(("Connected · " + device for device, state in wired
                         if state.startswith("connected")), "Wired")
    if wifi_device:
        for line in (replies.get("wifi") or "").splitlines():
            parts = _nmcli_fields(line)
            if len(parts) >= 3 and parts[0].strip() == "*":
                net.access_point = parts[1]
                net.ssid = net.ssid or parts[2]
                break
    for line in (replies.get("dns") or "").splitlines():
        if ":" not in line:
            continue
        for address in line.split(":", 1)[1].split():
            if address not in net.dns:
                net.dns.append(address)
    try:
        tailscale = json.loads(replies.get("tailscale") or "")
    except ValueError:
        tailscale = {}
    if isinstance(tailscale, dict) and tailscale:
        backend = str(tailscale.get("BackendState") or "")
        if backend == "Stopped":
            net.tailscale = "stopped"
            net.derp = "offline"
        elif backend == "Running":
            net.tailscale = "connected"
            net.derp = "connected"
        elif backend:
            net.tailscale = backend.lower()
        health = " ".join(str(item) for item in (tailscale.get("Health") or [])).lower()
        if "derp" in health or "relay" in health:
            net.derp = "degraded"
    values = dict(line.split("=", 1) for line in (replies.get("ntp") or "").splitlines()
                  if "=" in line)
    if values.get("NTPSynchronized") == "yes":
        net.ntp = "synchronized"
    elif values.get("NTP") == "yes":
        net.ntp = "syncing"
    elif values.get("NTP") == "no":
        net.ntp = "disabled"
    return net


class Sources:
    """All host providers, with injectable commands and filesystem roots."""

    def __init__(self, runner: Runner | None = None, *, proc_root: str = "/proc",
                 cgroup_root: str = "/sys/fs/cgroup", journal: str = "journalctl",
                 report: str | None = None, systemctl: str = "systemctl",
                 flatpak: str = "flatpak", timeout: int = 8,
                 log_roots: Sequence[str] | None = None,
                 log_limit: int = LOG_FILE_LIMIT,
                 slow_ttl: float = SLOW_PROVIDER_TTL,
                desktop_roots: Sequence[str] | None = None,
                 disk_cache: bool = True) -> None:
        self.runner = runner or system_runner
        self.proc_root = Path(proc_root)
        self.cgroup_root = Path(cgroup_root)
        self.desktop_roots = list(DESKTOP_ROOTS if desktop_roots is None else desktop_roots)
        self.journal_bin = journal
        self.report_bin = report or default_report_binary()
        self.systemctl_bin = systemctl
        self.flatpak_bin = flatpak
        self.timeout = timeout
        self.slow_ttl = max(0.0, slow_ttl)
        self._slow_cache: dict[str, _Cached] = {}
        self.cursor: str = ""
        self._boot: dict[str, Any] = {}
        self._disk_cache_enabled = bool(disk_cache)
        configured = os.environ.get("JUNO_LOG_DIRS")
        roots = (configured.split(os.pathsep) if configured else None) or LOG_FILE_ROOTS
        self.log_roots = list(roots) if log_roots is None else list(log_roots)
        self.log_limit = max(1, log_limit)

    # -- helpers -----------------------------------------------------------

    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        return self.runner(argv, self.timeout)

    @staticmethod
    def _status(name: str, code: int, stderr: str, count: int = 0,
                *, detail: str = "", noun: str = "records") -> SourceStatus:
        ok = code == 0
        words = (stderr or "").strip().splitlines()
        if detail:
            reason = detail
        elif words:
            reason = words[-1]
        elif ok and count:
            reason = "%d %s" % (count, noun)
        else:
            reason = "ok" if ok else "no output"
        return SourceStatus(name=name, ok=ok, mode="live" if ok else "unavailable",
                            detail=reason, count=count, noun=noun)

    def _slow(self, key: str, fetch: Callable[[], SourceResult], *,
              force: bool = False) -> SourceResult:
        """Reuse a last-good slow result until its TTL expires or force is set.

        A cache hit is a new SourceResult with a fresh status object, so the
        cached status is never mutated and the sample age stays truthful.
        """
        hit = self._slow_cache.get(key)
        now = time.time()
        if hit and not force and now - hit.at < self.slow_ttl:
            status = replace(hit.status, cached=True, sampled_at=hit.at,
                             detail=hit.status.detail + "; cached")
            return SourceResult(hit.value, status)
        result = fetch()
        result.status.sampled_at = now
        if result.status.ok:
            # An unavailable provider must be retried, not frozen for the TTL.
            self._slow_cache[key] = _Cached(result.value, result.status, now)
        else:
            self._slow_cache.pop(key, None)
        return result

    # -- providers ---------------------------------------------------------

    def systemd_report(self, *, user: bool = False) -> SourceResult:
        argv = [self.report_bin, "generate", "--json=short"]
        if user:
            argv.append("--user")
        name = "systemd-report --user" if user else "systemd-report"
        try:
            code, out, err = self._run(argv)
        except (OSError, subprocess.SubprocessError) as exc:
            return SourceResult([], SourceStatus(name, False, "unavailable", str(exc)))
        try:
            payload = json.loads(out)
            metrics = list(payload.get("metrics") or [])
        except (ValueError, TypeError) as exc:
            return SourceResult([], self._status(name, code or 1,
                                                 err or "invalid JSON: %s" % exc))
        return SourceResult(metrics, self._status(name, code, err, len(metrics)))

    def log_files(self, *, window: ReadWindow | None = None) -> SourceResult:
        """Read a windowed tail of *.log files instead of shelling out for logs.

        Unreadable files are skipped and reported in the status detail; a host
        with no readable files is honestly unavailable, so the collector can
        fall back to the journal. Returns newest entries first. A read that hit
        its row or byte budget is labelled sampled, not presented as complete.
        """
        name = "*.log files"
        window = window or DEFAULT_LOG_WINDOW
        limit = max(1, self.log_limit if window is DEFAULT_LOG_WINDOW else window.limit)
        # A hard stop at the file provider's default row count would hide
        # history the screen still has room for. Stop at the retained total
        # instead; the byte budget is what keeps the read bounded.
        keep = max(limit, min(window.limit, RETAINED_LOG_LIMIT))
        budget = max(1, window.max_bytes)
        entries: list[LogEntry] = []
        files: list[str] = []
        unreadable: list[str] = []
        bytes_read = 0
        sampled = False
        for root in self.log_roots:
            folder = Path(root).expanduser()
            if not folder.is_dir():
                unreadable.append(str(folder))
                continue
            try:
                paths = sorted(folder.glob("*.log"))
            except OSError as exc:
                unreadable.append("%s: %s" % (folder, exc))
                continue
            for path in paths:
                if not path.is_file():
                    continue
                if bytes_read >= budget:
                    sampled = True
                    continue
                remaining = max(1, budget - bytes_read)
                try:
                    lines, read_bytes, partial = self._tail_lines(path, remaining)
                except OSError:
                    unreadable.append(path.name)
                    continue
                bytes_read += read_bytes
                if partial or read_bytes >= remaining:
                    sampled = True
                before = len(entries)
                for line in lines[-keep:]:
                    entry = parse_log_line(line, source=path.name)
                    if entry is not None and in_window(entry, window):
                        entries.append(entry)
                if len(entries) > before:
                    files.append(path.name)
        entries.sort(key=lambda entry: -entry.t)
        if files:
            detail = "%d records from %d files" % (len(entries), len(files))
            if unreadable:
                detail += "; %d unreadable" % len(unreadable)
            if sampled:
                detail += "; sampled at %d bytes" % bytes_read
            status = SourceStatus(name, True, "live", detail, len(entries),
                                  sampled=sampled, bytes_read=bytes_read)
        else:
            reason = unreadable[0] if unreadable else "no *.log files found"
            status = SourceStatus(name, False, "unavailable", reason,
                                  bytes_read=bytes_read)
        return SourceResult(entries, status)

    @staticmethod
    def _journal_entries(out: str, budget: int, window: ReadWindow | None
                         ) -> tuple[list[LogEntry], int, int, str, bool]:
        """Parse journal JSON lines under one byte budget.

        ``window`` is applied per record when given; the boot scan passes
        None so one read can serve every time range.
        """
        entries: list[LogEntry] = []
        lines_seen = 0
        bytes_seen = 0
        last = ""
        for line in (out or "").splitlines():
            line = line.strip()
            if not line:
                continue
            lines_seen += 1
            bytes_seen += len(line.encode("utf-8", "replace")) + 1
            if bytes_seen > budget:
                break
            try:
                item = json.loads(line)
            except ValueError:
                continue
            try:
                t = int(item.get("__REALTIME_TIMESTAMP") or
                        item.get("_SOURCE_REALTIME_TIMESTAMP") or 0) / 1_000_000.0
            except (TypeError, ValueError):
                t = 0.0
            try:
                priority = int(item.get("PRIORITY", 7))
            except (TypeError, ValueError):
                priority = 7
            try:
                monotonic = int(item.get("__MONOTONIC_TIMESTAMP") or 0) / 1_000_000.0
            except (TypeError, ValueError):
                monotonic = 0.0
            fields = {k: str(v) for k, v in item.items() if k.isupper()}
            entry = LogEntry(
                t=t,
                unit=item.get("_SYSTEMD_UNIT") or item.get("SYSLOG_IDENTIFIER") or "",
                user_unit=item.get("_SYSTEMD_USER_UNIT") or item.get("USER_UNIT") or "",
                priority=priority,
                message=str(item.get("MESSAGE", "")),
                identifier=item.get("SYSLOG_IDENTIFIER", ""),
                boot_id=item.get("_BOOT_ID", ""),
                cursor=item.get("__CURSOR", ""),
                fields=fields,
                monotonic=monotonic,
            )
            if window is not None and not in_window(entry, window):
                continue
            entries.append(entry)
            if entry.cursor:
                last = entry.cursor
        return entries, lines_seen, bytes_seen, last, bytes_seen > budget

    def journal(self, *, after_cursor: str | None = None, unit: str | None = None,
                user_unit: str | None = None, limit: int | None = None,
                window: ReadWindow = DEFAULT_LOG_WINDOW,
                matches: tuple = ()) -> SourceResult:
        name = "journalctl"
        safe_cursor = after_cursor or ""
        invalid = bool(after_cursor and not valid_cursor(after_cursor))
        requested = max(1, limit if limit is not None else window.limit)
        budget = max(1, window.max_bytes)

        def read(argv_limit: int):
            boot_flag = "--boot=" + window.boot_id if window.boot_id else "-b"
            boot_value = [] if window.boot_id else ["0"]
            argv = [self.journal_bin, boot_flag] + boot_value + [
                "-o", "json", "--no-pager",
                "--output-fields=" + ",".join(JOURNAL_FIELDS)]
            if after_cursor and not invalid:
                argv.append("--after-cursor=" + after_cursor)
            if unit:
                argv.append("-u" + unit)
            if user_unit:
                argv.append("_SYSTEMD_USER_UNIT=" + user_unit)
            for predicate in matches:
                jf = getattr(predicate, "journal_field", "")
                if jf and predicate.match == "exact" and getattr(predicate, "case_sensitive", False):
                    arg = jf + "=" + predicate.value
                    if arg not in argv:
                        argv.append(arg)
            # Without --reverse, -n keeps the last rows and then filters them:
            # a record outside the range could drop rows inside it and leave a
            # gap under the newest ones. Newest first matches the page order.
            argv += ["--reverse", "-n", str(argv_limit)]
            try:
                code, out, err = self._run(argv)
            except (OSError, subprocess.SubprocessError) as exc:
                return None, [], 0, "", 0, str(exc)
            entries, lines_seen, bytes_seen, last, over_budget = (
                self._journal_entries(out, budget, window))
            return (code, err), entries, lines_seen, last, bytes_seen, over_budget

        call, entries, lines_seen, last, bytes_read, over_budget = read(requested)
        if call is None:
            return SourceResult([], SourceStatus(name, False, "unavailable", last))
        code, err = call
        full = lines_seen >= requested
        widened = False
        ceiling = min(JOURNAL_MAX_LIMIT, max(requested, window.limit) * 2)
        if full and requested < ceiling:
            wider = min(requested * 2, ceiling)
            retry, entries, lines_seen, last, retry_bytes, retry_budget = read(wider)
            if retry is not None:
                widened = True
                code, err = retry
                bytes_read = retry_bytes
                over_budget = retry_budget
                full = lines_seen >= wider
        cursor = "" if invalid else safe_cursor
        # Only a read that reached the end of the journal may move the cursor
        # forward. A read cut at the row limit or the byte budget stops in the
        # middle of newer history; reusing its last row would skip everything
        # between that row and the true end.
        if not full and not over_budget:
            cursor = last or safe_cursor
        self.cursor = cursor
        entries = group_tracebacks(entries)
        status = self._status(name, code, err, len(entries))
        if code == 0 and not lines_seen and not after_cursor:
            status = replace(status, ok=False, mode="unavailable",
                             detail="no journal entries available")
        if invalid:
            status.detail = "invalid cursor ignored; " + status.detail
        if over_budget:
            status.detail = "byte budget reached, cursor held; " + status.detail
        if full:
            status.detail = "read limit reached, cursor held; " + status.detail
        elif widened:
            status.detail = "widened read of %d rows; " % len(entries) + status.detail
        status.sampled = bool(full or over_budget)
        status.bytes_read = bytes_read
        return SourceResult(entries, status)

    def journal_boot(self, boot: str = "0") -> SourceResult:
        """Read one whole boot for device grouping.

        The first read of a boot is a full scan; later reads follow the cursor
        so a poll pays only for new records. A read cut at a cap keeps its
        cursor and is labelled sampled, never presented as complete.
        Results are also persisted per boot_id on disk (D1 biggest win).
        """
        name = "journalctl boot"
        target = boot or "0"
        previous = self._boot if self._boot.get("boot") == target else {}
        after = str(previous.get("cursor", ""))
        if after and not valid_cursor(after):
            after = ""

        if not previous and getattr(self, "_disk_cache_enabled", True):
            try:
                from . import snapshot_cache as _sc
                cached = _sc.load_journal_boot(target)
                if cached is not None:
                    disk_entries_raw = cached.get("entries", [])
                    try:
                        from .model import LogEntry as _LE
                        entries_list = []
                        for item in disk_entries_raw:
                            if isinstance(item, dict):
                                entries_list.append(_LE(
                                    t=float(item.get("t", 0.0)),
                                    unit=str(item.get("unit", "")),
                                    priority=int(item.get("priority", 6)),
                                    message=str(item.get("message", "")),
                                    identifier=str(item.get("identifier", "")),
                                    boot_id=str(item.get("boot_id", "")),
                                    cursor=str(item.get("cursor", "")),
                                    user_unit=str(item.get("user_unit", "")),
                                    fields=dict(item.get("fields", {})),
                                    monotonic=float(item.get("monotonic", 0.0)),
                                ))
                            else:
                                entries_list.append(item)
                        if entries_list:
                            previous = {"boot": cached.get("boot", target), "entries": entries_list, "cursor": cached.get("cursor", "")}
                            after = str(previous.get("cursor", ""))
                    except Exception:
                        pass
            except Exception:
                pass

        argv = [self.journal_bin, "--boot=" + target, "-o", "json", "--no-pager",
                "--output-fields=" + ",".join(JOURNAL_FIELDS)]
        if after:
            argv.append("--after-cursor=" + after)
        argv += ["--reverse", "-n", str(BOOT_SCAN_LIMIT)]
        try:
            code, out, err = self._run(argv)
        except (OSError, subprocess.SubprocessError) as exc:
            if previous.get("entries"):
                return SourceResult(list(previous.get("entries", ())),
                                    SourceStatus(name, True, "live",
                                                 "cached %d records; %s" % (len(previous.get("entries", ())), exc),
                                                 len(previous.get("entries", ())), noun="records", cached=True))
            return SourceResult(list(previous.get("entries", ())),
                                SourceStatus(name, False, "unavailable", str(exc)))
        entries, lines_seen, bytes_read, last, over_budget = self._journal_entries(
            out, BOOT_SCAN_MAX_BYTES, None)
        full = lines_seen >= BOOT_SCAN_LIMIT
        merged = merge_logs(previous.get("entries", ()), group_tracebacks(entries),
                            max_entries=BOOT_SCAN_LIMIT)
        cursor = str(previous.get("cursor", ""))
        if not full and not over_budget:
            cursor = last or cursor
        self._boot = {"boot": target, "entries": merged, "cursor": cursor}
        try:
            if not getattr(self, "_disk_cache_enabled", True):
                raise RuntimeError("disk cache disabled")
            from . import snapshot_cache as _sc
            serializable_entries = []
            for e in merged:
                try:
                    serializable_entries.append({
                        "t": e.t,
                        "unit": e.unit,
                        "priority": e.priority,
                        "message": e.message[:2000],
                        "identifier": e.identifier,
                        "boot_id": e.boot_id,
                        "cursor": e.cursor,
                        "user_unit": e.user_unit,
                        "fields": e.fields,
                        "monotonic": e.monotonic,
                    })
                except Exception:
                    continue
            _sc.save_journal_boot(target, {"boot": target, "entries": serializable_entries, "cursor": cursor})
            _sc.gc_journal_boot_cache()
        except Exception:
            pass
        status = self._status(name, code, err, len(merged))
        if code == 0 and not lines_seen and not merged:
            if previous.get("entries"):
                status = SourceStatus(name, True, "live", "no new records for this boot; cached %d" % len(merged), len(merged), noun="records", cached=True)
            else:
                status = replace(status, ok=False, mode="unavailable",
                                 detail="no records for this boot")
        if over_budget:
            status.detail = "byte budget reached, cursor held; " + status.detail
        if full:
            status.detail = "read limit reached, cursor held; " + status.detail
        status.sampled = bool(full or over_budget)
        status.bytes_read = bytes_read
        return SourceResult(list(merged), status)


    def _systemctl_kind(self, kind: str, *, user: bool) -> SourceResult:
        """One systemctl listing; enablement is the caller's slow provider."""
        suffix = " --user" if user else ""
        name = "systemctl" + suffix
        args = (["list-units", "--all", "--no-pager", "--plain", "--output=json"]
                if kind == "units" else
                ["list-unit-files", "--all", "--no-pager", "--plain", "--output=json"])
        argv = [self.systemctl_bin] + args + (["--user"] if user else [])
        try:
            code, out, err = self._run(argv)
        except (OSError, subprocess.SubprocessError) as exc:
            return SourceResult([], SourceStatus(name + " " + kind, False,
                                                 "unavailable", str(exc)))
        try:
            rows = json.loads(out)
        except (ValueError, TypeError):
            rows = []
        return SourceResult(rows, self._status(name + " " + kind, code, err, len(rows)))

    def systemctl(self, *, user: bool = False, force: bool = False) -> SourceResult:
        """Live state plus enablement, returned as {name: {...}}.

        Only the live list-units command runs on a normal poll. Enablement
        comes from list-unit-files, which is cached; systemctl has no single
        command that supplies both, so the read is split by cadence rather than
        pretending the syntax can merge them.
        """
        result: dict[str, dict[str, Any]] = {}
        last_status: SourceStatus | None = None
        enablement_at = 0.0
        for kind in ("units", "files"):
            if kind == "files":
                key = "systemctl-files-user" if user else "systemctl-files"
                rows_result = self._slow(key, lambda: self._systemctl_kind(kind, user=user),
                                         force=force)
                if rows_result.status.cached:
                    enablement_at = rows_result.status.sampled_at
            else:
                rows_result = self._systemctl_kind(kind, user=user)
            status = rows_result.status
            if last_status is None or not status.ok:
                last_status = status
            for row in rows_result.value:
                key_row = row.get("unit") or row.get("unit_file")
                if not key_row:
                    continue
                item = result.setdefault(key_row, {})
                if kind == "units":
                    item.update(active=row.get("active", ""), sub=row.get("sub", ""),
                                load=row.get("load", ""),
                                description=row.get("description", ""))
                else:
                    item.update(enabled=row.get("state", ""))
        if last_status is None:
            last_status = SourceStatus("systemctl" + (" --user" if user else ""),
                                       False, "unavailable", "no commands run")
        if enablement_at and last_status is not None:
            last_status = replace(last_status, cached=True, sampled_at=enablement_at,
                                  detail=last_status.detail + "; enablement cached")
        return SourceResult(result, last_status)

    def cgroup_resources(self) -> SourceResult:
        """Read unified-cgroup counters under the configured root."""
        name = "cgroupfs"
        root = self.cgroup_root
        if not root.is_dir():
            return SourceResult([], SourceStatus(name, False, "unavailable",
                                                 "%s is not a directory" % root))
        rows: list[Resource] = []
        try:
            paths = sorted(p for p in root.rglob("*") if p.is_dir())
        except OSError as exc:
            return SourceResult([], SourceStatus(name, False, "unavailable", str(exc)))
        for path in paths:
            if not (path / "cpu.stat").is_file() and not (path / "memory.current").is_file():
                continue
            try:
                rel = path.relative_to(root)
                unit = decode_unit(rel.name)
                slice_name = rel.parts[0] if len(rel.parts) > 1 else ""
                cpu = self._read_keys(path / "cpu.stat")
                memory_current = self._read_int(path / "memory.current")
                memory_peak = self._read_int(path / "memory.peak")
                io_read_bytes = 0
                io_read_ops = 0
                io = self._read_text(path / "io.stat")
                for line in io.splitlines():
                    for token in line.split()[1:]:
                        key, _, value = token.partition("=")
                        try:
                            number = int(value)
                        except ValueError:
                            continue
                        if key == "rbytes":
                            io_read_bytes += number
                        elif key == "rios":
                            io_read_ops += number
                procs = self._read_text(path / "cgroup.procs").split()
                rows.append(Resource(
                    unit=unit, slice=slice_name,
                    cpu_total_ns=cpu.get("usage_usec", 0) * 1000,
                    cpu_user_ns=cpu.get("user_usec", 0) * 1000,
                    cpu_system_ns=cpu.get("system_usec", 0) * 1000,
                    memory_current=memory_current, memory_peak=memory_peak,
                    io_read_bytes=io_read_bytes, io_read_ops=io_read_ops,
                    tasks=len(procs),
                ))
            except OSError:
                # Scopes can disappear mid-read; skip them rather than fail all.
                continue
        status = SourceStatus(name, bool(rows), "live" if rows else "unavailable",
                              "%d cgroup objects" % len(rows), len(rows))
        return SourceResult(rows, status)

    def boot_timestamps(self, *, boot_id: str = "", force: bool = False) -> SourceResult:

        def fetch() -> SourceResult:
            name_inner = "boot timestamps"
            props = (
                "FirmwareTimestampMonotonic",
                "LoaderTimestampMonotonic",
                "InitRDTimestampMonotonic",
                "UserspaceTimestampMonotonic",
                "FinishTimestampMonotonic",
            )
            argv = [self.systemctl_bin, "show"] + [f"--property={p}" for p in props]
            try:
                code, out, err = self._run(argv)
            except Exception as exc:
                return SourceResult({}, SourceStatus(name_inner, False, "unavailable", str(exc)))
            values: dict[str, int] = {}
            for line in (out or "").splitlines():
                if "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip()
                try:
                    values[key] = int(val)
                except Exception:
                    continue
            values["_boot_id"] = boot_id
            ok = code == 0 and bool(values)
            detail = err.strip() if err and err.strip() else (
                ("%d timestamp%s" % (len([k for k in values if not k.startswith("_")]), "" if len([k for k in values if not k.startswith("_")]) == 1 else "s")) if values else "no timestamps")
            status = SourceStatus(name_inner, ok, "live" if ok else "unavailable",
                                  detail, len([k for k in values if not k.startswith("_")]), noun="timestamps")
            return SourceResult(values, status)
        cache_key = "boot-timestamps:%s" % (boot_id or "")
        return self._slow(cache_key, fetch, force=force)

    def systemd_analyze(self, *, boot_id: str = "", force: bool = False) -> SourceResult:
        def fetch() -> SourceResult:
            import re
            import shutil
            name = "systemd boot analysis"
            analyze_bin = None
            for cand in ("systemd-analyze", "/usr/bin/systemd-analyze", "/bin/systemd-analyze"):
                if "/" in cand:
                    import os as _os
                    if _os.path.isfile(cand) and _os.access(cand, _os.X_OK):
                        analyze_bin = cand
                        break
                else:
                    found = shutil.which(cand)
                    if found:
                        analyze_bin = found
                        break
            if not analyze_bin:
                return SourceResult({}, SourceStatus(name, False, "unavailable", "systemd-analyze not found"))

            def parse_blame(text: str):
                rows = []
                dur_pat = re.compile(r"([\d.]+)(ms|min|s|h)?")
                for raw_line in (text or "").splitlines()[:80]:
                    line = raw_line.strip()
                    if not line:
                        continue
                    parts = line.split()
                    if not parts:
                        continue
                    unit = parts[-1]
                    dur_tokens = parts[:-1]
                    if not dur_tokens or unit in ("-", ""):
                        continue
                    total = 0.0
                    found = False
                    for token in dur_tokens:
                        for amount, suf in dur_pat.findall(token):
                            try:
                                val = float(amount)
                            except ValueError:
                                continue
                            suf = suf or "s"
                            if suf == "ms":
                                val /= 1000.0
                            elif suf == "min":
                                val *= 60.0
                            elif suf == "h":
                                val *= 3600.0
                            total += val
                            found = True
                    if not found:
                        continue
                    rows.append((unit, total))
                return rows

            def parse_chain(text: str):
                out = []
                for raw_line in (text or "").splitlines():
                    if not raw_line.strip() or raw_line.strip().startswith("The time"):
                        continue
                    stripped = raw_line.lstrip(" \u2502\u2514\u2500\u251c")
                    if not stripped.strip():
                        continue
                    indent = len(raw_line) - len(raw_line.lstrip(" \u2502\u2514\u2500\u251c"))
                    depth = indent // 2
                    m_chain = re.search(r"(.+?)\s+@([\d.]+)(m?s)?\s*(?:\+([\d.]+)(m?s|ms)?)?", stripped)
                    if m_chain:
                        unit = m_chain.group(1).strip()
                        at_raw = float(m_chain.group(2))
                        at_u = m_chain.group(3) or "s"
                        at = at_raw / 1000.0 if at_u == "ms" else at_raw
                        plus_raw = m_chain.group(4)
                        plus_u = m_chain.group(5)
                        plus = None
                        if plus_raw is not None:
                            pr = float(plus_raw)
                            pu = plus_u or "s"
                            plus = pr / 1000.0 if pu in ("ms",) else pr
                        out.append({"unit": unit, "at": at, "plus": plus, "depth": depth})
                    else:
                        nm = stripped.strip()
                        if nm:
                            out.append({"unit": nm, "at": None, "plus": None, "depth": depth})
                return out

            combined_out = ""
            try:
                code_all, out_all, _err_all = self._run([
                    "sh", "-c",
                    "'%s' blame --no-pager; echo '---JUNO_SPLIT---'; '%s' critical-chain --no-pager graphical.target; echo '---JUNO_SPLIT_USER---'; '%s' --user blame --no-pager; echo '---JUNO_SPLIT_USER_CHAIN---'; '%s' --user critical-chain --no-pager default.target 2>/dev/null || '%s' --user critical-chain --no-pager" % (analyze_bin, analyze_bin, analyze_bin, analyze_bin, analyze_bin)
                ])
                if code_all == 0 and out_all:
                    combined_out = out_all
            except Exception:
                combined_out = ""
            if not combined_out:
                try:
                    c1, o1, _ = self._run([analyze_bin, "blame", "--no-pager"])
                    c2, o2, _ = self._run([analyze_bin, "critical-chain", "--no-pager", "graphical.target"])
                    c3, o3, _ = self._run([analyze_bin, "--user", "blame", "--no-pager"])
                    c4, o4, _ = self._run([analyze_bin, "--user", "critical-chain", "--no-pager", "default.target"])
                    if c4 != 0:
                        c4b, o4b, _ = self._run([analyze_bin, "--user", "critical-chain", "--no-pager"])
                        if c4b == 0:
                            o4 = o4b
                    combined_out = (o1 or "") + "\n---JUNO_SPLIT---\n" + (o2 or "") + "\n---JUNO_SPLIT_USER---\n" + (o3 or "") + "\n---JUNO_SPLIT_USER_CHAIN---\n" + (o4 or "")
                except Exception:
                    combined_out = ""
            if "---JUNO_SPLIT_USER_CHAIN---" in combined_out:
                head, user_chain_text = combined_out.split("---JUNO_SPLIT_USER_CHAIN---", 1)
            else:
                head, user_chain_text = combined_out, ""
            if "---JUNO_SPLIT_USER---" in head:
                sys_part, user_blame_text = head.split("---JUNO_SPLIT_USER---", 1)
            else:
                sys_part, user_blame_text = head, ""
            if "---JUNO_SPLIT---" in sys_part:
                blame_text, chain_text = sys_part.split("---JUNO_SPLIT---", 1)
            else:
                blame_text, chain_text = sys_part, ""
            blame = parse_blame(blame_text)
            chain = parse_chain(chain_text)
            user_blame = parse_blame(user_blame_text)
            user_chain = parse_chain(user_chain_text)
            value = {"blame": blame, "chain": chain, "user_blame": user_blame, "user_chain": user_chain, "boot_id": boot_id}
            ok = bool(blame or chain or user_blame or user_chain)
            detail = "%d blame, %d chain, %d user blame, %d user chain" % (len(blame), len(chain), len(user_blame), len(user_chain)) if ok else "no analyze data"
            status = SourceStatus(name, ok, "live" if ok else "unavailable", detail, len(blame) + len(chain) + len(user_blame) + len(user_chain), noun="entries")
            return SourceResult(value, status)

        cache_key = "systemd-analyze:%s" % (boot_id or "")
        return self._slow(cache_key, fetch, force=force)

    def systemd_security(self, *, boot_id: str = "", force: bool = False) -> SourceResult:
        def fetch() -> SourceResult:
            import re
            import shutil
            name_sec = "systemd security"
            analyze_bin = None
            for cand in ("systemd-analyze", "/usr/bin/systemd-analyze", "/bin/systemd-analyze"):
                if "/" in cand:
                    import os as _os
                    if _os.path.isfile(cand) and _os.access(cand, _os.X_OK):
                        analyze_bin = cand
                        break
                else:
                    found = shutil.which(cand)
                    if found:
                        analyze_bin = found
                        break
            if not analyze_bin:
                return SourceResult({}, SourceStatus(name_sec, False, "unavailable", "systemd-analyze not found"))
            try:
                code, out, err = self._run([analyze_bin, "security", "--no-pager"])
            except Exception as exc:
                return SourceResult({}, SourceStatus(name_sec, False, "unavailable", str(exc)))
            entries: dict[str, dict[str, object]] = {}
            for line in (out or "").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("UNIT") or stripped.startswith("->"):
                    continue
                m = re.match(r"^(\S+)\s+([\d.]+)\s*(\S+)?", stripped)
                if not m:
                    continue
                unit = m.group(1).strip()
                if not unit or unit.endswith(".") or unit.startswith("->"):
                    continue
                try:
                    score = float(m.group(2))
                except ValueError:
                    continue
                label = (m.group(3) or "").strip().upper()
                if label and label not in ("SAFE", "OK", "MEDIUM", "EXPOSED", "UNSAFE"):
                    inner = re.search(r"(SAFE|OK|MEDIUM|EXPOSED|UNSAFE)", label)
                    label = inner.group(1) if inner else ""
                entries[unit] = {"score": score, "label": label}
            ok = code == 0 and bool(entries)
            detail = "%d security scores" % len(entries) if ok else (err.strip() if err.strip() else "no security data")
            status = SourceStatus(name_sec, ok, "live" if ok else "unavailable",
                                  detail, len(entries), noun="entries")
            return SourceResult(entries, status)

        cache_key = "systemd-security:%s" % (boot_id or "")
        return self._slow(cache_key, fetch, force=force)

    def flatpak_apps(self, *, force: bool = False) -> SourceResult:
        name = "flatpak list"

        def fetch() -> SourceResult:
            argv = [self.flatpak_bin, "list", "--app",
                    "--columns=application,name,version,branch,runtime"]
            try:
                code, out, err = self._run(argv)
            except (OSError, subprocess.SubprocessError) as exc:
                return SourceResult([], SourceStatus(name, False, "unavailable", str(exc)))
            apps = []
            for line in (out or "").splitlines():
                parts = line.split("\t")
                if not parts or not parts[0]:
                    continue
                apps.append({
                    "app_id": parts[0],
                    "name": parts[1] if len(parts) > 1 else parts[0],
                    "version": parts[2] if len(parts) > 2 else "",
                    "branch": parts[3] if len(parts) > 3 else "",
                    "runtime": parts[4] if len(parts) > 4 else "",
                })
            return SourceResult(apps, self._status(name, code, err, len(apps), noun="apps"))

        return self._slow("flatpak-apps", fetch, force=force)

    def _desktop_scope_names(self) -> list[str]:
        """Decoded cgroup leaf names that can host a matched desktop app."""
        root = self.cgroup_root
        if not root.is_dir():
            return []
        names: set[str] = set()
        try:
            for path in root.rglob("*"):
                if path.is_dir() and path.name.endswith((".scope", ".service")):
                    names.add(decode_unit(path.name))
        except OSError:
            return []
        return sorted(names)

    def _proc_cmdlines(self) -> dict[int, str]:
        """Executable basename of each readable process, keyed by pid."""
        result: dict[int, str] = {}
        try:
            pids = sorted(p for p in self.proc_root.iterdir() if p.name.isdigit())
        except OSError:
            return result
        for directory in pids:
            try:
                raw = (directory / "cmdline").read_bytes()
            except OSError:
                continue
            parts = [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]
            if parts:
                result[int(directory.name)] = os.path.basename(parts[0]).lower()
        return result

    @staticmethod
    def _proc_cgroup_leaf(proc_root: Path, pid: int) -> str:
        """The cgroup unit that owns one pid, for attaching its footprint."""
        try:
            text = (proc_root / str(pid) / "cgroup").read_text(errors="replace")
        except OSError:
            return ""
        for line in text.splitlines():
            parts = line.split(":", 2)
            if len(parts) == 3 and parts[2].strip():
                leaf = parts[2].strip().rstrip("/").rsplit("/", 1)[-1]
                return decode_unit(leaf)
        return ""

    def _desktop_match(self, entry: dict[str, str], scopes: Sequence[str],
                       cmdlines: dict[int, str]) -> tuple[str, str]:
        """Best-effort link of one desktop entry to a scope or a process.

        Exactly one candidate is a match; several are ambiguous and left
        unlinked so no footprint is invented. The method is recorded either way.
        A scope that contains the target is a match (e.g. gnome-opencode-rune
        contains opencode-rune), and multiple PIDs with the same basename count
        as one instance rather than ambiguous.
        """
        target = match_name(entry["exec_name"])
        if not target:
            return "", ""
        matched_scopes: list[str] = []
        for name in scopes:
            m = match_name(name)
            if not m:
                continue
            if m == target or target in m or m in target or m.endswith("-" + target):
                matched_scopes.append(name)
        if len(matched_scopes) == 1:
            return "scope", matched_scopes[0]
        if len(matched_scopes) > 1:
            dedup = list(dict.fromkeys(matched_scopes))
            if len(dedup) == 1:
                return "scope", dedup[0]
            return "ambiguous", ""
        matching: list[tuple[int, str]] = [
            (pid, argv)
            for pid, argv in cmdlines.items()
            if match_name(argv) == target
        ]
        if not matching:
            return "", ""
        unique_basenames = list(dict.fromkeys(match_name(argv) for _, argv in matching))
        if len(unique_basenames) > 1:
            return "ambiguous", ""
        return "cmdline", self._proc_cgroup_leaf(self.proc_root, matching[0][0])

    def desktop_apps(self, *, force: bool = False) -> SourceResult:
        """Installed desktop entries with a clearly labelled best-effort match.

        Unmatched and ambiguous entries stay in the result with no footprint.
        Flatpak apps keep their own scope mapping and are never overwritten
        here; the collector skips an id it already has from `flatpak list`.
        """
        name = "desktop files"

        def fetch() -> SourceResult:
            entries: list[dict[str, str]] = []
            roots_read = 0
            unreadable = 0
            sampled = False
            for root in self.desktop_roots:
                folder = Path(root).expanduser()
                try:
                    paths = sorted(folder.glob("*.desktop"))
                except OSError:
                    unreadable += 1
                    continue
                if not folder.is_dir():
                    unreadable += 1
                    continue
                roots_read += 1
                for path in paths:
                    if len(entries) >= DESKTOP_FILE_LIMIT:
                        sampled = True
                        break
                    parsed = parse_desktop_file(path)
                    if parsed is not None:
                        entries.append(parsed)
            scopes = self._desktop_scope_names()
            cmdlines = self._proc_cmdlines()
            for entry in entries:
                method, scope = self._desktop_match(entry, scopes, cmdlines)
                entry["match_method"] = method
                entry["scope"] = scope
            detail = "%d desktop files" % len(entries)
            if roots_read:
                detail += " from %d root%s" % (roots_read, "" if roots_read == 1 else "s")
            if unreadable:
                detail += "; %d unreadable" % unreadable
            if sampled:
                detail += "; capped at %d" % DESKTOP_FILE_LIMIT
            matched = sum(1 for entry in entries if entry["scope"])
            if matched:
                detail += "; %d matched" % matched
            status = SourceStatus(name, roots_read > 0,
                                  "live" if roots_read > 0 else "unavailable", detail,
                                  len(entries), noun="apps", sampled=sampled)
            return SourceResult(entries, status)

        return self._slow("desktop-apps", fetch, force=force)

    def network(self, *, force: bool = False) -> SourceResult:
        """Live link, DNS, VPN and clock state from bounded host commands."""
        name = "network"

        def fetch() -> SourceResult:
            replies: dict[str, str] = {}
            failures: list[str] = []
            for key, argv in NETWORK_COMMANDS:
                try:
                    code, out, err = self._run(list(argv))
                except (OSError, subprocess.SubprocessError) as exc:
                    failures.append("%s: %s" % (key, exc))
                    continue
                if code != 0:
                    detail = (err or "").strip().splitlines()
                    failures.append("%s: %s" % (key, detail[-1] if detail else "exit %d" % code))
                    continue
                if (out or "").strip():
                    replies[key] = out
            info = parse_network(replies)
            ok = bool(replies)
            detail = ("%d of %d network commands returned data" % (
                len(replies), len(NETWORK_COMMANDS)) if ok else "no network data")
            if failures:
                detail += "; " + failures[0]
            status = SourceStatus(name, ok, "live" if ok else "unavailable", detail,
                                  len(replies), noun="commands")
            return SourceResult(info, status)

        return self._slow(name, fetch, force=force)

    def uptime(self) -> float:
        try:
            return float(self._read_text(self.proc_root / "uptime").split()[0])
        except (OSError, ValueError, IndexError):
            return 0.0

    # -- small file helpers ------------------------------------------------

    @staticmethod
    def _tail_lines(path: Path, max_bytes: int) -> tuple[list[str], int, bool]:
        """Read at most max_bytes from a file's end; flag a cut first line."""
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            data = handle.read()
        raw = data.splitlines()
        partial = size > max_bytes
        if partial and raw and not data.startswith((b"\n", b"\r")):
            raw = raw[1:]
        lines = [line.decode("utf-8", "replace").strip() for line in raw]
        return [line for line in lines if line], len(data), partial

    @staticmethod
    def _read_text(path: Path) -> str:
        try:
            return path.read_text(errors="replace")
        except OSError:
            return ""

    def _read_int(self, path: Path) -> int:
        try:
            return int(self._read_text(path).strip())
        except ValueError:
            return 0

    def _read_keys(self, path: Path) -> dict[str, int]:
        values: dict[str, int] = {}
        for line in self._read_text(path).splitlines():
            parts = line.split()
            if len(parts) >= 2:
                try:
                    values[parts[0]] = int(parts[1])
                except ValueError:
                    pass
        return values
