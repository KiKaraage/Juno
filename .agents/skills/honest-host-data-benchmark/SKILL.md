---
name: honest-host-data-benchmark
description: Benchmark an unimplemented data-access approach with a clearly labeled proxy, record exact commands and dates, and state what was not measured. Use when deciding between direct host reads and a resident helper.
---

# A proxy is a measurement, not the real thing

**Trigger:** Comparing two approaches where only one exists yet (e.g. direct subprocess reads vs a resident D-Bus helper).

## Lesson

- Reuse the same injected interfaces so both paths feed identical downstream code; change only the variable under test. Here, `Sources(runner=cached_runner)` served captured command outputs in-process, isolating process startup while cgroupfs stayed live in both paths.
- Label the proxy explicitly: it measures the data path, **not** a real IPC round trip, and no service was implemented.
- Record date, exact command, p50/p95 over N samples, subprocess count and parsed bytes in the decision doc. Keep any numbers copied into the skill as a clearly dated example, not as the result of the current run.
- List what was **not** measured (sandbox reach, real helper IPC, denial/rotation cases) and make a provisional decision tied to that missing measurement rather than declaring a winner.
- Audit the metrics: a counter that increments on cache hits can report the same subprocess count for both paths. Check what a counter actually increments on.
- Commit the harness together with its baseline before changing behaviour. If you later change the harness, keep the compared scenarios identical or re-baseline them; otherwise the before/after numbers are not attributable to the code change.
- Make each compared scenario exercise the path it claims to measure. If warm-up advanced a cursor to the end of the data, a later "per poll" figure is an empty tail. Read from a fresh state when comparing window sizes.

## Pitfall

Never present a proxy result as evidence that a helper was built or that a sandbox behaves a certain way. Keep verification evidence files unfaked.

## Verify

Re-run the benchmark once and confirm the numbers are stable, then re-read the doc as if you were the person making the decision.
