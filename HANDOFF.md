# Juno — handoff for the next session

Copy the "Next session prompt" below into a fresh OpenCode session opened at
`/var/home/ki/repo/juno`. Work stopped here deliberately after milestone 3.
**Stop point for the next session: after milestone 7** — no Flatpak build until
a later session.

## Status

- Git HEAD: `90829a8` — "Build window shell: five places, islands, bar, details and responsive tiers".
- Commits: scaffold → data layer → window shell. **PLAN.md is untracked; never commit it.**
- Milestones 1–3 committed. Page content for milestones 4–5 is already written
  (`juno/pages/*.py`) and renders, but has not been individually reviewed yet.
- Live refresh (milestone 6) is implemented in `window.py` (worker thread +
  `GLib.idle_add` + generation counter + 20 s poll while mapped), not yet
  formally verified.
- 27 unit tests pass (`python3 -m unittest discover -s tests`).
- Window launches locally and renders at 360/500/1024/1280 in light/dark with a
  selection; screenshots in `/tmp/opencode/juno-m3-*.png`.

## Decisions and corrections

- App ID is **`io.github.kikaraage.Juno`** everywhere (Luma core apps do
  capitalise the name component, e.g. `org.projectluma.Tasks`).
- Git identity is the configured one: KiKaraage <kikaraage@tuta.io>.
- No `luma` binary and no `org.projectluma.Sdk` installed here. Platform 44 is
  installed. `luma lint/inspect/test/release-check` could not be run; report
  that honestly and never fake `verification/luma-native-evidence.json`.
- Runtime-44 API was checked with
  `flatpak run --command=python3 org.projectluma.Platform//44`: all parts used
  are present. Never import `Sparkline`, `NavigationList`, or use
  `DetailsPane(raised=)` / `BarChip(detail=)`.
- Host-data approach comparison (direct `systemd-report --user` + cgroupfs
  versus a narrow D-Bus helper) is recorded in `docs/host-data-approach.md`;
  decide at milestone 6/8 with real measurements. `Sources` is injectable so
  both adapters can feed `Collector`.

## Local dev loop

```sh
cd /var/home/ki/repo/juno
DISPLAY=:0 ./run-app
```

Screenshot hook (env read by `juno/application.py`):

```sh
DISPLAY=:0 JUNO_SHOT=/tmp/shot.png JUNO_WIDTH=360 JUNO_HEIGHT=800 \
  JUNO_SHOT_DELAY=3000 JUNO_THEME=dark JUNO_PLACE=units \
  JUNO_SELECT=systemd-journald.service ./run-app
```

`JUNO_THEME=dark` makes `run-app` export `LUMA_APPKIT_FIXED_DARK=1`. A 1024 px
capture sometimes needs `JUNO_SHOT_DELAY=5000`. Content min width means narrow
runs may render a little wider than requested (360 → ~416, 1024 → ~1171).

## Known rough edges

- Numeric values use type role `caption` (the `numeric` role rendered huge).
- `FILTERS` in `juno/pages/base.py` are generic; "running" is meaningless on
  Logs and Sources. Refine per place if a reviewer objects.
- The bar's ⋯ on phone carries Search and Sidebar; verify every function stays
  reachable at 360 px.
- `luma-app.toml` declares portals `[]` and the Flatpak has no system bus or
  `--filesystem=host`; all live host reads currently come from commands on PATH
  inside the sandbox, so expect `partial` in the final Flatpak. The fixture
  keeps every panel populated.

## Next session prompt

> Continue Juno in `/var/home/ki/repo/juno`. Read PLAN.md (untracked — never
> commit it), README.md, HANDOFF.md and the Luma build guide at
> https://simplyluma.com/agents/build-an-app.md. Do not work in
> `/var/home/ki/repo/luma` except to read reference source. Use the configured
> git identity; commit completed milestones; never commit PLAN.md and never
> fake verification evidence.
>
> Milestones 1–3 are committed (HEAD `c4467a6` includes the handoff). Finish
> milestones 4–7 in order, then **stop after milestone 7**:
> 4. visually review and polish Overview + Units;
> 5. review Logs + Apps + Sources;
> 6. verify live refresh and the source-status panel, then run the direct-vs-
>    helper comparison in `docs/host-data-approach.md`;
> 7. run `luma lint/inspect/test` (install `org.projectluma.Sdk//44` if needed,
>    otherwise report honestly), the unittest suite, and launch at 360/500/
>    1024/1280 in light and dark with a selection; screenshot and review each
>    against the guide's checklist.
>
> **Do not start milestone 8 (the Flatpak build) in this session.** Stop after
> milestone 7, commit it, update this handoff with the new HEAD and what was
> checked, and leave milestone 8 for a later session.
>
> Iterate locally with `./run-app`; use the Flatpak runtime only for API checks
> and the final build. Report exactly what was checked.
