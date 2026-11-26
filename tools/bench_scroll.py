#!/usr/bin/env python3
"""Measure list size and forced-repaint cost while scrolling Juno, host or sandbox.

After each adjustment change the harness lets GTK present a frame, then renders
the window into a texture. That repaints the same top-fade mask a real scroll
tick repaints. The reported number is the texture render call only: frame
scheduling, compositor and vsync timing stay unmeasured, and nothing is shown
on screen. It is a proxy for repaint cost, not a frame-rate measurement.

Host (from the repo root):

    runtime=$(mktemp -d /tmp/juno-bench.XXXXXX)
    XDG_RUNTIME_DIR="$runtime" DISPLAY=:0 dbus-run-session -- env \
      LD_LIBRARY_PATH=/var/home/ki/.local/lib \
      GI_TYPELIB_PATH=/var/home/ki/.local/lib/girepository-1.0 \
      PYTHONPATH=/var/home/ki/repo/luma/src/luma-platform/appkit:/var/home/ki/repo/juno \
      LUMA_FONT_DIRS=/var/home/ki/repo/luma/src/luma-platform/appkit/fonts \
      JUNO_NO_REFRESH=1 JUNO_WIDTH=500 JUNO_HEIGHT=900 JUNO_PLACE=units \
      JUNO_BENCH_LABEL=host python3 tools/bench_scroll.py
    rm -rf "$runtime"

Sandbox, stock permissions (the script is piped in, so no filesystem is bound):

    cat tools/bench_scroll.py | flatpak run --command=python3 \
      --env=PYTHONPATH=/app/share/io.github.kikaraage.Juno \
      --env=JUNO_NO_REFRESH=1 --env=JUNO_WIDTH=500 --env=JUNO_HEIGHT=900 \
      --env=JUNO_PLACE=units --env=JUNO_BENCH_LABEL=sandbox \
      io.github.kikaraage.Juno -

Set JUNO_BENCH_LIVE=1 to let one collect finish first, then pause polling.
GSK_RENDERER=cairo makes offscreen snapshots reliable in the sandbox; the
host's GL renderer is less reliable. A run whose snapshot returns no node is
labelled ``unmeasured`` in its JSON rather than reporting partial timings.
Each run prints one ``BENCH_JSON `` line with the numbers.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone

AMPLITUDE = 12.0
TICKS_PER_BAND = 20
SETTLE_MS = 60


def percentile(values, fraction: float):
    """Linearly interpolated percentile of a non-empty sequence."""
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    part = position - low
    return ordered[low] * (1 - part) + ordered[high] * part


def summarize(samples) -> dict:
    """Millisecond summary of one tick sequence; empty input stays empty."""
    if not samples:
        return {"n": 0}
    return {
        "n": len(samples),
        "mean_ms": round(1000 * statistics.fmean(samples), 4),
        "p50_ms": round(1000 * percentile(samples, 0.5), 4),
        "p95_ms": round(1000 * percentile(samples, 0.95), 4),
        "min_ms": round(1000 * min(samples), 4),
        "max_ms": round(1000 * max(samples), 4),
        "total_s": round(sum(samples), 6),
    }


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def choose_bands(list_top: float, list_height: float, upper: float,
                 page: float, amplitude: float = AMPLITUDE) -> dict:
    """Two adjustment bands: one over the list, one at the scroll range's end.

    The lower edge stays above the kit's fade threshold (2 px) when the range
    allows it, so both bands exercise the fade mask rather than a static frame.
    """
    maximum = max(0.0, upper - page)
    floor = min(4.0, maximum)
    center = clamp(list_top + list_height / 2 - page / 2, 0.0, maximum)
    over_list = {
        "center": round(center, 2),
        "lo": round(clamp(center - amplitude, floor, maximum), 2),
        "hi": round(clamp(center + amplitude, floor, maximum), 2),
    }
    over_padding = {
        "center": round(maximum, 2),
        "lo": round(clamp(maximum - amplitude, floor, maximum), 2),
        "hi": round(clamp(maximum, floor, maximum), 2),
    }
    return {"over_list": over_list, "over_padding": over_padding}


def band_values(band: dict, count: int) -> list[float]:
    """Alternate the band edges so every tick changes the adjustment value."""
    low, high = band["lo"], band["hi"]
    return [low if index % 2 == 0 else high for index in range(count)]


def main() -> int:
    import gi
    gi.require_version("Adw", "1")
    gi.require_version("Gtk", "4.0")
    gi.require_version("Graphene", "1.0")
    from gi.repository import Adw, GLib, Graphene, Gtk

    from juno.window import JunoWindow

    place = os.environ.get("JUNO_PLACE", "units")
    ticks = int(os.environ.get("JUNO_SCROLL_TICKS", str(TICKS_PER_BAND)))
    settle_ms = int(os.environ.get("JUNO_BENCH_SETTLE", str(SETTLE_MS)))
    label = os.environ.get("JUNO_BENCH_LABEL", "host")
    live = os.environ.get("JUNO_BENCH_LIVE") == "1"
    width = int(os.environ.get("JUNO_WIDTH", "500"))
    height = int(os.environ.get("JUNO_HEIGHT", "900"))
    timeout_ms = int(os.environ.get("JUNO_BENCH_TIMEOUT_MS", "90000"))

    def walk(widget):
        yield widget
        child = widget.get_first_child()
        while child is not None:
            yield from walk(child)
            child = child.get_next_sibling()

    def row_count(listing: Gtk.ListBox) -> int:
        return sum(1 for child in walk(listing)
                   if isinstance(child, Gtk.ListBoxRow) and child.get_parent() == listing)

    def render_window(window) -> bool:
        wide, tall = window.get_width(), window.get_height()
        if wide <= 0 or tall <= 0:
            return False
        snapshot = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(window).snapshot(snapshot, wide, tall)
        node = snapshot.to_node()
        if node is None:
            return False
        window.get_renderer().render_texture(
            node, Graphene.Rect().init(0, 0, wide, tall))
        return True

    def settle_frame() -> None:
        """Let GTK present a frame; a scroll change invalidates the paintable."""
        loop = GLib.MainLoop()
        GLib.timeout_add(settle_ms, loop.quit)
        loop.run()

    def tick(adjustment, window, band) -> tuple[list[float], int]:
        samples: list[float] = []
        rendered = 0
        adjustment.set_value(band["lo"])
        settle_frame()
        render_window(window)  # warm up shaders; not part of the sample
        for value in band_values(band, ticks):
            adjustment.set_value(value)
            settle_frame()
            start = time.perf_counter()
            if render_window(window):
                samples.append(time.perf_counter() - start)
                rendered += 1
        return samples, rendered

    class BenchApp(Adw.Application):
        def __init__(self) -> None:
            super().__init__(application_id="io.github.kikaraage.Juno.scrollbench")
            self.window: JunoWindow | None = None

        def do_activate(self) -> None:
            self.window = JunoWindow(self)
            self.window.set_size_request(width, height)
            self.window.set_default_size(width, height)
            self.window.present()
            GLib.timeout_add(1800, self._start, 0)
            GLib.timeout_add(timeout_ms, self._watchdog)

        def _watchdog(self) -> bool:
            print("BENCH_JSON " + json.dumps({
                "label": label, "place": place, "status": "unmeasured: watchdog timeout",
            }), flush=True)
            self.quit()
            return GLib.SOURCE_REMOVE

        def _start(self, waited: int) -> bool:
            if live and self.window.snapshot.mode == "demo" and waited < 12000:
                GLib.timeout_add(400, self._start, waited + 400)
                return GLib.SOURCE_REMOVE
            self.window.no_refresh = True
            self.window.poll.set_paused(True)
            source = getattr(self.window, "_poll_source", None)
            if source is not None:
                GLib.source_remove(source)
                self.window._poll_source = None
            self.window.show_place(place)
            GLib.timeout_add(2500, self._measure)
            return GLib.SOURCE_REMOVE

        def _measure(self) -> bool:
            window = self.window
            clamp_widget = window.clamps[place]
            adjustment = window.scrolls[place].get_vadjustment()
            adjustment.set_value(0.0)
            settle_frame()
            listings = [widget for widget in walk(clamp_widget)
                        if isinstance(widget, Gtk.ListBox)]
            listing = max(listings, key=row_count) if listings else None
            if listing is None:
                print("BENCH_JSON " + json.dumps({"error": "no list in place", "place": place}),
                      flush=True)
                self.quit()
                return GLib.SOURCE_REMOVE
            coords = listing.translate_coordinates(clamp_widget, 0, 0)
            if len(coords) == 3:
                ok, _x, top = coords
            else:
                _x, top = coords
                ok = True
            if not ok:
                top = 0.0
            bands = choose_bands(max(0.0, float(top)), float(listing.get_height()),
                                 adjustment.get_upper(), adjustment.get_page_size())
            results = {}
            for name, band in bands.items():
                samples, rendered = tick(adjustment, window, band)
                results[name] = {**summarize(samples), "rendered": rendered}
            snapshot = window.snapshot
            payload = {
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "label": label,
                "place": place,
                "mode": snapshot.mode,
                "live_requested": live,
                "width": window.get_width(),
                "height": window.get_height(),
                "ticks": ticks,
                "settle_ms": settle_ms,
                "renderer": type(window.get_renderer()).__name__,
                "counts": {
                    "units": len(snapshot.units),
                    "logs": len(snapshot.logs),
                    "patterns": len(snapshot.patterns),
                    "apps": len(snapshot.apps),
                    "sources": len(snapshot.sources),
                },
                "lists": [{"name": widget.get_name() or "list",
                           "rows": row_count(widget),
                           "widgets": sum(1 for _ in walk(widget)) - 1}
                          for widget in listings],
                "target": {"name": listing.get_name() or "list",
                           "rows": row_count(listing),
                           "widgets": sum(1 for _ in walk(listing)) - 1,
                           "list_top": round(max(0.0, float(top)), 2),
                           "list_height": round(float(listing.get_height()), 2),
                           "upper": round(adjustment.get_upper(), 2),
                           "page": round(adjustment.get_page_size(), 2)},
                "bands": bands,
                "repaint_ms": results,
                "status": ("measured" if all(
                    result.get("rendered") == ticks for result in results.values())
                    else "unmeasured: offscreen snapshot returned no render node"),
            }
            print("BENCH_JSON " + json.dumps(payload), flush=True)
            window.close()
            self.quit()
            return GLib.SOURCE_REMOVE

    BenchApp().run([])
    return 0


if __name__ == "__main__":
    sys.exit(main())
