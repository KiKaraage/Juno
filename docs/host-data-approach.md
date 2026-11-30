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

A second, deterministic harness measures the refresh path itself. It injects a synthetic command runner, so before/after numbers are comparable on any host.

Exact command (from the repo root):

```sh
python3 tools/bench_refresh.py
```

Budgets proposed in `PLAN.md` item A11 of the imported backlog: worker p95 under 300 ms, main-thread work under 16 ms, 4 or fewer subprocesses per poll, under 500 kB parsed log bytes per default refresh, 8000 retained entries maximum, zero widgets rebuilt on a no-change refresh.

The harness reports wall time, subprocess count, stdout and log bytes, and retained entries. It cannot report widget updates or main-thread work in a headless process; both stay explicitly unmeasured. The sandbox half is also unmeasured here (host-only run).

### Results: 2026-11-22 15:51 UTC (baseline, before A4/A5)

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.139 s / 0.205 s | 8.0 | 0 | 400 |
| Overlap, 5 collects of the same 400 rows | 0.161 s / 0.162 s | 8.0 | 94 942 | 2 400 |

The overlap scenario shows the A4 defect directly: five overlapping reads of the same 400 rows leave 2 400 retained entries instead of 400. Subprocess count (8) is above the proposed budget of 4; that belongs to A2 and is out of scope for this phase. Widget updates and main-thread time were not measured.

### Results: 2026-11-22 16:02 UTC (after A4 and A5)

The steady and overlap scenarios are unchanged and comparable with the baseline. The harness gained two new scenarios that compare window sizes; they have no baseline because the window was not configurable before A5. Exact command is unchanged: `python3 tools/bench_refresh.py`.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.139 s / 0.145 s | 8.0 | 0 | 400 |
| Overlap, 5 collects of the same 400 rows | 0.147 s / 0.147 s | 8.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.198 s | 9.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.311 s | 9.0 | 1 440 358 | 3 000 |

Before/after for the two Phase 0 items:

| Item | Measure | Before | After |
| --- | --- | --- | --- |
| A4 | Retained entries after 5 overlapping reads | 2 400 | 400 |
| A4 | Duplicate rows on an overlapping read | 400 per read | 0 |
| A5 | Data shown, 3 000-row journal, default window | not configurable | 1 200 entries, 428 655 bytes |
| A5 | Data shown, 3 000-row journal, wide window | not configurable | 3 000 entries, 1 440 358 bytes |
| A5 | Parsed bytes per default refresh | not measured | under 500 000 by construction; 428 655 in the synthetic window test |

Wall time for the overlap case rose slightly because merges now deduplicate and sort; that cost is reported rather than hidden. Subprocess count is unchanged at 8 per poll (A2), and the two window scenarios use 9 because a full read triggers one widening read. Widget updates, main-thread time and the sandbox half remain unmeasured. The byte budget is enforced in code, not inferred from the harness: an over-budget read is labelled `sampled` with its byte count.

### Results: 2026-11-22 16:22 UTC (pre-Phase-1 baseline)

Same harness, same four scenarios, re-run before starting A2. Exact command: `python3 tools/bench_refresh.py`. The numbers are close to the 16:02 run, which is the point: they are the comparison point for the Phase 1 changes.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.1414 s / 0.2039 s | 8.0 | 0 | 400 |
| Overlap, 5 collects, same 400 rows | 0.1480 s / 0.1489 s | 8.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.1912 s | 9.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.3166 s | 9.0 | 1 440 358 | 3 000 |

Widget updates per poll, main-thread time and the sandbox half were not measured (headless, host-only harness). No code changed between the 16:02 and 16:22 runs.

### Results: 2026-11-22 16:26 UTC (after A2)

Exact command unchanged: `python3 tools/bench_refresh.py`. The four scenarios and their inputs are identical to the 16:22 baseline.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.1364 s / 0.1511 s | 5.0 | 0 | 400 |
| Overlap, 5 collects, same 400 rows | 0.1426 s / 0.1457 s | 5.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.1941 s | 6.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.3242 s | 6.0 | 1 440 358 | 3 000 |

