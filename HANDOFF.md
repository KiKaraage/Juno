# Juno: handoff for the next session

Copy the "Next session prompt" below into a fresh OpenCode session opened at `/var/home/ki/repo/juno`. Work stopped after **wave 1 of section H plus two user-directed additions**. The next step is **wave 2** (H3, H4, H5, H6, H7, H12); milestone 8 still follows waves 0 to 3.

## Status

- Milestones 1–7: `fbe1edf`, `1b876f2`, `90829a8`, `12f4569`, `b7f39fc`, `feed32c` plus handoff commits.
- Phase 0 (A4, A5, A11): `6a8adf2` through `46ab46c` and the two skill commits.
- Phase 1: `6a80be2`, `7345d63`, `5455052`, `969cfba`, `5e56c26`, `499bea3`, `502913e`, `2da90ea`.
- 2026-11-23 planning pass: `PLAN.md` section 8 and `docs/improvements.md` section H index H1–H16. `.agents/skills/luma-scroll-lag-diagnosis/SKILL.md` is new. Both docs remain untracked. No app code changed in that pass.
- Section H wave 1 and the user-directed additions are committed, one thin slice each:
  - `92c0a07` H1: `ui: fit identifiers to their allocation instead of character slices`.
  - `35f5d9f` H2: `health: explain badge levels and drop SystemState-only degradation`.
  - `dbf7ba5` export choices: `export: choose redacted fields and keep boot IDs by default`.
  - `5ce3369` H9: `logs: rename place to Logs Analysis and show a factual caption`.
  - `5587619` Logs Timeline: `timeline: add Logs Timeline as its own place with a range control`.
  - `487624b` H13: `apps: derive session durations from wall-clock log fields`.
  - `7e8430f` H15: `sources: name flatpak counts as apps and fold privacy into data sources`.
- **97 unit tests pass** (`python3 -m unittest discover -s tests`). New suites cover Health trigger combinations, range presets, redaction choices, flatpak noun, Privacy wording, the Logs Analysis caption and the new place.
- `luma lint`, `luma inspect`, `luma test` pass with SDK 44 installed, exactly as before Phase 1:
  ```sh
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 lint
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 inspect
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 test
  ```
  `inspect` still reports `errors: []`, `native_candidate: false` (expected: the evidence file is deliberately unfaked). `test` passes the static adaptive/semantic contract for four widths × pointer/touch/keyboard; runtime screenshot/keyboard/screen-reader/portal lanes are not enabled.
- No benchmark was run in this milestone: no refresh-path or data-volume code changed. The Phase 1 numbers in `docs/host-data-approach.md` still stand (baseline 16:22 UTC: 8 subprocesses/poll, steady p95 0.2039 s; final 16:49 UTC: 5 subprocesses/poll, steady p95 0.1384 s). Widget updates, main-thread time and the sandbox half remain unmeasured.
- Screenshots, all four widths (360/500/1024/1280), dark theme:
  - H1 selection: `/tmp/opencode/juno-wave1/h1/`
  - H2 Health: `/tmp/opencode/juno-wave1/h2/`
  - Export choice with selection: `/tmp/opencode/juno-wave1/export-final/`
  - H9 Logs Analysis: `/tmp/opencode/juno-wave1/h9/`
  - Logs Timeline: `/tmp/opencode/juno-wave1/timeline/`
  - H13 Apps: `/tmp/opencode/juno-wave1/h13/`
  - H15 Sources: `/tmp/opencode/juno-wave1/h15/`

## Decisions and corrections

