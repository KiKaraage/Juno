"""Pure functions that turn journal entries into UI views.

These are deliberately separate from the collector: no I/O, no GTK, and cheap
to unit-test.  They run over the merged entry list, so an incremental journal
read only needs the new entries plus a rebuilt view.
"""
from __future__ import annotations

import re
from typing import Iterable

from . import model
from .model import LogEntry, LogPattern, SecurityEvent, TimelineEvent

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
    return text[:180] or "(empty)"


def build_patterns(logs: Iterable[LogEntry]) -> list[LogPattern]:
    groups: dict[tuple[str, str], list[LogEntry]] = {}
    for entry in logs:
        key = (entry.unit or entry.identifier or "system", template_of(entry.message))
        groups.setdefault(key, []).append(entry)
    return sorted(
        (LogPattern(
            template=template, unit=unit, count=len(items),
            errors=sum(1 for e in items if e.error),
            first_seen=min(e.t for e in items), last_seen=max(e.t for e in items),
            sample=max(items, key=lambda e: len(e.message)).message,
        ) for (unit, template), items in groups.items()),
        key=lambda p: (-p.count, p.unit),
    )


def timeline_for_entry(entry: LogEntry) -> list[TimelineEvent]:
    msg = entry.message
    unit = entry.user_unit or entry.unit
    low = msg.lower()
    events: list[TimelineEvent] = []
    if "started " in low or entry.fields.get("JOB_TYPE") == "start":
        events.append(TimelineEvent(entry.t, "unit", "Started", unit, msg[:160]))
    elif "stopped " in low or "consumed" in low:
        events.append(TimelineEvent(entry.t, "unit", "Stopped", unit, msg[:160]))
    elif "failed" in low or (entry.error and unit):
        events.append(TimelineEvent(entry.t, "unit", "Failed", unit, msg[:160]))
    if "session" in low and ("opened" in low or "new session" in low):
        events.append(TimelineEvent(entry.t, "session", "Session opened", "", msg[:160]))
    if "wifi" in low or "wlan" in low or "associate" in low:
        events.append(TimelineEvent(entry.t, "wifi", "Network change", "", msg[:160]))
    if "dns" in low and ("fallback" in low or "server" in low):
        events.append(TimelineEvent(entry.t, "dns", "DNS change", "", msg[:160]))
    if "clock" in low and ("synchron" in low or "ntp" in low):
        events.append(TimelineEvent(entry.t, "ntp", "Clock sync", "", msg[:160]))
    if "out of memory" in low or "oom" in low or "killed process" in low:
        events.append(TimelineEvent(entry.t, "oom", "Out of memory", unit, msg[:160]))
    if "avc" in low and "denied" in low:
        events.append(TimelineEvent(entry.t, "avc", "AVC denial", unit, msg[:160]))
    return events


def build_timeline(logs: Iterable[LogEntry]) -> list[TimelineEvent]:
    events: list[TimelineEvent] = []
    for entry in logs:
        events.extend(timeline_for_entry(entry))
    return sorted(events, key=lambda e: -e.t)[:120]


def extract_after(message: str, keys: tuple[str, ...]) -> str:
    for key in keys:
        index = message.find(key)
        if index >= 0:
            tail = message[index + len(key):].lstrip(" := ")
            return tail.split(",")[0].split()[0][:80] if tail else ""
    return ""


def build_connectivity(logs: Iterable[LogEntry]) -> model.Connectivity:
    conn = model.Connectivity()
    for entry in logs:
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
        if conn.ssid or conn.dns or conn.tailscale or conn.ntp:
            conn.available = True
    return conn


def build_security(logs: Iterable[LogEntry]) -> list[SecurityEvent]:
    events: list[SecurityEvent] = []
    for entry in logs:
        low = entry.message.lower()
        if "avc" in low and "denied" in low:
            events.append(SecurityEvent(entry.t, "avc", "AVC denial", entry.message[:180],
                                        entry.fields.get("SELINUX_CONTEXT", "")))
        elif "failed password" in low or "authentication failure" in low:
            events.append(SecurityEvent(entry.t, "auth", "Failed authentication",
                                        entry.message[:180]))
        elif "sudo:" in low or "pkexec" in low:
            events.append(SecurityEvent(entry.t, "privilege", "Privilege use",
                                        entry.message[:180]))
        elif "firewall" in low or "nftables" in low:
            events.append(SecurityEvent(entry.t, "firewall", "Firewall", entry.message[:180]))
    return sorted(events, key=lambda e: -e.t)[:80]
