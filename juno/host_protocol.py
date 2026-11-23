"""Bounded wire format for the Juno host helper.

The helper runs Juno's own pure collector on the host and sends back one
serialized snapshot. Keeping the format here means both sides use the same
schema and the same size ceiling, and no host paths or commands cross the bus.
"""
from __future__ import annotations

import json

from juno.model import Snapshot, snapshot_from_dict

BUS = "io.github.kikaraage.JunoHost1"
OBJECT = "/io/github/kikaraage/JunoHost1"
APP_ID = "io.github.kikaraage.Juno"
SCHEMA = "juno-snapshot-1"
MAX_BYTES = 16 * 1024 * 1024


def encode(snapshot: Snapshot) -> str:
    """Serialize a snapshot for IPC, refusing a payload beyond the ceiling."""
    data = snapshot.to_dict(redact=False)
    data["schema"] = SCHEMA
    text = json.dumps(data, separators=(",", ":"), allow_nan=False)
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("The host snapshot exceeds its safe size.")
    return text


def decode(text: str) -> Snapshot:
    """Decode a helper snapshot, refusing oversize or unknown payloads."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("The host snapshot exceeds its safe size.")
    data = json.loads(text)
    if data.get("schema") != SCHEMA:
        raise ValueError("Unknown host snapshot schema: %r" % data.get("schema"))
    return snapshot_from_dict(data)
