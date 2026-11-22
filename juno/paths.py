"""Locate Juno's data files in both the source tree and the Flatpak."""
from __future__ import annotations

from pathlib import Path

from . import APP_ID

_SOURCE_DATA = Path(__file__).resolve().parent.parent / "data"
_INSTALLED_DATA = Path("/app/share") / APP_ID
_INSTALLED_ICONS = _INSTALLED_DATA.parent / "icons" / "hicolor" / "scalable" / "apps"


def data_path(name: str) -> Path:
    for root in (_SOURCE_DATA, _INSTALLED_DATA):
        path = root / name
        if path.is_file():
            return path
    return _INSTALLED_DATA / name


def icon_path(name: str) -> Path:
    for root in (_SOURCE_DATA, _INSTALLED_ICONS):
        path = root / name
        if path.is_file():
            return path
    return _INSTALLED_ICONS / name