- App ID is **`io.github.kikaraage.Juno`** everywhere. Git identity is the configured one: KiKaraage <kikaraage@tuta.io>.
- **Commit prefixes use the actual code scope, not the plan item ID.** Use `ui:`, `health:`, `export:`, `logs:`, `timeline:`, `apps:`, `sources:` and so on. Do not use `h1:` or `wave1:`.
- Runtime-44 API rule still applies: never import `Sparkline` or `NavigationList`, never use `DetailsPane(raised=)` / `BarChip(detail=)`. Check runtime API with `flatpak run --command=python3 org.projectluma.Platform//44`. `BarChip` there has no tooltip field, so the full selected title is set as a tooltip by walking the bar widgets after `show_bar()`; the full value is also in the details pane.
- Slow providers are `flatpak list` and both `list-unit-files` reads (180 s TTL, `force=True` on manual Refresh); health, counters, unit live state and logs are never cached. `systemctl` has no single command for both active state and enablement, so the reads stay split.
- Poll cadence: no timer while unmapped or paused, 5 s after a user action, 20 s after a refresh, 60 s after three unchanged refreshes. Pause/Live is a session choice in the bar; "Updated" toasts appear only when the active place's visible content changed.
- At most one collect runs at a time; superseded requests produce one fresh collect on arrival; close, place change and pause cancel outstanding samples.
- Filters are per place (`Page.filters`); the sidebar foot is rebuilt on place change.
- With a selection, the bar shows that item's chip and actions only; Refresh and Filter move under ⋯. `Copy details` is the one filled key. Pause/Live stays visible even at 360 px.
- The sidebar toggle is in the title row (`set_leading`), including on a phone; it opens the drawer below 901 px. Navigation is never in the bar.
- `data/juno.css` contains only classes the code uses, token colours only, no literal font sizes.
- `luma-app.toml` declares no portals; expect `partial` in the final Flatpak. The fixture keeps every panel populated.
- `verification/luma-native-evidence.json` is still all false/null. Never fake it; `luma release-check` is expected to fail until real evidence exists.
- `docs/improvements.md`, `PLAN.md` and the `docs/icon-*.html` explorations remain untracked; do not commit them as part of packaging.
- **Health rule change is in force:** `SystemState` alone is "Needs a look" with a visible reason; failed units, nonzero `StatusErrno` and an error rate above 1.0/min still produce "Degraded". `Health.reasons` is a computed property from the trigger fields, so fixture-loaded snapshots get a reason line too.
- **Boot ID is no longer redacted by default.** `Snapshot.to_dict(redact=True, choices=...)` takes a `Redaction` dataclass. Defaults: `boot_id=False`, `identifiers=True`, `secrets=True`, `urls=True`. The Export bar action grows a panel with four `Gtk.CheckButton`s; the keyboard Ctrl+E still exports immediately with the current choices. The demo fixture now uses a realistic boot ID. `PLAN.md` section 4 still says "Never ship ... BootID"; that line is now stale and was left untouched because the doc is untracked.
- **Logs Timeline is a sixth place**, key `logs-timeline`, chosen explicitly by the user over a sub-page or a rename. It holds raw entries and the Range bar action (presets All, 15m, 1h, Today from `range_window()`); Logs Analysis keeps Message patterns and Event highlights. The chosen range is in the render key and is passed to `collector.collect(window=...)`. It is **not** in `Snapshot.visible_equal()`'s logs scope because range is window state, not snapshot content. H8 is therefore partly absorbed; revisit that scope decision if a refresh ever skips a range-dependent render.
- H9's caption now reads `N groups · N occurrences · top group N×`; it uses filtered pattern counts, not raw record count, because raw records moved to Logs Timeline.
- Privacy is folded into the Data sources card; no standalone Privacy card remains.
- H14 remains a labelled best-effort desktop-file provider with a visible match method; it never replaces the Flatpak scope mapping.
- Loop decision: waves 0 to 3 run locally, milestone 8 comes after them, then wave 4 (H14 mapping and H16 sandbox measurement).
- Three local skills were updated or added for gotchas found in this milestone: `screenshot-capture` (measured 8 s place-change delay, grown panels absent from offscreen PNGs), `juno-widget-logic-check` (verify widget state outside the headless unit suite), and `process-kill-safe-match` (avoid `pkill -f` killing the invoking shell).

## Local dev loop

```sh
cd /var/home/ki/repo/juno
DISPLAY=:0 ./run-app
```

Screenshot hook (read by `juno/application.py` and `juno/window.py`):

