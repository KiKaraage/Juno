# Juno: handoff for the next session

Copy the "Next session prompt" below into a fresh OpenCode session opened at `/var/home/ki/repo/juno`. Work stopped after Phase 1 of `docs/improvements.md`. **Next step is milestone 8, the Flatpak build; do not start it in this session.**

## Status

- Milestones 1–7: `fbe1edf`, `1b876f2`, `90829a8`, `12f4569`, `b7f39fc`, `feed32c` plus handoff commits.
- Phase 0 (A4, A5, A11): `6a8adf2` through `46ab46c` and the two skill commits.
- Phase 1: `6a80be2` (A2 cache slow providers), `7345d63` (A3 incremental derived views), `5455052` (A6 row reconciliation and render skip), `969cfba` (A8 adaptive/pausable polling), `5e56c26` (A9 coalesce and cancel), `499bea3` (E3 empty and busy states), `502913e` (keep Pause visible in the narrow bar), `2da90ea` (reorder reused rows without recreating them). **PLAN.md is untracked; never commit it.**
- 77 unit tests pass (`python3 -m unittest discover -s tests`). New suites cover the incremental/full view equality, row reconciliation plan, poll cadence, refresh coalescing and empty-state wording.
- `luma lint`, `luma inspect`, `luma test` pass with SDK 44 installed, exactly as before Phase 1:
  ```sh
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 lint
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 inspect
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 test
  ```
  `inspect` still reports `errors: []`, `native_candidate: false` (expected: the evidence file is deliberately unfaked). `test` passes the static adaptive/semantic contract for four widths × pointer/touch/keyboard; runtime screenshot/keyboard/screen-reader/portal lanes are not enabled.
- Every Phase 1 change has a before/after entry in `docs/host-data-approach.md` with the exact command `python3 tools/bench_refresh.py`, the UTC date, and what was not measured. Baseline 16:22 UTC: 8 subprocesses/poll, steady p95 0.2039 s. Final 16:49 UTC: 5 subprocesses/poll, steady p95 0.1384 s. The two full-read window scenarios are slightly slower after A3 because `collect(previous=None)` forces a full rebuild; that trade-off is recorded. Widget updates, main-thread time and the sandbox half remain unmeasured.
- Live refresh smoke-tested locally with no runtime errors after each UI change. Selection screenshots at 360/500/1024/1280 px: `/tmp/opencode/juno-phase1-final/`. Empty-state screenshots with an injected empty fixture: `/tmp/opencode/juno-e3-empty.png` (source unavailable), `/tmp/opencode/juno-e3-range.png` and `juno-e3-empty-360.png` (no records in range).

## Decisions and corrections

- App ID is **`io.github.kikaraage.Juno`** everywhere.
- Git identity is the configured one: KiKaraage <kikaraage@tuta.io>.
- Runtime-44 API rule still applies: never import `Sparkline` or `NavigationList`, never use `DetailsPane(raised=)` / `BarChip(detail=)`. Check runtime API with `flatpak run --command=python3 org.projectluma.Platform//44`.
- Slow providers are `flatpak list` and both `list-unit-files` reads (180 s TTL, `force=True` on manual Refresh); health, counters, unit live state and logs are never cached. `systemctl` has no single command for both active state and enablement, so the reads are split by cadence rather than pretending the syntax can merge them.
- Derived views fold only new entries; the pure `build_*` functions remain the reference and tests assert equality after folds and evictions.
- Poll cadence: no timer while unmapped or paused, 5 s after a user action, 20 s after a refresh, 60 s after three unchanged refreshes. Pause/Live is a session choice in the bar; "Updated" toasts appear only when the active place's visible content changed.
- At most one collect runs at a time. Superseded requests produce one fresh collect on arrival; close, place change and pause cancel outstanding samples.
- Filters are per place (`Page.filters`); the sidebar foot is rebuilt on place change.
- With a selection, the bar shows that item's chip and actions only; Refresh and Filter move under ⋯. `Copy details` is the one filled key. Pause/Live stays visible even at 360 px.
- The sidebar toggle is in the title row (`set_leading`), including on a phone; it opens the drawer below 901 px. Navigation is never in the bar.
- `data/juno.css` contains only classes the code uses, token colours only, no literal font sizes.
- `luma-app.toml` declares no portals; live host reads come from commands on PATH, so expect `partial` in the final Flatpak unless the sandbox exposes them. The fixture keeps every panel populated.
- `verification/luma-native-evidence.json` is still all false/null. Never fake it; `luma release-check` is expected to fail until real evidence exists.
- `docs/improvements.md`, `PLAN.md` and the `docs/icon-*.html` explorations remain untracked; do not commit them as part of packaging.

## Local dev loop

```sh
cd /var/home/ki/repo/juno
DISPLAY=:0 ./run-app
```

Screenshot hook (read by `juno/application.py` and `juno/window.py`):

```sh
DISPLAY=:0 JUNO_SHOT=/tmp/shot.png JUNO_WIDTH=360 JUNO_HEIGHT=800 \
  JUNO_SHOT_DELAY=3500 JUNO_THEME=dark JUNO_PLACE=overview \
  JUNO_SELECT=systemd-journald.service JUNO_NO_REFRESH=1 ./run-app
```

`JUNO_THEME=dark` exports `LUMA_APPKIT_FIXED_DARK=1`. `JUNO_NO_REFRESH=1` pins the bundled fixture so a fixture-based selection survives the capture; normal launches always refresh live sources. `JUNO_FIXTURE=/path/to/snapshot.json` loads a custom fixture, which is how the E3 empty states were checked. Use `JUNO_SHOT_DELAY=6000+` when you want the live refresh to land before the capture (and expect fixture selections to be dropped if their item is absent from live data).

## Known rough edges

- `BarChip`'s label collapses to "…" when the details pane is open at ~1024 px because the bar is narrow; the full title is in the details pane. This is LumaUI compact-bar behaviour, not custom styling.
- Fixture resources have no CPU sample series, so the "CPU samples" card in the Overview details pane is empty in demo mode; live snapshots do supply it.
- The benchmark's path B was a cached in-process proxy, not a real D-Bus helper; the Flatpak-sandbox half of `docs/host-data-approach.md` is still missing.
- Phase 2 (B1–B5, C1–C3) and Phase 3 (A1, A7, A10, C4, C5, presentation and guidance) are not started.
- Benchmark wall times vary with host load (a 16:42 run spiked); the doc records the spread rather than treating noise as an improvement.

## Next session prompt

> Continue Juno in `/var/home/ki/repo/juno`. Read PLAN.md (untracked: never commit it), README.md, HANDOFF.md and the Luma build guide at https://simplyluma.com/agents/build-an-app.md. Do not work in `/var/home/ki/repo/luma` except to read reference source. Use the configured git identity; never commit PLAN.md and never fake verification evidence.
>
> Milestones 1–7 and Phase 1 of the improvement backlog (A2, A3, A6, A8, A9, E3) are complete and committed. Start **milestone 8 only**: build the Flatpak against `org.projectluma.Platform//44` (SDK 44 is installed). Pin every source to a commit or sha256, remove any developer-platform module, run `flatpak-builder --user --install`, then smoke-test outside Luma on a stock desktop. Verify imports under runtime 44, fix any API gaps, measure which host sources the sandbox can actually reach (this is the missing half of `docs/host-data-approach.md`), and redact identifiers before any export. Keep the local `./run-app` loop for visual work; use the Flatpak runtime for packaging and runtime checks. Report exactly what was checked, commit the milestone, and stop with an updated handoff.