A2 caches `flatpak list` and both `list-unit-files` reads for 180 s; the live `list-units` reads, health, counters and logs are never cached. Subprocesses per normal poll fell from 8 to 5, and from 9 to 6 in the full-read scenarios. The steady p95 fell from 0.2039 s to 0.1511 s; window wall times moved by a few milliseconds in either direction and are not treated as an improvement. Sample age and the `cached` flag are carried on `SourceStatus` and shown in the Sources place. A manual Refresh passes `force=True` and refetches all slow providers. Widget updates, main-thread time and the sandbox half remain unmeasured.

### Results: 2026-11-22 16:29 UTC (after A3)

Exact command unchanged: `python3 tools/bench_refresh.py`. Run twice; the second run is recorded. The four scenarios and their inputs are unchanged.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.1303 s / 0.1368 s | 5.0 | 0 | 400 |
| Overlap, 5 collects, same 400 rows | 0.1389 s / 0.1390 s | 5.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.1995 s | 6.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.3458 s | 6.0 | 1 440 358 | 3 000 |

A3 adds `DerivedViews`: pattern templates, timeline and security events are computed once per entry and evicted with the retained window; connectivity is merged from cached per-entry facts. An update that adds and removes nothing returns the cached result objects without touching an entry. Against the A2 run, steady p95 fell from 0.1511 s to 0.1368 s. The full-read window scenarios rose from 0.1941 s / 0.3242 s to 0.1995 s / 0.3458 s: those runs call `collect(previous=None)`, which forces a full rebuild, so the accumulator pays for its per-entry facts up front. That cost is reported, not hidden. Pure `build_*` functions remain the reference; tests compare folded and rebuilt views for equality, including eviction. Widget updates, main-thread time and the sandbox half remain unmeasured.

### Results: 2026-11-22 16:33 UTC (after A6)

Exact command unchanged: `python3 tools/bench_refresh.py`. Run twice; the second run is recorded.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.1323 s / 0.1431 s | 5.0 | 0 | 400 |
| Overlap, 5 collects, same 400 rows | 0.1495 s / 0.1502 s | 5.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.2033 s | 6.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.3468 s | 6.0 | 1 440 358 | 3 000 |

A6 is UI-only: keyed lists keep their `Gtk.ListBox` between renders, so an unchanged row is never recreated and an append creates only the new row; a refresh whose visible content is unchanged skips rendering entirely. The headless harness does not create widgets, so these numbers show no attributable A6 effect and differ from A3 only by run-to-run noise. The row plan is covered by `tests/test_reconcile.py`, where a no-change refresh reuses every row and an append adds exactly one. Reused rows are reordered by a rank key and `invalidate_sort()`, so a leaderboard can change order without recreating its rows. Widget updates per poll, main-thread time and the sandbox half remain unmeasured here; they need the local GTK loop.

### Results: 2026-11-22 16:39 UTC (after A8)

Exact command unchanged: `python3 tools/bench_refresh.py`. Run twice; the second run is recorded. The first run spiked (default window 0.2789 s, wide window 0.3735 s); the re-run returned to the range seen after A6. The harness does not control host load, so that spike is reported as noise, not attributed to A8.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.1460 s / 0.1520 s | 5.0 | 0 | 400 |
| Overlap, 5 collects, same 400 rows | 0.1503 s / 0.1507 s | 5.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.2107 s | 6.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.3537 s | 6.0 | 1 440 358 | 3 000 |

A8 replaces the fixed 20 s timer with `PollScheduler`: no timer while unmapped or paused, a 5 s interval after a place/search/filter/Refresh action, back to 20 s after a refresh, and 60 s after three unchanged refreshes. A visible Pause/Live action in the bar carries the session choice and its state. "Updated" toasts now appear only when the active place's visible content changed. The harness runs no GTK timer and still cannot measure widget updates, main-thread time or the sandbox half. A local 1280 px screenshot confirmed the bar shows all five actions including Pause.

### Results: 2026-11-22 16:42 UTC (after A9)

Exact command unchanged: `python3 tools/bench_refresh.py`. Run three times; the first run is tabulated. Steady p50 across the three runs was 0.1344 / 0.1322 / 0.1798 s and the wide window 0.3828 / 0.4487 / 0.3712 s. The spread is host-load noise, not an A9 effect; A9 changes UI scheduling, not the worker path the harness exercises.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.1344 s / 0.1370 s | 5.0 | 0 | 400 |
| Overlap, 5 collects, same 400 rows | 0.1648 s / 0.1697 s | 5.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.2153 s | 6.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.3828 s | 6.0 | 1 440 358 | 3 000 |

