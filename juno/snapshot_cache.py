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


def resolve(result: Snapshot, last_good: Snapshot | None) -> Snapshot:
    if result.mode == "unavailable":
        if last_good is not None:
            return mark_cached(last_good, result=result)
        return result
    if last_good is None:
        return result
    if not usable(result):
        return mark_cached(last_good, result=result)
    merged = result
    if not result.identity.hostname and last_good.identity.hostname:
        merged = replace(merged, identity=last_good.identity)
    if not result.resources and last_good.resources:
        merged = replace(merged, resources=last_good.resources)
    if not result.units and last_good.units:
        merged = replace(merged, units=last_good.units)
    if not result.boots and last_good.boots:
        merged = replace(merged, boots=last_good.boots)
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
