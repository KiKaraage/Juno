"""Use the optional host helper when present, else the direct local sources."""
from __future__ import annotations

from dataclasses import replace

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from .host_protocol import BUS, OBJECT, decode  # noqa: E402
from .model import Snapshot, SourceStatus  # noqa: E402

TIMEOUT_MS = 30000


def collect_via_helper() -> Snapshot:
    """Collect one bounded host snapshot; failures raise for the caller to handle."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    value = bus.call_sync(
        BUS, OBJECT, BUS, "Collect", None, GLib.VariantType.new("(s)"),
        Gio.DBusCallFlags.NONE, TIMEOUT_MS, None)
    return with_helper_status(decode(value.unpack()[0]), ok=True, detail="")


def with_helper_status(snapshot: Snapshot, *, ok: bool, detail: str) -> Snapshot:
    """Record which data path supplied this snapshot, without mutating it."""
    status = SourceStatus(
        "host helper", ok, "live" if ok else "unavailable",
        detail or ("snapshot via session bus" if ok else "helper unavailable"),
        0)
    return replace(snapshot, sources=list(snapshot.sources) + [status])