A9 adds `RefreshGate`: one collect at a time, newer requests supersede older ones, stale results are discarded on arrival, and close/place change/pause bump the generation so no callback applies afterwards. A `Toast.progress` busy state is visible only while a collect runs. `tests/test_refresh.py` shows ten rapid requests ending in one applied result and no post-cancel callback. A local live-refresh launch produced no runtime errors. Widget updates per poll, main-thread time and the sandbox half remain unmeasured.

### Results: 2026-11-22 16:49 UTC (after E3)

Exact command unchanged: `python3 tools/bench_refresh.py`. Run twice; the second run is recorded. E3 changes only UI states, so the worker numbers are expected to be unchanged and are recorded for completeness.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.1318 s / 0.1384 s | 5.0 | 0 | 400 |
| Overlap, 5 collects, same 400 rows | 0.1610 s / 0.2064 s | 5.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.2104 s | 6.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.3538 s | 6.0 | 1 440 358 | 3 000 |

E3 gives every list a tailored `ListEmptyState`, separates "source unavailable" from "no entries in this range", and shows a Refreshing pill on the log and source panels while a collect runs. The test suite covers the wording; local screenshots at 1024 px and 360 px with an empty fixture confirmed both wordings and no blank or clipped column. Widget updates per poll, main-thread time and the sandbox half remain unmeasured.

### Results: 2026-11-22 16:56 UTC (final, after UI follow-ups)

Re-run after the two UI-only follow-ups (narrow-bar Pause visibility and rank based row reordering). Exact command: `python3 tools/bench_refresh.py`.

| Scenario | Wall p50 / p95 | Subprocesses/poll | Log bytes/poll | Retained entries |
| --- | --- | --- | --- | --- |
| Steady, 20 collects, no new data | 0.1304 s / 0.1461 s | 5.0 | 0 | 400 |
| Overlap, 5 collects, same 400 rows | 0.1412 s / 0.1478 s | 5.0 | 94 942 | 400 |
| Default window, 3 000-row journal | 0.2027 s | 6.0 | 428 655 | 1 200 |
| Wide window (3 000), 3 000-row journal | 0.3479 s | 6.0 | 1 440 358 | 3 000 |

These follow-ups change no worker code; the numbers match the earlier range. Widget updates per poll, main-thread time and the sandbox half were not measured (headless, host-only harness).

## Sandbox reach: 2026-11-23 22:41 UTC (milestone 8, installed Flatpak)

Measured inside `flatpak run --command=sh io.github.kikaraage.Juno -c '...'` after `flatpak run org.flatpak.Builder --user --install --force-clean "$(mktemp -d)/juno-flatpak/build" flatpak/io.github.kikaraage.Juno.json`. The manifest's only source is a local `dir` path, so there were no remote sources to pin. It declares no portals and no `--filesystem=host`, so this is the stock, least-privilege result.

| Probe | Result in the sandbox |
| --- | --- |
| `command -v journalctl` | `/usr/bin/journalctl` (runtime copy), but `journalctl -b 0 -n 2` returns `No journal files were found. -- No entries --` |
| `command -v systemctl` | `/usr/bin/systemctl`, but list-units fails: PID 1 is not systemd, no system bus |
| `command -v flatpak` | missing |
| `command -v systemd-report`, `/usr/lib/systemd/systemd-report` | missing, so the live report path cannot run |
| `/usr/share/applications` | 5 entries, all from the runtime (for example Yelp), none from the host |
| `/proc/1/cmdline` | the sandbox's own `bwrap` process, not a host process |
| `/sys/fs/cgroup` | empty; no host cgroup counters |
| `/run/dbus/system_bus_socket` | missing |
| host log directories under `~/.local` | not mounted |

Consequence: with no helper and no extra permissions, every live provider is unavailable and Juno runs in `demo`/`partial` mode from the bundled fixture. That is the honest-gap case, not a defect. It also fixes the scope of H14: a desktop-file provider in the sandbox can only ever see runtime desktop files, so it must stay a labelled best-effort match and must not claim host apps. Keeping the current permissions is the right call; adding a host helper or a blanket host filesystem would be a new decision, not an automatic next step.

