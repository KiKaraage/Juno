# Host data: two approaches to compare

Open decision from PLAN.md §7. Both paths are read-only; neither becomes the
default until we have measured them.

| | A — direct sources (current) | B — narrow host helper |
| --- | --- | --- |
| Lifecycle | `systemd-report --user`, `systemctl --user` | helper reads both managers over Varlink/D-Bus |
| Resources | cgroupfs via `memory.current`, `cpu.stat`, `io.stat` | helper samples cgroupfs and returns the same model |
| Sandbox reach | depends on what Platform 44 exposes on the host | works with no new Flatpak permissions |
| Extra surface | none | one unprivileged session service, caller-checked |
| Failure mode | per-source `partial`, fixture fallback | helper absent -> fixture fallback |

## Criteria (decide at milestone 6, re-check at milestone 8)

1. **Completeness** — which panels get real values on a stock distro and in the
   Flatpak, not just on this dev machine.
2. **Refresh cost** — wall time and parsed bytes for a full poll and a
   `--after-cursor` tail. Option A runs `systemd-report` twice plus `systemctl`
   twice, `journalctl`, `flatpak list` and a cgroupfs walk; count subprocesses.
3. **Steady-state cost** — helper stays resident versus repeated process
   startup; measure p50/p95 over 20 samples with `time.perf_counter`.
4. **App churn** — scope names carry a PID suffix and change every launch;
   measure how often each path loses a running app between polls.
5. **Permissions/privacy** — least privilege wins; redaction stays in Juno in
   both cases.
6. **Reliability** — ENOENT races, denied units, journal rotation, boot-ID
   change. Both must degrade to `partial`/`demo`, never fabricate zeros.

## How we will compare

`Sources` already takes an injected runner and filesystem roots, so both paths
can feed `Collector` unchanged. Add a `HostHelperSources` adapter implementing
the same provider methods, then run one benchmark script with both adapters on
the host and again inside the Platform 44 sandbox. Record results here with the
date and exact commands before choosing.