```sh
DISPLAY=:0 JUNO_SHOT=/tmp/shot.png JUNO_WIDTH=360 JUNO_HEIGHT=900 \
  JUNO_SHOT_DELAY=8000 JUNO_THEME=dark JUNO_PLACE=logs-timeline \
  JUNO_SELECT=systemd-journald.service JUNO_NO_REFRESH=1 ./run-app
```

`JUNO_THEME=dark` exports `LUMA_APPKIT_FIXED_DARK=1`. `JUNO_NO_REFRESH=1` pins the bundled fixture so a fixture-based selection survives the capture; normal launches always refresh live sources. `JUNO_FIXTURE=/path/to/snapshot.json` loads a custom fixture.

The user's monitor is 1366×768. The hook renders offscreen, so 900 px tall PNGs are fine; they are not screen grabs. **Use `JUNO_SHOT_DELAY=8000` when `JUNO_PLACE` changes the place.** The `Gtk.Stack` crossfade can still show the previous island at 3500 ms and 5000 ms; 8000 ms captured the right content at all four widths. Same-place captures at 3500 ms are fine.

## Known rough edges

- `BarChip`'s label collapses to "…" when the details pane is open at ~1024 px because the bar is narrow; the full title is in the details pane and in the chip tooltip. This is LumaUI compact-bar behaviour, not custom styling.
- The export panel grows in `ActionCenter` (`grown == "export"`), but the offscreen `Gtk.WidgetPaintable` hook does not render it. It was verified functionally instead: four `Gtk.CheckButton`s with defaults (off, on, on, on), and toggling updates `Redaction`. No screenshot of the open panel exists.
- Fixture resources have no CPU sample series, so the "CPU samples" card in the Overview details pane is empty in demo mode; live snapshots do supply it.
- The benchmark's path B was a cached in-process proxy, not a real D-Bus helper; the Flatpak-sandbox half of `docs/host-data-approach.md` is still missing.
- Benchmark wall times vary with host load; the doc records the spread rather than treating noise as an improvement.
- Phase 2 (B1–B5, C1–C3) and Phase 3 (A1, A7, A10, C4, C5, presentation and guidance) are not started. Section H wave 2 and beyond are not started.
- `PLAN.md` section 8 and `docs/improvements.md` H8/H9 still describe Logs Timeline as a section of Logs and do not mention the export redaction choice. Treat this handoff as authoritative on those two points.

## Next session prompt

> Continue Juno in `/var/home/ki/repo/juno`. Read `PLAN.md` sections 1 and 8, `docs/improvements.md` sections G and H, `docs/glossary.md`, README.md and HANDOFF.md. `PLAN.md` and `docs/improvements.md` are untracked; never commit them. Use glossary terms in replies. Do not work in `/var/home/ki/repo/luma` except to read reference source. Use the configured git identity and never fake verification evidence. Commit prefixes are real code scopes, not plan item IDs.
>
> Milestones 1 to 7, Phase 1 and section H wave 1 are complete and committed. Wave 1 also added export redaction choices and moved Logs Timeline out of Logs into its own sixth place. Start **wave 2**: H3 (Health signals and Boot performance as cards, boot first), H4 (Identity & posture to the bottom of Overview), H5 (State matrix numeric grid), H6 (Flapping tracker table), H7 (unit lifecycle groups) and H12 (Apps sections). Add the section H prerequisite helpers in `juno/widgets.py` only when a wave 2 item needs them; check any new LumaUI part under `flatpak run --command=python3 org.projectluma.Platform//44` before importing it. Work in thin vertical slices, one commit per item: data logic, UI, tests, screenshots at 360/500/1024/1280 with `JUNO_SHOT_DELAY=8000` on place changes, then `python3 -m unittest discover -s tests` plus `luma lint`, `inspect` and `test`. Waves 0 to 3 stay local; milestone 8 comes after them, then wave 4 (H14 and the H16 sandbox measurement). Report exactly what was checked and stop with an updated handoff.
