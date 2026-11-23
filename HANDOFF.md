# Juno: handoff for the next session

Copy the "Next session prompt" below into a fresh OpenCode session opened at `/var/home/ki/repo/juno`. Work stopped after section H wave 2, the boot-timing and Overview leader-table work, the shared phone detail trail (H17 slice 1), and backlog item C1 for Logs Timeline. The open choices are **H17 slice 2 (ListFirst spike)** and **wave 3** (H10 and a revisit of H8's range scope). Milestone 8 still follows the local waves.

## Status

- Milestones 1 to 7: `fbe1edf`, `1b876f2`, `90829a8`, `12f4569`, `b7f39fc`, `feed32c` plus handoff commits.
- Phase 0 (A4, A5, A11): `6a8adf2` through `46ab46c` and the two skill commits.
- Phase 1: `6a80be2`, `7345d63`, `5455052`, `969cfba`, `5e56c26`, `499bea3`, `502913e`, `2da90ea`.
- Section H wave 1 and its user-directed additions: `92c0a07`, `35f5d9f`, `dbf7ba5`, `5ce3369`, `5587619`, `487624b`, `7e8430f`.
- Section H wave 2, one thin slice each:
  - `a1a9c72` H3: `overview: show boot and health signals as reflowing cards`.
  - `043ca55` H4: `overview: put Identity and posture last`.
  - `9793249` H5: `units: render the State matrix as a numeric card grid`.
  - `aafcea6` H6: `units: align flapping tracker columns in a table`.
  - `360147d` user directed: `units: drop the State matrix count badge`.
  - `0b7feb0` H7: `units: split Inventory into lifecycle groups with a collapsed tail`.
  - `53267c4` user directed: `nav: put Logs Timeline second, above Logs Analysis`.
  - `c9735dd` H12: `apps: separate active, this-boot and installed sections`.
- **133 unit tests pass** (`python3 -m unittest discover -s tests`). New suites cover lifecycle bucketing, boot-scoped app starts, source-order checks for the new section layout, entry detail helpers and the honest cap note.

### Work since the previous handoff

- Boot timing, resource peaks and Overview: `bdc8789`, `388fd7f`, `810b2ec`, `a29622f`, `e2ce105`, `da09bc3`, plus supporting tests, docs and skills commits. Monotonic time to graphical with a clock-step guard, per-resource peaks, reflowing stat cards, leader tables with a full-table subpage, a health-ratio caption and an inline Boot ID.
- Phone detail trail, H17 slice 1: `b7827e1` then `e995f92`. One in-island detail page with a centred Back glyph, shared by all five selectable places. See `.agents/skills/phone-detail-trail/SKILL.md`.
- Repo: `d236620` ignores the local improvement backlog doc.
- Backlog C1, Logs Timeline: `57ec64a` `timeline: make entry rows selectable with full record details`. Rows now use a keyed `select_list`; selecting a row shows the full message, full timestamp, every captured field and a collapsed raw record, on desktop and through the shared phone trail. Copy details copies the underlying record. The list stays capped at 24 rows with a "Showing 24 of N entries" note.
- Manual-run narrow layout: `59ccf1f` `window: rebuild keyed rows when the narrow state changes`. Without `JUNO_WIDTH`, the first render was wide and the keyed listing cache kept wide rows after the window became narrow, so live strings clipped at narrow widths (scroll minimum 743 px inside a 400 px island). The cache is now dropped when `content_narrow` flips; see `.agents/skills/lumaui-tier-list-cache/SKILL.md`.
- Leader row width: `62a79a4` `widgets: give leader bars the row's free width`. The old track was a fixed-width `Gtk.Box` followed by an expanding spacer, so bars looked short and value columns sat far right. Track is now an expanding `Gtk.ProgressBar` with a fractional fill; CSS styles its `trough` and `progress` nodes with the existing tokens.
- Re-checked after the leader-row fix: 133 unit tests pass; `luma lint`, `luma inspect`, `luma test` pass with SDK 44 installed, exactly as before Phase 1:
  ```sh
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 lint
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 inspect
  flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 test
  ```
  `inspect` still reports `errors: []`, `native_candidate: false` (expected: the evidence file is deliberately unfaked). `test` passes the static adaptive/semantic contract for four widths times pointer/touch/keyboard; runtime screenshot/keyboard/screen-reader/portal lanes are not enabled.
- Widget logic was checked functionally with `/tmp/opencode/juno-wave2/check_widgets.py` under the `run-app` environment: the collapsible header is a focusable `Gtk.ToggleButton`, starts closed, toggles its `Gtk.Revealer`, and persists open state on the page instance for both Units and Apps. This is a functional check, not a screenshot check.
- C1 was checked functionally with `/tmp/opencode/juno-timeline-check/check_details.py` at 360 px under the `run-app` environment: 19 fixture rows are `entry` items; selecting one pushes a `detail` place, the details body carries the full multiline message and every captured field, emitting `clicked` on the real `lumaui-trail-back` button pops the trail without clearing the selection or the highlighted row; a synthetic 60-entry snapshot renders exactly 24 rows and reports "Showing 24 of 60 entries". No benchmark was run for C1: no refresh-path or data-volume code changed.
- Manual-run narrow layout was checked with `/tmp/opencode/juno-live-layout/diag_manual.py` (no `JUNO_WIDTH`, then resize to 360 px): the scrolled content minimum fell from 743 px to 372 px, inside the 400 px island. `/tmp/opencode/juno-live-layout/audit_manual.py` measured every place after the same resize: overview 372, logs-timeline 359, logs 294, units 187, apps 372, sources 281, all within the island. The full selection functional check still passes after the cache clear. Live 360 and 500 px captures at `/tmp/opencode/juno-live-layout/final/overview-*.png` were reviewed: cards stay inside the island and right-aligned times are visible. After the leader-row change, captures at `/tmp/opencode/juno-live-layout/rows/overview-{360,500,1024,1280}.png` were reviewed: the bar now spans the free width, the fill is proportional to each resource, and value columns stay aligned with the header at all four widths. The 1024 and 1280 PNGs were produced with `capture_one.py` because the app screenshot hook intermittently wrote no file at those widths on this host; no app traceback was present. These `/tmp` harnesses and captures are ephemeral; re-create them if the directory was cleared.
- No benchmark was run in this milestone: no refresh-path or data-volume code changed. The Phase 1 numbers in `docs/host-data-approach.md` still stand (baseline 16:22 UTC: 8 subprocesses/poll, steady p95 0.2039 s; final 16:49 UTC: 5 subprocesses/poll, steady p95 0.1384 s). Widget updates, main-thread time and the sandbox half remain unmeasured.
- Final screenshots, all four widths (360/500/1024/1280), dark theme, height 1100:
  - Overview: `/tmp/opencode/juno-wave2/final/overview-*.png`
  - Units: `/tmp/opencode/juno-wave2/final/units-*.png`
  - Apps: `/tmp/opencode/juno-wave2/final/apps-*.png`
  - Per-item captures: `/tmp/opencode/juno-wave2/h3/`, `h4/`, `h5/`, `h6/`, `h7/`, `h12/` and the sidebar-order check at `/tmp/opencode/juno-wave2/nav/`. The `h5/` set predates the badge removal; use the `final/` set for the current Units state.
  - Logs Timeline (C1), dark theme, height 1100, `JUNO_NO_REFRESH=1` and 8 s delay: `/tmp/opencode/juno-timeline-check/shots/timeline-list-360.png`, `timeline-list-500.png`, `timeline-detail-360.png`, `timeline-detail-500.png`. The detail pair used `JUNO_SELECT="('cursor', 'demo-20')"`. All four were reviewed: selectable rows, centred Back glyph, full message and all captured fields, no clipping. These live under `/tmp`, so re-capture them if that directory was cleared. Functional harness: `/tmp/opencode/juno-timeline-check/check_details.py` (also ephemeral).

## Decisions and corrections

- App ID is **`io.github.kikaraage.Juno`** everywhere. Git identity is the configured one: KiKaraage <kikaraage@tuta.io>.
- **Commit prefixes use the actual code scope, not the plan item ID.** Use `overview:`, `units:`, `apps:`, `nav:`, `health:`, `export:`, `logs:`, `timeline:`, `sources:` and so on. Do not use `h3:` or `wave2:`.
- Runtime-44 API rule still applies: never import `Sparkline` or `NavigationList`, never use `DetailsPane(raised=)` / `BarChip(detail=)`. Widget construction under plain `flatpak run --command=python3 org.projectluma.Platform//44` segfaults without a display, so check new parts by reading the installed kit source with `flatpak run --command=sh org.projectluma.Platform//44 -c 'grep ... /usr/lib/python3.14/site-packages/luma_appkit'` instead of constructing them. The `numeric` type role is present in runtime 44 `lumaui_tokens.py` and in the source-tree kit. `Gtk.Grid`, `Gtk.ToggleButton`, `Gtk.Revealer` and `Gtk.RevealerTransitionType.SLIDE_DOWN` are core GTK and were used directly.
- Slow providers are `flatpak list` and both `list-unit-files` reads (180 s TTL, `force=True` on manual Refresh); health, counters, unit live state and logs are never cached. `systemctl` has no single command for both active state and enablement, so the reads stay split.
- Poll cadence: no timer while unmapped or paused, 5 s after a user action, 20 s after a refresh, 60 s after three unchanged refreshes. Pause/Live is a session choice in the bar; "Updated" toasts appear only when the active place's visible content changed.
- At most one collect runs at a time; superseded requests produce one fresh collect on arrival; close, place change and pause cancel outstanding samples.
- Filters are per place (`Page.filters`); the sidebar foot is rebuilt on place change.
- With a selection, the bar shows that item's chip and actions only; Refresh and Filter move under ⋯. `Copy details` is the one filled key. Pause/Live stays visible even at 360 px.
- The sidebar toggle is in the title row (`set_leading`), including on a phone; it opens the drawer below 901 px. Navigation is never in the bar.
- `data/juno.css` contains only classes the code uses, token colours only, no literal font sizes.
- `luma-app.toml` declares no portals; expect `partial` in the final Flatpak. The fixture keeps every panel populated.
- `verification/luma-native-evidence.json` is still all false/null. Never fake it; `luma release-check` is expected to fail until real evidence exists.
- `docs/improvements.md` is now ignored by `.gitignore` (`d236620`). `PLAN.md` is untracked but not ignored, and the `docs/icon-*.html` explorations remain untracked. Never commit any of them; stage explicit file paths, not `git add -A`.
- Health rule from wave 1 is in force: `SystemState` alone is "Needs a look" with a visible reason; failed units, nonzero `StatusErrno` and an error rate above 1.0/min still produce "Degraded". `Health.reasons` is a computed property from the trigger fields.
- Boot ID is still not redacted by default. `Snapshot.to_dict(redact=True, choices=...)` takes a `Redaction` dataclass with defaults `boot_id=False`, `identifiers=True`, `secrets=True`, `urls=True`.
- Logs Timeline is a place with key `logs-timeline`. **Its sidebar position is now second, with Logs Analysis third** (user directed). Overview stays first and remains the default place. PAGES order is Overview, Logs Timeline, Logs Analysis, Units, Apps, Sources.
- H9's caption still reads `N groups · N occurrences · top group N×` using filtered pattern counts. Privacy is folded into the Data sources card; no standalone Privacy card remains.
- H14 remains a labelled best-effort desktop-file provider with a visible match method; it never replaces the Flatpak scope mapping.
- **Section H helpers now live in `juno/widgets.py`:** `is_narrow()`, `card_grid(bodies, columns=None)` (a `Gtk.Grid` with 2 columns when `content_narrow`, 3 otherwise), `stat_cell(name, value, role="numeric")`, `table_rows(columns, rows, header=True)` and `collapsible_section(title, body, open=False, count=None, on_toggle=None)`. Table columns are `(title, width, role)`; only `row-title` cells ellipsize, so numeric and caption values keep their full text. In the first H6 capture the caption time was ellipsized to `11:33:2...`; the fix was to stop ellipsizing non-text columns, not to widen the column.
- **State matrix has no count badge in its heading** (user directed). The per-cell counts are the numbers; a caption reports the top-8 cap only when more states exist.
- **Inventory is split into three lifecycle groups** from `juno/derive.py`: `Active` for `active_state == "active"`, `Not active` for other states, and `Inactive, masked and disabled` for `load_state == "masked"`, `active_state == "not-found"` or enablement `disabled`/`masked`. The last check wins when conditions overlap. `classify_units()` preserves input order so bucket counts add up to the filtered total. The last group starts collapsed; open state is kept on the `UnitsPage` instance for the session.
- **Apps has three sections:** `Active apps` from `app.running`, `Opened during this boot` from `started_in_boot()` in `juno/derive.py` (start timestamp at or after the current boot's `kernel_start`), and `Installed Flatpak apps` behind a collapsible section closed by default. `Running footprints` and `Recent sessions` were replaced, not kept alongside. A missing boot window produces an honest empty state, never all apps.
- Collapsible open state is session-only and is not persisted; the D3 preferences item remains unstarted.
- Loop decision: waves 0 to 3 run locally, milestone 8 comes after them, then wave 4 (H14 mapping and H16 sandbox measurement).
- No hard character slice remains in a display or derive path: the 180-char template, 160-char timeline detail, 180-char security detail, 80-char connectivity token, 24-char timeline identity key and 240-char source detail cuts are gone. `SourceStatus.detail` is now wrapped by `SourcesPage._source_row()`. The 2000-char log-file parse cap and all row-count caps stay; they are budgets, not display shortcuts. `tests/test_scaffold.py` guards the removed slices.
- `leader()` uses an expanding `Gtk.ProgressBar` for its track and calls `set_fraction()` with a clamped 0..1 value. The header keeps its fixed track spacer so `Current` and `Peak` stay aligned with the row values. `Gtk.ProgressBar` is core GTK4; its import was checked under `flatpak run --command=python3 org.projectluma.Platform//44`. Only CSS nodes `trough` and `progress` are styled, with `@luma_*` tokens.
- `JunoWindow._render()` drops the keyed listing cache when `content_narrow` flips, tracked by `_rendered_narrow`. Row layout depends on the narrow state at build time; reconciliation alone cannot change column widths. This also covers the details pane changing the content budget at desktop widths.
- Logs Timeline rows are keyed `select_list` items with kind `entry` and key `repr(entry_identity(entry))`. Selection flows through the shared phone trail; `Copy details` uses `entry_copy_text()` for entries and keeps the title/subtitle/meta path for other item kinds. The 24-row cap now reports "Showing 24 of N entries" through `cap_note()` in `juno/states.py`. `LogEntry.level` and `LogEntry.tone` are the single source for the row flag, details level and copied text.

## Local dev loop

```sh
cd /var/home/ki/repo/juno
DISPLAY=:0 ./run-app
```

Screenshot hook (read by `juno/application.py` and `juno/window.py`):

```sh
DISPLAY=:0 dbus-run-session -- env JUNO_SHOT=/tmp/shot.png JUNO_WIDTH=360 \
  JUNO_HEIGHT=1100 JUNO_SHOT_DELAY=8000 JUNO_THEME=dark JUNO_PLACE=units \
  JUNO_NO_REFRESH=1 timeout 50 ./run-app
```

`JUNO_THEME=dark` exports `LUMA_APPKIT_FIXED_DARK=1`. `JUNO_NO_REFRESH=1` pins the bundled fixture so a fixture-based selection survives the capture; normal launches always refresh live sources. `JUNO_FIXTURE=/path/to/snapshot.json` loads a custom fixture.

The user's monitor is 1366×768. The hook renders offscreen, so tall PNGs are fine; they are not screen grabs. **Use `JUNO_SHOT_DELAY=8000` whenever `JUNO_PLACE` changes the place.** The `Gtk.Stack` crossfade can still show the previous island at 3500 ms and 5000 ms. `dbus-run-session` prevents a second launch forwarding `activate` to an already-running window.

## Known rough edges

- `BarChip`'s label collapses to "…" when the details pane is open at about 1024 px because the bar is narrow; the full title is in the details pane and in the chip tooltip. This is LumaUI compact-bar behaviour, not custom styling.
- No screenshot of an open collapsible group was taken. The helper and both page instances were checked functionally with `check_widgets.py`; offscreen captures only record the closed state.
- Fixture resources have no CPU sample series, so the "CPU samples" card in the Overview details pane is empty in demo mode; live snapshots do supply it.
- The benchmark's path B was a cached in-process proxy, not a real D-Bus helper; the Flatpak-sandbox half of `docs/host-data-approach.md` is still missing.
- Benchmark wall times vary with host load; the doc records the spread rather than treating noise as an improvement.
- `PLAN.md` section 8 and `docs/improvements.md` H8/H9 still describe Logs Timeline as a section of Logs and do not mention the export redaction choice or the new sidebar order. They also predate C1's selectable rows and entry details. Treat this handoff as authoritative on those points.
- The window still cannot open narrower than 416 px even though `minimum_width=360` is declared. The 360 px layout is fine once reached; the floor comes from content minimums and is not a clipping defect. Reducing the narrow leader-table minimums would be a separate slice.
- Phase 2 is partly done: C1 (selectable timeline entries with full details) landed in `57ec64a`; B1 to B5 and C2/C3 are not started. Phase 3 (A1, A7, A10, C4, C5, presentation and guidance) is not started. Section H wave 3 (H10, H8 revisit) and H17 slice 2 (ListFirst spike) are not started; H11 is covered by the shared phone trail.
- Provider detail is now unwrapped in the model and wrapped in `SourcesPage._source_row()`. `_status()` keeps only the last stderr line, which bounds most details, but one very long line can still make a tall row. Add a visible line cap with "showing N of M" if scroll cost becomes measurable.
- `extract_after()` can raise `IndexError` when a matched key is followed by whitespace without a non-whitespace token. The old `[:80]` slice did not guard this; it is pre-existing and still open.
- More than one session can edit this working tree. Take a `git status` and test-failure baseline before editing, and recheck at the end. A run showed 12 `Collector._boots()` errors from another session's in-flight edit; they cleared without any change to this work. Do not attribute unrelated failures or files to your own change.

## Next session prompt

> Continue Juno in `/var/home/ki/repo/juno`. Read `PLAN.md` sections 1 and 8, `docs/improvements.md` sections G and H, `docs/glossary.md`, README.md, HANDOFF.md and the skill `.agents/skills/phone-detail-trail/SKILL.md`. `PLAN.md` and `docs/improvements.md` are local only (the latter is ignored, the former untracked); never commit either, and stage explicit paths rather than `git add -A`. Use glossary terms in replies. Do not work in `/var/home/ki/repo/luma` except to read reference source. Use the configured git identity and never fake verification evidence. Commit prefixes are real code scopes, not plan item IDs.
>
> Current tip is `62a79a4`. Milestones 1 to 7, Phase 1, section H waves 1 and 2, the boot-timing/Overview work, the shared phone detail trail (H17 slice 1) and backlog C1 are complete and committed. C1 made Logs Timeline rows selectable with full entry details, an honest 24-row cap and whole-record Copy details. The manual-run narrow clipping is fixed by dropping the keyed listing cache on narrow-state change, and leader bars now use the row's free width through an expanding `Gtk.ProgressBar`. Choose the next thin slice: **H17 slice 2 (ListFirst spike)**, or **wave 3** (H10 pattern/occurrence tables with bounded stable membership and a revisit of H8's `visible_equal()` logs scope). H11 is already covered by the shared trail; do not rebuild it. Check any new LumaUI part by reading the installed kit source under runtime 44, not by constructing widgets in a headless runtime python. Work in thin vertical slices, one commit per item: pure logic with tests, UI, tests, and 360/500 px captures (`JUNO_SHOT_DELAY=8000`, `JUNO_NO_REFRESH=1`; use `JUNO_SELECT` for a detail capture), then `python3 -m unittest discover -s tests` plus `luma lint`, `inspect` and `test`. Keep new parts runtime-44 verified, keep long lists capped and reported, keep collapsible state on the page instance, and add helpers to `juno/widgets.py`, `juno/model.py` or `juno/states.py` only when an item needs them. Waves 0 to 3 stay local; milestone 8 comes after them, then wave 4 (H14 and the H16 sandbox measurement). Report exactly what was checked and stop with an updated handoff.
