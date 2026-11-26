"""Build identity shown in Juno's About dialog."""
from __future__ import annotations

from datetime import datetime, timezone
from importlib import import_module
from types import ModuleType

from . import __version__

UNKNOWN = "unknown"


def _stamp() -> ModuleType | None:
    try:
        return import_module("juno._build_info")
    except ImportError:
        return None


def build_commit() -> str:
    stamp = _stamp()
    value = getattr(stamp, "BUILD_COMMIT", UNKNOWN) if stamp is not None else UNKNOWN
    return value or UNKNOWN


def build_timestamp() -> str:
    stamp = _stamp()
    value = getattr(stamp, "BUILD_TIMESTAMP", UNKNOWN) if stamp is not None else UNKNOWN
    return value or UNKNOWN


def display_version() -> str:
    return f"{__version__} ({build_commit()})"


def local_build_date() -> str:
    raw = build_timestamp()
    try:
        utc = datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return raw
    local = utc.replace(tzinfo=timezone.utc).astimezone()
    label = local.strftime("%d %b %Y, %H:%M")
    zone = local.tzname()
    return f"{label} {zone}" if zone else label
