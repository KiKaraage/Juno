# Juno: handoff for the next session

Copy the "Next session prompt" below into a fresh OpenCode session opened at `/var/home/ki/repo/juno`. Work stopped after Phase 1 of `docs/improvements.md`. A planning pass on 2026-11-23 mapped the latest UI criticism into `PLAN.md` section 8 and `docs/improvements.md` section H; no app code changed. **Next step is wave 1 of section H (H1, H2, H9, H13, H15); milestone 8 follows waves 0 to 3.**

## Status

- Milestones 1–7: `fbe1edf`, `1b876f2`, `90829a8`, `12f4569`, `b7f39fc`, `feed32c` plus handoff commits.
- Phase 0 (A4, A5, A11): `6a8adf2` through `46ab46c` and the two skill commits.
- Phase 1: `6a80be2` (A2 cache slow providers), `7345d63` (A3 incremental derived views), `5455052` (A6 row reconciliation and render skip), `969cfba` (A8 adaptive/pausable polling), `5e56c26` (A9 coalesce and cancel), `499bea3` (E3 empty and busy states), `502913e` (keep Pause visible in the narrow bar), `2da90ea` (reorder reused rows without recreating them). **PLAN.md is untracked; never commit it.**
- 2026-11-23 planning pass: `PLAN.md` section 8 and `docs/improvements.md` section H index 16 criticism-driven items; `.agents/skills/luma-scroll-lag-diagnosis/SKILL.md` is new. Both docs remain untracked. No app code or tests changed.
- `docs/glossary.md` is the shared vocabulary for Luma, LumaUI elements, systemd, systemd-report, journal and Juno concepts. AGENTS.md now points to it. Use its terms in replies and teach them when a human uses an everyday word.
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
- Loop decision from 2026-11-23: waves 0 to 3 of section H run locally, then milestone 8, then wave 4 (H14 mapping and H16 sandbox measurement).
- Health rule change approved: `SystemState` alone becomes "Needs a look" with a visible reason; concrete failing signals still produce "Degraded".
- Privacy: fold the redaction statement into the Data sources card and delete the standalone card.
- H14 is a labelled best-effort desktop-file provider with a visible match method; it never replaces the Flatpak scope mapping.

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
- Phase 2 (B1–B5, C1–C3) and Phase 3 (A1, A7, A10, C4, C5, presentation and guidance) are not started. Section H (H1–H16) is planned but not started.
- Benchmark wall times vary with host load (a 16:42 run spiked); the doc records the spread rather than treating noise as an improvement.

## Next session prompt

> Continue Juno in `/var/home/ki/repo/juno`. Read `PLAN.md` sections 1 and 8, `docs/improvements.md` sections G and H, `docs/glossary.md`, README.md and HANDOFF.md. `PLAN.md` and `docs/improvements.md` are untracked; never commit them. Use glossary terms in your replies. Do not work in `/var/home/ki/repo/luma` except to read reference source. Use the configured git identity and never fake verification evidence.
>
> Milestones 1 to 7 and Phase 1 of the backlog are complete and committed. A planning pass added `PLAN.md` section 8 and backlog items H1 to H16; no app code changed. Start **wave 1**: H1 (width-based text fit), H2 (Health reason and approved rule change), H9 (Logs Analysis rename), H13 (session duration) and H15 (app nouns and folded Privacy). Work in thin vertical slices, one commit per item: data logic, UI, tests, screenshots at 360/500/1024/1280, then `python3 -m unittest discover -s tests` plus `luma lint`, `inspect` and `test`. Add the section H prerequisite helpers only when a later item needs them. Waves 0 to 3 stay local; milestone 8 comes after them, then wave 4 (H14 and the H16 sandbox measurement). Report exactly what was checked and stop with an updated handoff.