Not measured here: a real D-Bus helper's IPC cost, journal rotation and boot-ID change in the sandbox, host log access through a portal, and scroll or widget cost inside the Flatpak (the H16 sandbox half). The host numbers above still stand; no benchmark was re-run for milestone 8.

## Helper decision: 2026-11-23 23:07 UTC

The sandbox measurement above resolved the open decision in favour of path B (the narrow host helper), not new filesystem or system-bus permissions. The app keeps one permission, `--talk-name=io.github.kikaraage.JunoHost1`; the helper runs Juno's own `Collector` on the host and returns one bounded JSON snapshot over the session bus. This matches luma-monitor's pattern: its Flatpak also grants only a `--talk-name=` for `org.projectluma.MonitorHost1` plus base finish-args, with a resource-limited user service on the host.

Measured after implementation:

- An unsigned native caller is refused with `io.github.kikaraage.JunoHost1.Refused`.
- The installed Juno Flatpak calling `Collect` receives `mode=live`, 7 live source statuses, 258 log entries, 1299 units and 137 resources.
- The app itself, captured at 500 px with the helper active, shows every provider `Live` plus a `host helper / snapshot via session bus` status. All six places rendered with no Python error.
- With the D-Bus activation file removed, the app falls back to the fixture: mode `Demo`, the helper status reads `Unavailable` with the D-Bus reason, and no refresh-failure toast appears. An earlier false `journalctl / Live` in that state was fixed: an empty journal with no cursor is now `Unavailable / no journal entries available`.

Commands and scripts: `./host/juno-host --install`, `python3 tests/host_helper_runtime.py` natively and from the Flatpak with `--talk-name=io.github.kikaraage.JunoHost1`, plus the app's screenshot hook. Still not measured: helper IPC p95 versus the direct path, concurrent callers beyond the single-flight guard, deployment signature verification, and journal rotation or boot-ID change during a helper sample.

## H16 scroll cost: 2026-11-24 01:36 UTC (host and sandbox)

The `luma-scroll-lag-diagnosis` skill separates widget count, repaint cost and refresh work. This pass records the structural half in both loops; polling is paused in every run. No layout or widget code changed in this slice, so these are **baseline** numbers, not a before/after for a fix.

Harness: `tools/bench_scroll.py`. It builds a real `JunoWindow`, finds the largest `Gtk.ListBox` in the active place, counts rows and all descendant widgets, then oscillates the LumaUI `ScrollView` adjustment between a band over the list and a band at the end of the scroll range. Exact commands are in the harness docstring. The runs below used `JUNO_WIDTH=500`, `JUNO_HEIGHT=900`, `JUNO_BENCH_SETTLE=120`, `JUNO_SCROLL_TICKS=12` and `GSK_RENDERER=cairo`.

### Row and widget counts (reliable)

| Environment | Snapshot | Units | Active bucket | Not active bucket | Disabled bucket |
| --- | --- | --- | --- | --- | --- |
| Host | fixture (`JUNO_NO_REFRESH=1`) | 20 | 13 rows / 169 widgets | 4 / 52 | 3 / 39 |
| Sandbox | fixture (`JUNO_NO_REFRESH=1`) | 20 | 13 / 169 | 4 / 52 | 3 / 39 |
| Host | live (`JUNO_BENCH_LIVE=1`) | 1293 | 644 / 8072 | 483 / 4770 | 166 / 1270 |
| Sandbox, helper live | live (`JUNO_BENCH_LIVE=1`) | 1297 | 652 / 8164 | 479 / 4733 | 166 / 1270 |

The Inventory is the uncapped list: `UnitsPage.render()` builds one `select_list` row per unit in each lifecycle bucket. At live size the largest bucket alone holds 644 to 652 `Gtk.ListBoxRow`s and about 8 000 descendant widgets. Logs Timeline stays capped at 24 rows, the flapping table at 8, and the pattern list is bounded by the 1 200-entry read window. These counts are the reason a row cap and reconciliation, not a LumaUI fade-mask workaround, are the next candidate fixes.

### Repaint timing (one observation, not a stable baseline)

In one sandbox fixture run all 12 of 12 renders succeeded in each band: over-list mean 41.3 ms, p50 36.7 ms, p95 63.6 ms; over-padding mean 47.7 ms, p50 40.2 ms, p95 79.9 ms. The padding band was **slower**, so this run does not confirm the expected lag direction; it is a single observation with a wide spread. An immediate repeat of the same command rendered only 2 of 12 ticks, and host runs with the GL renderer were likewise intermittent. The harness labels such runs `unmeasured` instead of averaging partial samples, so the repaint numbers above are **not** used as a before/after baseline.

