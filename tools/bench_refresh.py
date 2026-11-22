#!/usr/bin/env python3
"""Measure a fixed refresh sequence before and after responsiveness changes.

The default mode injects a synthetic, deterministic host so before/after runs
are comparable on any machine. ``--live`` uses real commands and labels the
result as host-only. Nothing is inferred: metrics that need a GTK process (for
example widget updates) are reported as not measured.

Exact command used for the recorded results:

    python3 tools/bench_refresh.py
"""
from __future__ import annotations

import argparse
import datetime
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from juno.collector import Collector  # noqa: E402
from juno.model import ReadWindow  # noqa: E402
from juno.sources import Sources  # noqa: E402

BURST = 400
STEADY_SAMPLES = 20
OVERLAP_SAMPLES = 5


def _journal_row(index: int) -> dict[str, str]:
    return {
        "MESSAGE": "Synthetic event %d on /tmp/juno-%d" % (index, index),
        "PRIORITY": "3" if index % 7 == 0 else "6",
        "_SYSTEMD_UNIT": "unit-%d.service" % (index % 12),
        "SYSLOG_IDENTIFIER": "synthetic",
        "_BOOT_ID": "boot-synthetic",
        "__CURSOR": "cursor-%d" % index,
        "__REALTIME_TIMESTAMP": str(1_795_149_000_000_000 + index * 1_000_000),
    }


class SyntheticHost:
    """Deterministic command runner with a fixed, bounded journal."""

    def __init__(self, *, overlap: bool = False, burst: int = BURST) -> None:
        self.overlap = overlap
        self.burst = burst
        self.calls = 0
        self.stdout_bytes = 0
        self.log_bytes = 0

    def __call__(self, argv: list[str], timeout: int) -> tuple[int, str, str]:
        self.calls += 1
        cmd = argv[0].rsplit("/", 1)[-1]
        if cmd == "journalctl":
            code, out = 0, self._journal(argv)
            self.log_bytes += len(out)
        elif cmd == "systemd-report":
            metrics = [{"name": "io.systemd.Basic.Hostname", "value": "bench-host"}]
            if "--user" not in argv:
                metrics.append({"name": "io.systemd.Basic.BootID",
                                "value": "boot-synthetic"})
            code, out = 0, json.dumps({"metrics": metrics})
        elif cmd == "systemctl":
            if "list-unit-files" in argv:
                rows = [{"unit_file": "unit-1.service", "state": "enabled"}]
            else:
                rows = [{"unit": "unit-1.service", "active": "active",
                         "load": "loaded", "description": "Synthetic"}]
            code, out = 0, json.dumps(rows)
        elif cmd == "flatpak":
            code, out = 0, "org.bench.App\tBench\t1.0\tstable\truntime\n"
        else:
            raise AssertionError("unexpected command: %r" % argv)
        self.stdout_bytes += len(out)
        return code, out, ""

    def _journal(self, argv: list[str]) -> str:
        if self.overlap:
            first = 1
        else:
            after = next((a.split("=", 1)[1] for a in argv
                          if a.startswith("--after-cursor=")), None)
            if not after:
                first = 1
            else:
                try:
                    first = int(after.rsplit("-", 1)[1]) + 1
                except ValueError:
                    first = 1
        count = int(argv[argv.index("-n") + 1]) if "-n" in argv else self.burst
        return "".join(json.dumps(_journal_row(i)) + "\n"
                       for i in range(first, min(first + count, self.burst + 1)))


def measure(*, overlap: bool, samples: int, burst: int = BURST,
            window: ReadWindow | None = None, reuse_previous: bool = True) -> dict:
    host = SyntheticHost(overlap=overlap, burst=burst)
    sources = Sources(host, log_roots=[])
    collector = Collector(sources)
    if window is not None:
        collect = lambda previous: collector.collect(previous=previous, window=window)
    else:
        collect = lambda previous: collector.collect(previous=previous)
    snapshot = collect(None)  # warm-up; also seeds the first cursor
    start_calls, start_bytes, start_log_bytes = host.calls, host.stdout_bytes, host.log_bytes
    durations: list[float] = []
    for _ in range(samples):
        started = time.perf_counter()
        snapshot = collect(snapshot if reuse_previous else None)
        durations.append(time.perf_counter() - started)
    durations.sort()
    return {
        "wall_p50_s": statistics.median(durations),
        "wall_p95_s": durations[max(0, int(len(durations) * 0.95) - 1)],
        "subprocesses_per_poll": (host.calls - start_calls) / samples,
        "stdout_bytes_per_poll": (host.stdout_bytes - start_bytes) / samples,
        "log_bytes_per_poll": (host.log_bytes - start_log_bytes) / samples,
        "retained_entries": len(snapshot.logs),
    }


def _fmt(result: dict) -> str:
    return ("wall p50 %.4fs p95 %.4fs | subprocesses/poll %.1f | "
            "log bytes/poll %.0f | retained entries %d" %
            (result["wall_p50_s"], result["wall_p95_s"],
             result["subprocesses_per_poll"], result["log_bytes_per_poll"],
             result["retained_entries"]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true",
                        help="use real commands (host-only; not comparable with synthetic runs)")
    args = parser.parse_args()
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    command = "python3 tools/bench_refresh.py" + (" --live" if args.live else "")
    print("date: %s" % stamp)
    print("command: %s" % command)
    print("mode: %s" % ("host-only, real commands" if args.live else "synthetic, deterministic"))
    if args.live:
        print("live mode is not implemented for this harness; use tools/bench_host_data.py")
        return
    steady = measure(overlap=False, samples=STEADY_SAMPLES)
    overlap = measure(overlap=True, samples=OVERLAP_SAMPLES)
    print("steady (20 collects, no new data): %s" % _fmt(steady))
    print("overlap (5 collects, same 400 rows): %s" % _fmt(overlap))
    default = ReadWindow(limit=600, max_bytes=2_000_000)
    wide = ReadWindow(limit=3000, max_bytes=2_000_000)
    narrow_result = measure(overlap=False, samples=1, burst=3000, window=default,
                            reuse_previous=False)
    wide_result = measure(overlap=False, samples=1, burst=3000, window=wide,
                          reuse_previous=False)
    print("default window, 3000-row journal: %s" % _fmt(narrow_result))
    print("wide window, 3000-row journal:    %s" % _fmt(wide_result))
    print("widget updates per poll: not measured (headless harness)")
    print("sandbox half: not measured (host-only run)")


if __name__ == "__main__":
    main()
