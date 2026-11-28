"""Persist the last good snapshot so a failed refresh keeps real data visible."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import replace
from pathlib import Path

from gi.repository import GLib  # noqa: E402

from . import APP_ID
from .model import Snapshot, snapshot_from_dict

CACHE_INTERVAL = 60.0
_FILE_NAME = "last-good.json"
_CACHED_DETAIL = "; last good sample"


def cache_path() -> Path:
    return Path(GLib.get_user_cache_dir()) / APP_ID / _FILE_NAME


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
    if usable(result):
        return result
    if last_good is not None:
        return mark_cached(last_good, result=result)
    return result