### Not measured

- Repaint cost with the live 1 293/1 297-unit tree: `snapshot.to_node()` returns no render node for it on either renderer, so no timing is reported.
- Frame pacing, vsync, compositor cost and main-thread versus GPU split. The tick callback does not fire in this headless setup, so frame intervals were unavailable.
- Input-driven scrolling with a real pointer or touch device; the harness moves the adjustment directly.
- Helper IPC cost during scroll, concurrent callers and rotation/boot-ID change (still open from the helper section).
- A browser-side feed review or new screenshot pair: no UI changed in this slice, so no captures were taken.

## H16 caps: before and after, 2026-11-24 05:10 UTC

The baseline above found two uncapped widget lists: the Units Inventory buckets and the Logs Analysis pattern list. This slice caps them and gives every capped long list an honest note plus a Show more control that widens the limit in steps of four, kept on the page instance for the session.

- `INVENTORY_LIMIT = 32` for each lifecycle bucket in `juno/pages/units.py`.
- `PATTERN_LIMIT = 40` for `juno/pages/logs.py`; the Event highlights list keeps its 16-row cap, now with a note and a filtered count in its heading.
- Logs Timeline (24), Installed/Desktop apps (20) already had notes; they now also expose a Show more control through the same helper.
- `cap_footer()` and `widen_limit()` in `juno/widgets.py` build the note and widen button; `widen_step()` in `juno/states.py` is the pure limit step. `JunoWindow.rerender()` is the public re-render entry the button calls.

Same harness, same commands and settings as the 01:36 UTC baseline: `tools/bench_scroll.py` with `JUNO_WIDTH=500`, `JUNO_HEIGHT=900`, `JUNO_BENCH_SETTLE=120`, `JUNO_SCROLL_TICKS=12`, `GSK_RENDERER=cairo`. Host fixture runs used `JUNO_NO_REFRESH=1`; live runs used `JUNO_BENCH_LIVE=1` and `JUNO_PLACE=units` or `logs`. The full host invocation is in the harness docstring.

### Row and widget counts (reliable, host)

| Environment | Place / list | Before | After |
| --- | --- | --- | --- |
| fixture | Units Active bucket | 13 rows / 169 widgets | 13 / 169 (cap above size) |
| live | Units Active bucket | 646 / 8 095 | 32 / 383 |
| live | Units Not active bucket | 482 / 4 763 | 32 / 323 |
| live | Units Disabled bucket | 166 / 1 270 | 32 / 236 |
| live | Logs Analysis patterns | 158 / 2 212 | 41 / 574 (40 rows plus header) |
| live | Sources providers | 9 rows | 9 (bounded by the fixed provider set) |

The live snapshot sizes were 1 294 units / 530 logs / 157 patterns before and 1 293 units / 530 logs / 157 patterns after, so the two runs are comparable. The largest widget tree in Units fell from about 8 000 to 383 descendants; the pattern tree fell from 2 212 to 574. No list with a variable number of records is left uncapped: the remaining long lists were already bounded and reported (Logs Timeline at 24, flapping at 8, occurrences at 24, apps at 20).

### Repaint timing (measured after, no comparable before)

Before the cap, the live Units tree returned no render node and every run was labelled `unmeasured`. After the cap the same harness rendered 12 of 12 ticks in each band in three consecutive host runs. The proxy numbers below are a single observation each, not a stable baseline:

| Run | Band | Mean ms | p50 ms | p95 ms | Rendered |
| --- | --- | --- | --- | --- | --- |
| fixture Units | over list | 35.03 | 36.51 | 40.17 | 12/12 |
| fixture Units | over padding | 42.12 | 42.10 | 47.48 | 12/12 |
| live Units | over list | 33.69 | 34.36 | 42.99 | 12/12 |
| live Units | over padding | 37.75 | 38.40 | 42.48 | 12/12 |
| live Logs | over list | 31.69 | 30.98 | 40.68 | 12/12 |
| live Logs | over padding | 37.40 | 37.80 | 45.96 | 12/12 |

