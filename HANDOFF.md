# Juno — handoff for the next session

Copy the "Next session prompt" below into a fresh OpenCode session opened at
`/var/home/ki/repo/juno`. Work stopped here deliberately after milestone 7.
**Next step is milestone 8, the Flatpak build — do not start it in this session.**

## Status

- Milestones 1–3: `fbe1edf`, `1b876f2`, `90829a8` (plus handoff commits).
- Milestones 4–7: `12f4569` (Overview + Units polish), `b7f39fc` (Logs/Apps/
  Sources review), `feed32c` (refresh verification + host-data benchmark), and
  this final local-verification commit. **PLAN.md is untracked; never commit it.**
- `luma lint`, `luma inspect`, `luma test` all pass with SDK 44 installed:
  ```sh
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 lint
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 inspect
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 test
  ```
  `inspect` reports `errors: []`, `native_candidate: false` (expected — the
  evidence file is deliberately unfaked). `test` passes the static adaptive and
  semantic contract for all four widths × pointer/touch/keyboard; runtime
  screenshot/keyboard/screen-reader/portal lanes are not enabled.
- 27 unit tests pass (`python3 -m unittest discover -s tests`).
- Live refresh verified locally: 3 polls in 3.5 s while mapped, zero after
  unmap; a slow stale sample is discarded and the newer sample wins; a real
  collect produced `mode="live"` with all 7 sources OK. The source-status page
  shows honest record counts per provider.
- Direct-vs-helper comparison is recorded in `docs/host-data-approach.md` with a
  reproducible script (`tools/bench_host_data.py`, 2026-11-22 host-only results).
  Provisional decision: keep direct sources; revisit after packaging.
- Final selection screenshots: `/tmp/opencode/juno-m7-final/overview-{360,500,1024,1280}-{light,dark}-sel.png`.
  Earlier review sets: `/tmp/opencode/juno-m4/`, `juno-m5/`, `juno-m6/`.

## Decisions and corrections

- App ID is **`io.github.kikaraage.Juno`** everywhere.
- Git identity is the configured one: KiKaraage <kikaraage@tuta.io>.
- `org.projectluma.Sdk//44` **is now installed** (it was not at the start).
  Platform 44 is installed too. `luma` is only available through the SDK.
- Runtime-44 API rule still applies: never import `Sparkline` or
  `NavigationList`, never use `DetailsPane(raised=)` / `BarChip(detail=)`.
  Runtime API was checked with `flatpak run --command=python3 org.projectluma.Platform//44`.
- Filters are per place (`Page.filters`); the sidebar foot is rebuilt on place
  change so Logs and Sources no longer offer a meaningless "Running" filter.
- With a selection, the bar shows that item's chip and actions only; Refresh
  and Filter move under ⋯. `Copy details` is the one filled key.
- The sidebar toggle is in the title row (`set_leading`), including on a phone;
  it opens the drawer below 901 px. Navigation is never in the bar.
- `data/juno.css` now contains only classes the code uses, all colours are
  `@luma_*` tokens, and no literal font sizes remain.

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

`JUNO_THEME=dark` exports `LUMA_APPKIT_FIXED_DARK=1`. `JUNO_NO_REFRESH=1` pins
the bundled fixture so a fixture-based selection survives the capture; normal
launches always refresh live sources. Content min width means narrow runs may
render slightly wider than requested. Use `JUNO_SHOT_DELAY=6000+` when you want
the live refresh to land before the capture (and expect fixture selections to
be dropped if their item is absent from live data).

## Known rough edges

- `BarChip`'s label collapses to "…" when the details pane is open at ~1024 px
  because the bar is narrow; the full title is in the details pane. This is
  LumaUI compact-bar behaviour, not custom styling.
- Fixture resources have no CPU sample series, so the "CPU samples" card in
  the Overview details pane is empty in demo mode; live snapshots do supply it.
- `luma-app.toml` declares no portals and the Flatpak will have no system bus or
  host filesystem; live host reads currently come from commands on PATH, so
  expect `partial` in the final Flatpak unless the sandbox exposes them. The
  fixture keeps every panel populated.
- The benchmark's path B is a cached in-process proxy, not a real D-Bus helper;
  the Flatpak-sandbox half of the comparison was not run by instruction.
- `verification/luma-native-evidence.json` is still all false/null. Never fake
  it; `luma release-check` is expected to fail until real evidence exists.

## Next session prompt

> Continue Juno in `/var/home/ki/repo/juno`. Read PLAN.md (untracked — never
> commit it), README.md, HANDOFF.md and the Luma build guide at
> https://simplyluma.com/agents/build-an-app.md. Do not work in
> `/var/home/ki/repo/luma` except to read reference source. Use the configured
> git identity; never commit PLAN.md and never fake verification evidence.
>
> Milestones 1–7 are complete and committed (the last commit contains this
> handoff). Start **milestone 8 only**: build the Flatpak against
> `org.projectluma.Platform//44` (SDK 44 is installed). Pin every source to a
> commit or sha256, remove any developer-platform module, run
> `flatpak-builder --user --install`, then smoke-test outside Luma on a stock
> desktop. Verify imports under runtime 44, fix any API gaps, measure which
> host sources the sandbox can actually reach (this is the missing half of
> `docs/host-data-approach.md`), and redact identifiers before any export.
> Keep the local `./run-app` loop for visual work; use the Flatpak runtime for
> packaging and runtime checks. Report exactly what was checked, commit the
> milestone, and stop with an updated handoff.
