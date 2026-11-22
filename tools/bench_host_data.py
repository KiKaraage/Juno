#!/usr/bin/env python3
"""Benchmark the two host-data paths described in docs/host-data-approach.md.

A  direct sources: one bounded subprocess per provider (the current default).
B  resident-helper proxy: the *same* provider methods, but command outputs are
   captured once and then served from memory. This models the helper's key
   difference -- no per-poll process startup -- without pretending a D-Bus
   service exists. cgroupfs is read live in both paths, as a real helper would.

Nothing here is a substitute for the Flatpak-sandbox half of the comparison;
that is recorded separately in the doc when it is actually run.
"""
from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from juno.collector import Collector  # noqa: E402
from juno.sources import JOURNAL_FIELDS, Sources, default_report_binary, system_runner  # noqa: E402

SAMPLES = 20
REPORT = default_report_binary()
COMMANDS = (
    [REPORT, "generate", "--json=short"],
    [REPORT, "generate", "--json=short", "--user"],
    ["systemctl", "list-units", "--all", "--no-pager", "--plain", "--output=json"],
    ["systemctl", "list-unit-files", "--all", "--no-pager", "--plain", "--output=json"],
    ["systemctl", "list-units", "--all", "--no-pager", "--plain", "--output=json", "--user"],
    ["systemctl", "list-unit-files", "--all", "--no-pager", "--plain", "--output=json", "--user"],
    ["flatpak", "list", "--app", "--columns=application,name,version,branch,runtime"],
    ["journalctl", "-b", "0", "-o", "json", "--no-pager",
     "--output-fields=" + ",".join(JOURNAL_FIELDS), "-n", "1500"],
)


def capture() -> dict[tuple[str, ...], tuple[int, str, str]]:
    """One real read of every command, used as the helper proxy's cached payload."""
    cache = {}
    for argv in COMMANDS:
        code, out, err = system_runner(argv, 8)
        cache[tuple(argv)] = (code, out, err)
    return cache


def make_cache_runner(cache):
    calls = [0]

    def runner(argv, timeout):
        key = tuple(argv)
        if key in cache:
            return cache[key]  # resident helper: no process is spawned
        calls[0] += 1  # only an uncached miss would start a process
        return 0, "", ""

    return runner, calls


def measure(label: str, sources: Sources, calls: list[int]) -> dict:
    collector = Collector(sources)
    collector.collect()  # warm-up
    start_calls = calls[0]
    duration = []
    for _ in range(SAMPLES):
        t = time.perf_counter()
        collector.collect()
        duration.append(time.perf_counter() - t)
    duration.sort()
    return {
        "label": label,
        "p50": statistics.median(duration),
        "p95": duration[int(len(duration) * 0.95) - 1],
        "min": duration[0],
        "max": duration[-1],
        "subprocesses_per_poll": (calls[0] - start_calls) / SAMPLES,
    }


def main() -> None:
    print("capturing one real set of command outputs ...", flush=True)
    cache = capture()
    payload_bytes = sum(len(out) for _code, out, _err in cache.values())
    print("parsed bytes per full poll: %d" % payload_bytes, flush=True)

    direct_calls = [0]
    def direct_runner(argv, timeout):
        direct_calls[0] += 1
        return system_runner(argv, timeout)

    cache_runner, cached_calls = make_cache_runner(cache)
    a = measure("A direct", Sources(runner=direct_runner), direct_calls)
    b = measure("B helper proxy", Sources(runner=cache_runner), cached_calls)

    for result in (a, b):
        print("%s: p50 %.3fs p95 %.3fs min %.3fs max %.3fs subprocesses/poll %.1f" %
              (result["label"], result["p50"], result["p95"],
               result["min"], result["max"], result["subprocesses_per_poll"]), flush=True)

    # Incremental journal tail, A only: B's proxy has no process to start.
    cursor = Collector(Sources()).collect().cursor
    tail = []
    for _ in range(5):
        t = time.perf_counter()
        Sources().journal(after_cursor=cursor)
        tail.append(time.perf_counter() - t)
    print("A journal tail: p50 %.3fs p95 %.3fs (5 samples)" %
          (statistics.median(tail), sorted(tail)[4]), flush=True)

    # App churn: scope names carry a PID, so compare them between two reads.
    one = {r.unit for r in Sources().cgroup_resources().value
           if r.unit.startswith("app-flatpak-")}
    time.sleep(2)
    two = {r.unit for r in Sources().cgroup_resources().value
           if r.unit.startswith("app-flatpak-")}
    print("A app scopes: %d -> %d, changed %d in 2s" %
          (len(one), len(two), len(one ^ two)), flush=True)


if __name__ == "__main__":
    main()
