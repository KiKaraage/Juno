"""Persist the last good snapshot so a failed refresh keeps real data visible.

Also provides a per-boot journal disk cache (D1 from task plan): the biggest wall-time win
for hardware grouping. journal_boot previously scanned only in memory; now each boot_id is persisted
to cache_dir/journal-boot-<safe-boot-id>.json so startup can load instantly.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from gi.repository import GLib  # noqa: E402

from . import APP_ID
from .model import Snapshot, snapshot_from_dict

CACHE_INTERVAL = 60.0
_FILE_NAME = "last-good.json"
_CACHED_DETAIL = "; last good sample"
_JOURNAL_BOOT_PREFIX = "journal-boot-"
_JOURNAL_BOOT_TTL = 7 * 24 * 3600.0


def cache_path() -> Path:
    return Path(GLib.get_user_cache_dir()) / APP_ID / _FILE_NAME


def journal_boot_cache_path(boot_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", boot_id or "0")[:64]
    if len(boot_id or "") > 64 or safe == "0":
        digest = hashlib.sha1((boot_id or "0").encode()).hexdigest()[:12]
        safe = (safe + "-" + digest)[:64]
    return Path(GLib.get_user_cache_dir()) / APP_ID / (_JOURNAL_BOOT_PREFIX + safe + ".json")


def journal_boot_cache_dir() -> Path:
    return Path(GLib.get_user_cache_dir()) / APP_ID


def usable(snapshot: Snapshot | None) -> bool:
    return (snapshot is not None and snapshot.source_ok and
            snapshot.mode not in ("demo", "cached", "unavailable"))


def load(path: Path | None = None) -> Snapshot | None:
    target = path or cache_path()
    try:
        snapshot = snapshot_from_dict(json.loads(target.read_text()))
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return snapshot if usable(snapshot) else None


def save(snapshot: Snapshot, path: Path | None = None) -> bool:
    if not usable(snapshot):
        return False
    target = path or cache_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=target.parent, prefix=".last-good-", suffix=".json")
        try:
            with os.fdopen(descriptor, "w") as stream:
                json.dump(snapshot.to_dict(redact=False), stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    except (OSError, TypeError, ValueError):
        return False
    return True


def mark_cached(snapshot: Snapshot, *, result: Snapshot | None = None) -> Snapshot:
    names = {status.name for status in snapshot.sources}
    sources = [replace(status, cached=True, detail=status.detail + _CACHED_DETAIL)
               for status in snapshot.sources]
    if result is not None:
        sources += [status for status in result.sources if status.name not in names]
    return replace(snapshot, mode="cached", sources=sources)


def _health_empty(snapshot: Snapshot) -> bool:
    h = snapshot.health
    return not (h.units_total or h.system_state)


def _connectivity_empty(snapshot: Snapshot) -> bool:
    c = snapshot.connectivity
    n = snapshot.network
    has_conn = bool(c.ssid or c.dns or c.tailscale or c.ntp or c.ethernet or c.dns_fallback or c.derp)
    has_net = bool(n.ssid or n.ethernet or n.dns or n.tailscale or n.ntp or n.derp or n.access_point)
    return not (has_conn or has_net)


def _boots_empty(snapshot: Snapshot) -> bool:
    if not snapshot.boots:
        return True
    return not any(
        b.kernel_start or b.graphical or b.boot_phases or b.blame or b.critical_chain
        for b in snapshot.boots
    )


def _hardware_empty(snapshot: Snapshot) -> bool:
    return not snapshot.hardware


def _hardware_scope_empty(snapshot: Snapshot) -> bool:
    scope = snapshot.hardware_scope
    return scope.records == 0 and not scope.detail


def _merge_apps(fresh: list, prior: list):
    by_id: dict[str, object] = {}
    for app in prior:
        by_id[app.app_id] = app
    for app in fresh:
        prev = by_id.get(app.app_id)
        if prev is None:
            by_id[app.app_id] = app
            continue
        try:
            from dataclasses import replace as _replace
            merged = app
            for name in ("wall_seconds", "cpu_peak_ns", "memory_peak", "cpu_ns",
                         "memory_current", "io_read_bytes", "tasks", "errors"):
                fv = getattr(app, name, 0)
                pv = getattr(prev, name, 0)
                if isinstance(fv, (int, float)) and isinstance(pv, (int, float)):
                    if fv < pv and (name in ("wall_seconds", "cpu_peak_ns", "memory_peak") or not fv):
                        merged = _replace(merged, **{name: pv})
            if not getattr(merged, "name", "") and getattr(prev, "name", ""):
                merged = _replace(merged, name=prev.name)
            if not getattr(merged, "scope", "") and getattr(prev, "scope", ""):
                merged = _replace(merged, scope=prev.scope)
            by_id[app.app_id] = merged
        except Exception:
            by_id[app.app_id] = app
    return sorted(by_id.values(), key=lambda a: (not getattr(a, "running", False), -getattr(a, "memory_peak", 0)))


def _merge_hardware(fresh: list, prior: list):
    by_dev: dict[str, object] = {}
    for g in fresh:
        by_dev[g.device] = g
    for g in prior:
        if g.device not in by_dev:
            by_dev[g.device] = g
    return sorted(by_dev.values(), key=lambda g: -getattr(g, "last", 0))


def resolve(result: Snapshot, last_good: Snapshot | None) -> Snapshot:
    if result.mode == "unavailable":
        if last_good is not None:
            return mark_cached(last_good, result=result)
        return result
    if last_good is None:
        return result
    if not usable(result):
        return mark_cached(last_good, result=result)
    boot_unchanged = bool(
        (not result.boot_id or not last_good.boot_id or result.boot_id == last_good.boot_id)
    )
    merged = result
    if not result.identity.hostname and last_good.identity.hostname:
        merged = replace(merged, identity=last_good.identity)
    if _health_empty(result) and not _health_empty(last_good):
        merged = replace(merged, health=last_good.health)
    if not result.resources and last_good.resources:
        merged = replace(merged, resources=last_good.resources)
    if not result.units and last_good.units:
        merged = replace(merged, units=last_good.units)
    if _boots_empty(result) and not _boots_empty(last_good):
        merged = replace(merged, boots=last_good.boots)
    if _connectivity_empty(result) and not _connectivity_empty(last_good):
        merged = replace(merged, connectivity=last_good.connectivity,
                         network=last_good.network)
    if boot_unchanged:
        if not result.logs and last_good.logs:
            merged = replace(merged, logs=last_good.logs)
        if not result.patterns and last_good.patterns:
            merged = replace(merged, patterns=last_good.patterns)
        if not result.timeline and last_good.timeline:
            merged = replace(merged, timeline=last_good.timeline)
        if not result.security and last_good.security:
            merged = replace(merged, security=last_good.security)
        if _hardware_empty(result) and not _hardware_empty(last_good):
            merged = replace(
                merged,
                hardware=last_good.hardware,
                hardware_scope=last_good.hardware_scope,
            )
        elif (len(result.hardware) * 2 < len(last_good.hardware)) and not _hardware_empty(last_good):
            merged_hw = _merge_hardware(result.hardware, last_good.hardware)
            scope = result.hardware_scope if not _hardware_scope_empty(result) else last_good.hardware_scope
            merged = replace(merged, hardware=merged_hw, hardware_scope=scope)
        elif _hardware_scope_empty(result) and not _hardware_scope_empty(last_good):
            merged = replace(merged, hardware_scope=last_good.hardware_scope)
        if not result.apps:
            if last_good.apps:
                merged = replace(merged, apps=last_good.apps)
        elif last_good.apps and len(result.apps) < len(last_good.apps):
            merged_apps = _merge_apps(result.apps, last_good.apps)
            if len(merged_apps) > len(result.apps):
                merged = replace(merged, apps=merged_apps)
        if not result.cursor and last_good.cursor:
            merged = replace(merged, cursor=last_good.cursor)
    if merged is not result:
        extra = [s for s in last_good.sources if s.name not in {x.name for x in result.sources}]
        merged = replace(merged, mode="partial",
                         sources=list(result.sources) + extra)
    return merged


def load_journal_boot(boot_id: str, path: Path | None = None) -> dict[str, Any] | None:
    target = path or journal_boot_cache_path(boot_id)
    try:
        st = target.stat()
        if time.time() - st.st_mtime > _JOURNAL_BOOT_TTL:
            return None
        data = json.loads(target.read_text())
        if not isinstance(data, dict):
            return None
        stored = data.get("boot") or ""
        entries = data.get("entries")
        if not isinstance(entries, list):
            return None
        if stored and stored != boot_id and boot_id not in ("", "0"):
            return None
        return data
    except (OSError, ValueError, TypeError):
        return None


def save_journal_boot(boot_id: str, payload: dict[str, Any], path: Path | None = None) -> bool:
    target = path or journal_boot_cache_path(boot_id)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        serializable = {
            "boot": payload.get("boot", boot_id or "0"),
            "cursor": payload.get("cursor", ""),
            "entries": payload.get("entries", []),
            "saved_at": time.time(),
        }
        descriptor, temporary = tempfile.mkstemp(
            dir=target.parent, prefix=".journal-boot-", suffix=".json")
        try:
            with os.fdopen(descriptor, "w") as stream:
                json.dump(serializable, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    except (OSError, TypeError, ValueError):
        return False
    return True


def gc_journal_boot_cache(max_files: int = 16) -> int:
    try:
        base = journal_boot_cache_dir()
        if not base.is_dir():
            return 0
        files = sorted(
            [p for p in base.glob(_JOURNAL_BOOT_PREFIX + "*.json")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        removed = 0
        now = time.time()
        for p in files:
            try:
                if now - p.stat().st_mtime > _JOURNAL_BOOT_TTL:
                    p.unlink()
                    removed += 1
            except OSError:
                continue
        remaining = [p for p in base.glob(_JOURNAL_BOOT_PREFIX + "*.json") if p.exists()]
        remaining_sorted = sorted(remaining, key=lambda p: p.stat().st_mtime, reverse=True)
        for p in remaining_sorted[max_files:]:
            try:
                p.unlink()
                removed += 1
            except OSError:
                continue
        return removed
    except OSError:
        return 0