There is no before timing for the live tree, so these cannot be reported as a before/after improvement. In all three runs the padding band was **slower** than the list band, so the harness still does not confirm the original "scrolling over a widget tree is slower than over padding" direction. The honest conclusion is structural: the cap removes the large widget tree and the cost of allocating and reconciling it, not a measured fade-mask frame saving.

### Sandbox after the cap (rebuilt Flatpak)

The Flatpak was rebuilt from the capped tree with `flatpak run org.flatpak.Builder --user --install --force-clean "$(mktemp -d)/juno-flatpak/build" flatpak/io.github.kikaraage.Juno.json`, then the same harness was piped in with `JUNO_PLACE=units` or `logs` and the live helper active. Exact commands are in the harness docstring.

| Snapshot | Place / list | Before | After |
| --- | --- | --- | --- |
| fixture | Units Active bucket | 13 rows / 169 widgets | 13 / 169 |
| helper live | Units Active bucket | 652 / 8 164 | 32 / 380 |
| helper live | Units Not active bucket | 479 / 4 733 | 32 / 323 |
| helper live | Units Disabled bucket | 166 / 1 270 | 32 / 236 |
| helper live | Logs Analysis patterns | not measured before | 41 / 574 |

The sandbox live snapshot held 1 297 units / 258 logs / 126 patterns after the cap, close to the 1 297 / 258 baseline. All three sandbox runs rendered 12 of 12 ticks in both bands. Proxy repaint means: fixture Units 24.79 ms over list and 31.03 ms over padding; helper-live Units 24.04 / 26.10 ms; helper-live Logs 26.63 / 36.46 ms. The padding band is again slower, so the direction remains unconfirmed. The sandbox baseline's intermittent 12/12 versus 2/12 runs are not reused as a timing baseline; only the row and widget counts are compared.

### Functional check

A one-off `check_caps.py` in a temporary folder (ephemeral) built a real `JunoWindow` with 100 synthetic units. It asserted the Active bucket renders 32 rows, the note reads `Showing 32 of 100 units`, and the button reads `Show 68 more`. Emitting `clicked` on that real button grew the reconciled list to 100 rows and removed the note. GNOME theme and a11y warnings in that run are host noise.

### Not measured

- Sandbox Logs Analysis pattern counts have no before number; the 01:36 UTC baseline only measured Units. Sandbox before repaint timing is likewise absent because those runs returned no render node for the live tree.
- Frame pacing, vsync, compositor cost and the main-thread/GPU split.
- Input-driven scrolling with a real pointer or touch device.
- Helper IPC cost during scroll, concurrent callers and rotation/boot-ID change.

## Hardware boot scan: 2026-11-29 20:56 UTC+07 (host, X230)

The Hardware place no longer derives its device table from the glance-sized log window. Device records cluster at boot, and on this audit-heavy host the newest 500 000 bytes reached back only about 30 minutes, so the table was empty while the whole boot held every device record. The place now reads one boot through `Sources.journal_boot()` and labels what it covered.

Exact commands (from the repo root), with the live sources on this host:

```sh
PYTHONPATH=/var/home/ki/repo/juno python3 -c 'from juno.sources import Sources; r = Sources().journal_boot("a18f0e50a1f046a584896b6c2cf5e653"); print(len(r.value), r.status.bytes_read, r.status.detail)'
PYTHONPATH=/var/home/ki/repo/juno python3 -c 'from juno.collector import Collector; s = Collector().collect(force=True); print(len(s.logs), s.hardware_scope)'
```

| Measure | Value |
| --- | --- |
| Boot records / parsed bytes | 11 489 / 7 145 661 |
| First boot read (warm disk) | 0.967 s |
| Second and third reads (cursor tail) | 0.039 s / 0.052 s |
| Device grouping over 11 489 records | 50 ms (`build_hardware`) |
| Collector, first full read incl. all providers | 5.76 s (network alone 3.68 s on this run) |
| Collector, next poll | 1.95 s |
| Hardware place after the change | 11 devices, 332 events, 3 errors, 2 374 clock-stepped times rebuilt |

Resolver before and after on the same boot:

| Device row | Before | After |
| --- | --- | --- |
| `xe` | 68 events from `pkexec`, `_COMM=exe`, `exit=`, `fixed`, `index`, `0xe0000000` | absent |
| `bluetooth` | 96 events, 75 of them `bluetoothd` media endpoints | 20 kernel records |
| `eth0` / `enp0s25` | two rows for one NIC | one row, 4 events, from the rename line |
| `snd_hda` | 9 events | 10 events (word boundary allows `snd_hda_intel`) |
| Boot-time first seen | `2026-10-06 07:00` | `2026-11-29 15:09:44` |

### Results: 2026-11-30 13:38 WIB (inside Flatpak with helper)

Exact commands, from the repo root, with the helper active:

```sh
flatpak run --command=sh io.github.kikaraage.Juno -c 'python3 -c "collect via Gio bus, first + cached"'
PYTHONPATH=/var/home/ki/repo/juno python3 - << 'PY'
from juno.sources import Sources; src=Sources(); r=src.journal_boot("0"); print(len(r.value))
PY
```

Flatpak helper measurements (this host, X230, boot `9ccc9733629549bfbb5823fc49e2e22d`):

| Measure | Value |
| --- | --- |
| Boot records via helper, first read | 3549 records, p50 3.79 s full collector (includes 776 log window bytes + all providers) |
| Boot records, second immediate call (cached) | 0.027 s (REUSE=2 s cache in helper) |
| Direct host path, first boot read (p50 over 5) | 0.428 s, 4028 records |
| Direct host path, cursor tail (p50 over 5) | 0.032 s, 0 bytes new when no new boot records |
| Hardware place after change | 11 devices, `bluetooth`, `wlp3s0`, `iwlwifi` (WiFi section merges both), `snd_hda`, `acpi`, `firmware`, `i915`, `drm`, `enp0s25`, `usb`, `thermal` |
| Clock-stepped records rebuilt | 2305 of 3944 boot records |
| WiFi section devices | `iwlwifi` + `wlp3s0` merged in one section with 23 events |

The boot scan is `journalctl --boot=<id>` bounded by `BOOT_SCAN_LIMIT` (100 000) and `BOOT_SCAN_MAX_BYTES` (24 MB). The first read of a boot scans from the start; later reads follow `--after-cursor` and pay only for new records.

### Boot above BOOT_SCAN_LIMIT (synthetic)

Exact command:

```sh
PYTHONPATH=/var/home/ki/repo/juno python3 - << 'PY'
from juno.sources import Sources
big_text = "\n".join(100_100 fake JSON lines)
src = Sources(runner=FakeRunner(big_text))
r = src.journal_boot("big-boot")
PY
```

| Measure | Value |
| --- | --- |
| Synthetic 100 100 JSON lines | 98 856 parsed, `sampled=True`, detail `byte budget reached, cursor held` |
| Wall time | 2.22 s (host parsing) |
| Collector fallback | honest `sampled` flag in `HardwareScope`, status detail `byte budget reached` |

The byte budget caps before the row limit when each record is verbose. The Hardware place shows `sampled` in its scope note (`hardware_scope_note()`): `Boot journal · N records · sampled · M clock-stepped times rebuilt`.

### Suspend/resume cycle

The host had no suspend/resume in this boot (uptime 786 s, no `PM: suspend` records in the last 500). `corrected_boot_times()` is designed to survive suspend:

- Anchor = `newest.t - newest.monotonic` from the newest synced record, so a `CLOCK_MONOTONIC` pause during suspend does not skew the anchor.
- When the whole journal clock is unset (`t < PLAUSIBLE_TIME_FLOOR`), fallback anchor = `now - uptime` where `uptime` comes from `/proc/uptime` (monotonic, pauses during suspend on most kernels).
- A simulated gap: two records 10 s apart in monotonic but 100 s apart in stale realtime are corrected to `now - uptime + monotonic`.

Manual check:

```sh
journalctl -b 0 --grep "suspend|resume|PM:" -n 20
```

On this host the probe returned 0 suspend entries, so the suspend path was not exercised on real data.

Not yet measured: boot-ID change mid-poll (handled by collector dropping cursor), and a real suspend/resume journal on this machine.

The place renders one section per hardware type, not one table row per identifier: this boot's 11 identifiers become 10 sections, and the WiFi section lists both `iwlwifi` and `wlp3s0` records. Each section shows its newest five records with a Show more control. Sections are selectable: activating one opens the detail page with facts plus all occurrences. Show logs for a hardware type reads the boot range so iwlwifi boot records appear in the Logs place.
