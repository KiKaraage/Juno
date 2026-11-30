"""App icon resolution with theme lookup and caching.

Outside the sandbox Gtk.IconTheme sees /usr/share/icons and
/var/lib/flatpak/exports/share/icons automatically. Inside the Flatpak
only the exported flatpak icons are visible; reading host icon themes
requires the host helper (talk-name) or filesystem access.

This module handles:
- themed names (Icon=org.gnome.Calculator, Icon=kitty)
- absolute paths (Icon=/home/.../icon.png)
- fallback to app_id then a generic symbol
- in-memory cache of existence checks
"""
from __future__ import annotations

import os
from pathlib import Path

_ICON_EXISTS: dict[str, bool] = {}
_PIXBUF_CACHE: dict[str, str] = {}


def _icon_theme():
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gdk, Gtk
        display = Gdk.Display.get_default()
        if display is None:
            return None
        return Gtk.IconTheme.get_for_display(display)
    except Exception:
        return None


def _extra_icon_roots() -> list[str]:
    candidates = [
        "/usr/share/icons",
        "/usr/share/pixmaps",
        os.path.expanduser("~/.local/share/icons"),
        "/var/lib/flatpak/exports/share/icons",
        os.path.expanduser("~/.local/share/flatpak/exports/share/icons"),
        "/run/host/usr/share/icons",
        "/run/host/usr/share/pixmaps",
    ]
    existing: list[str] = []
    for path in candidates:
        if Path(path).is_dir() and path not in existing:
            existing.append(path)
    return existing


def _ensure_search_paths(theme) -> None:
    if theme is None:
        return
    try:
        current = set(theme.get_search_path())
        extras = [p for p in _extra_icon_roots() if p not in current]
        if extras:
            theme.set_search_path(list(current) + extras)
    except Exception:
        pass


def icon_exists(name: str) -> bool:
    if not name:
        return False
    if name.startswith("/"):
        return Path(name).is_file()
    if name in _ICON_EXISTS:
        return _ICON_EXISTS[name]
    theme = _icon_theme()
    exists = False
    if theme is not None:
        try:
            _ensure_search_paths(theme)
            exists = theme.has_icon(name)
        except Exception:
            exists = False
    _ICON_EXISTS[name] = exists
    return exists


def resolve_icon_names(app_icon: str, app_id: str) -> list[str]:
    """Ordered candidates for Gtk.Image."""
    candidates: list[str] = []
    for value in (app_icon or "", app_id or ""):
        if not value:
            continue
        if value not in candidates:
            candidates.append(value)
        base = value.removesuffix(".desktop")
        if base != value and base not in candidates:
            candidates.append(base)
    for fallback in ("application-x-executable", "grid-2x2"):
        if fallback not in candidates:
            candidates.append(fallback)
    return candidates


FLATPAK_ICON_SEARCH = [
    "/var/lib/flatpak/exports/share/icons",
    "/usr/share/icons",
    "/app/share/icons",
]

for _user in (os.path.expanduser("~/.local/share/flatpak/exports/share/icons"),
              os.path.expanduser("~/.local/share/icons")):
    if _user not in FLATPAK_ICON_SEARCH:
        FLATPAK_ICON_SEARCH.append(_user)


def _find_flatpak_icon_file(name: str) -> str | None:
    """Search flatpak export and theme paths for a file matching icon name."""
    base = name.removesuffix(".desktop")
    candidates: list[Path] = []
    for root in FLATPAK_ICON_SEARCH:
        r = Path(root)
        if not r.is_dir():
            continue
        # direct file in known subdirs
        for sub in ("hicolor/scalable/apps", "hicolor/128x128/apps",
                     "hicolor/64x64/apps", "hicolor/48x48/apps",
                     "hicolor/32x32/apps", "hicolor/symbolic/apps",
                     "hicolor/256x256/apps", "scalable/apps"):
            candidates.append(r / sub / (base + ".svg"))
            candidates.append(r / sub / (base + ".png"))
    # also try theme lookup file path
    theme = _icon_theme()
    if theme is not None:
        _ensure_search_paths(theme)
        try:
            paintable = theme.lookup_icon(base, None, 48, 1, 0, 0)
            if paintable is not None:
                gfile = paintable.get_file()
                if gfile is not None:
                    path = gfile.get_path()
                    if path and Path(path).is_file():
                        # avoid image-missing fallback
                        if "image-missing" not in path:
                            return path
        except Exception:
            pass
    for p in candidates:
        if p.is_file():
            return str(p)
    return None


def resolve_icon_file(icon_value: str) -> str | None:
    if icon_value.startswith("/"):
        p = Path(icon_value)
        if p.is_file():
            return str(p)
    return None


def app_icon_image(icon_value: str, app_id: str = "", *, size: int = 32):
    """Gtk.Image for an app, with file-first fallback for Flatpak sandbox."""
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk, GLib
    except Exception:
        return None

    candidates = resolve_icon_names(icon_value, app_id)

    file_candidate = resolve_icon_file(icon_value)
    if file_candidate:
        try:
            return Gtk.Image.new_from_file(file_candidate)
        except Exception:
            pass

    for name in candidates:
        if name.startswith("/"):
            continue
        direct = _find_flatpak_icon_file(name)
        if direct:
            try:
                return Gtk.Image.new_from_file(direct)
            except Exception:
                pass

    theme = _icon_theme()
    if theme is not None:
        _ensure_search_paths(theme)
        for name in candidates:
            if name.startswith("/"):
                continue
            if icon_exists(name):
                return Gtk.Image.new_from_icon_name(name)

    for name in candidates:
        if not name.startswith("/"):
            return Gtk.Image.new_from_icon_name(name)
    return Gtk.Image.new_from_icon_name("application-x-executable")
