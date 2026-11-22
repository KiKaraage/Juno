# Host data: two approaches to compare

Open decision from PLAN.md §7. Both paths are read-only; neither becomes the default until we have measured them.

| | A: direct sources (current) | B: narrow host helper |
| --- | --- | --- |
| Lifecycle | `systemd-report --user`, `systemctl --user` | helper reads both managers over Varlink/D-Bus |
| Resources | cgroupfs via `memory.current`, `cpu.stat`, `io.stat` | helper samples cgroupfs and returns the same model |
| Sandbox reach | depends on what Platform 44 exposes on the host | works with no new Flatpak permissions |
| Extra surface | none | one unprivileged session service, caller-checked |
| Failure mode | per-source `partial`, fixture fallback | helper absent -> fixture fallback |

## Criteria (decide at milestone 6, re-check at milestone 8)

1. **Completeness**: which panels get real values on a stock distro and in the Flatpak, not just on this dev machine.
2. **Refresh cost**: wall time and parsed bytes for a full poll and a `--after-cursor` tail. Option A runs `systemd-report` twice plus `systemctl` twice, `journalctl`, `flatpak list` and a cgroupfs walk; count subprocesses.
3. **Steady-state cost**: helper stays resident versus repeated process startup; measure p50/p95 over 20 samples with `time.perf_counter`.
4. **App churn**: scope names carry a PID suffix and change every launch; measure how often each path loses a running app between polls.
5. **Permissions/privacy**: least privilege wins; redaction stays in Juno in both cases.
6. **Reliability**: ENOENT races, denied units, journal rotation, boot-ID change. Both must degrade to `partial`/`demo`, never fabricate zeros.

## How we will compare

`Sources` already takes an injected runner and filesystem roots, so both paths can feed `Collector` unchanged. Add a `HostHelperSources` adapter implementing the same provider methods, then run one benchmark script with both adapters on the host and again inside the Platform 44 sandbox. Record results here with the date and exact commands before choosing.

## Results: 2026-11-22 00:58 UTC (host only)

Exact command (from the repo root):

```sh
python3 tools/bench_host_data.py
```

The script captures one real set of command outputs, then runs 20 alternating `Collector.collect()` samples per path after a warm-up. Path A uses the real runner; path B is a **resident-helper proxy**: the same `Sources` providers with command outputs served from memory, so there is no per-poll process spawn. cgroupfs is read live in both paths, as a real helper would do. **No D-Bus helper service was implemented**, so B measures the data path, not a real IPC round trip.

| Metric | A: direct | B: helper proxy |
| --- | --- | --- |
| Full poll p50 / p95 (20 samples) | 2.591 s / 2.918 s | 0.241 s / 0.263 s |
| Subprocesses per poll | 8 | 0 |
| Parsed bytes per full poll | ~1 702 462 | same payloads, cached |
| Journal tail p50 / p95 (5 samples) | 0.013 s / 0.015 s | no process to start |
| Running app scopes, 2 s apart | 1 -> 1 (0 changed) | same cgroupfs read |

Criterion 1 (completeness inside the final Flatpak), the real helper's IPC cost, and criterion 6's denial/rotation cases were **not** measured. The sandbox half was deliberately not run: this session used the Flatpak runtime only for API checks, per the task instruction. These numbers are host-only.

**Provisional decision:** keep A as the default. A 2.6 s worker-thread poll is fine for a glanceable dashboard, and the incremental tail is cheap. B is ~10.7x faster on the data path, so it is worth revisiting if packaging shows that the Flatpak cannot reach these providers; that decision belongs with the Flatpak work, not before it.

## Refresh-budget harness (A11)

A second, deterministic harness measures the refresh path itself. It injects a
synthetic command runner, so before/after numbers are comparable on any host.

Exact command (from the repo root):

```sh
python3 tools/bench_refresh.py
```

Budgets proposed in `docs/improvements.md` A11: worker p95 under 300 ms,
main-thread work under 16 ms, 4 or fewer subprocesses per poll, under 500 kB
parsed log bytes per default refresh, 8000 retained entries maximum, zero
widgets rebuilt on a no-change refresh.

The harness reports wall time, subprocess count, stdout and log bytes, and
retained entries. It cannot report widget updates or main-thread work in a
headless process; both stay explicitly unmeasured. The sandbox half is also
unmeasured here (host-only run).

### Results: 2026-11-22 15:51 UTC (baseline, before A4/A5)

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.139 s / 0.205 s | 8.0 | 0 | 400 |
| Overlap, 5 collects of the same 400 rows | 0.161 s / 0.162 s | 8.0 | 94 942 | 2 400 |

The overlap scenario shows the A4 defect directly: five overlapping reads of
the same 400 rows leave 2 400 retained entries instead of 400. Subprocess count
(8) is above the proposed budget of 4; that belongs to A2 and is out of scope
for this phase. Widget updates and main-thread time were not measured.
