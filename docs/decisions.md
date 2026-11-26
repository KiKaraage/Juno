# Juno: decisions and current behaviour

This is the authoritative record of settled decisions, current behaviour and the local dev loop. It is tracked in git, unlike `PLAN.md`, which is local only. `PLAN.md` holds the plan and imported backlog; `HANDOFF.md` is only the next-item queue. Use the terms in `docs/glossary.md`: place, section, part, field and mode.

## Identity and repository rules

- App ID is `io.github.kikaraage.Juno` everywhere. Git identity is the configured one: KiKaraage <kikaraage@tuta.io>.
- Commit prefixes use the actual code scope, not the plan item ID. Use `overview:`, `units:`, `apps:`, `nav:`, `logs:`, `timeline:`, `sources:` and so on, never `h3:` or `wave2:`.
- `PLAN.md` and the `docs/icon-*.html` explorations are local only. `PLAN.md` is gitignored as well as untracked, so a `git add -A` cannot stage it. Stage explicit file paths. This file and `HANDOFF.md` are tracked.
- Work in thin vertical slices: pure logic with tests, UI, tests, then captures, then the checks below. One commit per item.
- Never fake verification evidence. `verification/luma-native-evidence.json` stays all false/null and `luma release-check` is expected to fail until real evidence exists. Report exactly what was checked and what was not.

## Runtime and parts

- Code against the installed runtime 44, not the newer source tree at `~/repo/luma`. Verified absent: `Sparkline`, `NavigationList`, `DetailsPane(raised=)`, `BarChip(detail=)`.
- Check any new LumaUI part or literal tone, type role and variant by reading the installed kit source under runtime 44, not by constructing widgets in a headless runtime python. See `.agents/skills/luma-runtime-api-check/SKILL.md`.
- `ProgressLine tone 'warning'` is invalid in runtime 44. Health `warn` maps to the valid `accent` tone through `health_progress_tone()` in `juno/states.py`. The `numeric` type role is present in runtime 44.
- `data/juno.css` contains only classes the code uses, token colours only, no literal font sizes.
- Core GTK is allowed directly. `Gtk.Grid`, `Gtk.ToggleButton`, `Gtk.Revealer` and `Gtk.ProgressBar` are used without a kit wrapper.
- `Adw.AboutDialog` is core libadwaita. Luma apps use it, but it ignores LumaUI's parts. Juno does not ship that look-alike.

## About dialog and build stamp

- The `juno.about` command opens a LumaUI modal card through `LayerHost.window_host(window).present_modal()`. The card uses `Card`, `IconOnlyButton`, `TextButton` and type roles; it becomes a bottom drawer at phone width. This follows the runtime-44 modal contract, where Esc backs out, Tab stays inside and focus returns.
- `present_modal()` adds no header or close affordance. The card supplies a right-aligned header row with a quiet `IconOnlyButton("x", "Close")`; it has no title text. The version is a secondary `Button` that copies `0.1.0 (<short commit>)` to the clipboard, with spacing between the author and the button. Runtime 44 has no dedicated dialog header or clickable version part.
- The card shows the app icon, name, developer, version button, description and local build date in that order, with spacers before the icon and after the details. The description is "An insightful dashboard for your system & app logs"; the same text is in the AppStream summary and desktop entry. The developer is KiKaraage.
- `tools/write_build_info.py` writes the gitignored `juno/_build_info.py` from `git rev-parse --short=7 HEAD` and the UTC build time. `SOURCE_DATE_EPOCH` can override the timestamp for a reproducible local build, but the shipped Flatpak passes `JUNO_BUILD_TIMESTAMP` from `date -u` so the stamp is the real build time, not the manifest's mtime. Missing git data becomes `unknown`, never a fabricated value.
- The Flatpak manifest runs the generator before installing `juno/*.py`; `./run` regenerates it for source runs. `juno/build_info.py` is the only reader and falls back to `unknown` when no stamp exists. It converts the UTC stamp with `astimezone()` so the About card shows the user's local date and time.

## Shortcuts and help

- The `juno.help` command sits beside `juno.about` in the identity menu. It opens a LumaUI modal card through `LayerHost.window_host(window).present_modal()`, using `Card`, `fact_table()` and type roles only. No new LumaUI part was needed, so the runtime-44 check covered the kit names already used by About.
- `shortcut_rows()` in `juno/guide.py` walks the live `CommandRegistry`, including child commands, so every registered shortcut appears in the overlay and commands without a shortcut do not. The help topic text is pure data in the same module and covers search syntax, field names, ranges, boots, permissions and exactly what redaction removes.
- `select_list()` rows are focusable and carry a capture-phase `Gtk.EventControllerKey`: Up and Down move the selected row through `move_index()` in `juno/navigation.py`, and Enter activates the selected row. This opens the record details through the same `on_activate` path as a pointer click, and leaves the keyed ListBox and its reconciliation intact.

## Data and refresh

- A missing or denied source is honest: empty result with a reason, `mode="partial"` or `"demo"`, never a fabricated zero. `SourceStatus` detail is unwrapped in the model and wrapped by `SourcesPage._source_row()`. An empty journal with no cursor reports `Unavailable / no journal entries available`, not `Live`. See `.agents/skills/source-status-honesty/SKILL.md`.
- Slow providers are `flatpak list` and both `list-unit-files` reads. They reuse a last-good result for 180 s and a manual Refresh forces `force=True`. Health, counters, unit live state and logs are never cached. `systemctl` has no single command for both active state and enablement, so the reads stay split.
- Poll cadence lives in `juno/poll.py`: no timer while unmapped or paused, 5 s after a user action, 20 s base, 60 s after three unchanged refreshes. Pause/Live is a session choice in the bar. "Updated" toasts appear only when the active place's visible content changed.
- At most one collect runs at a time. `juno/refresh.py` bumps the generation on a new request, supersedes the older sample and cancels outstanding work on close, place change and pause. See `.agents/skills/verify-async-refresh-locally/SKILL.md`.
- Filters are per place through `Page.filters`; the sidebar foot is rebuilt on place change. Range, boot, filter, free text and `FieldPredicate` tuples compose in one frozen `Query` object built in `juno/model.py`. Boot ranges come from the records actually present via `boot_ranges()` in `juno/derive.py`; records without a boot ID or time are skipped. `scope_snapshot()` rebuilds patterns, timeline, connectivity and security for the scoped window, so the host helper path obeys the same query.
- C2: selecting a pattern sets `unit` and `template` predicates on that one `Query`; `entry_matches()` in `juno/derive.py` is the record-level rule used by Logs Timeline, so the bar chip, the "Filtered by" caption and the visible rows cannot disagree. The global leaderboard keeps every pattern; only the raw entry view narrows. The bar chip's ✕ clears predicates in one step and keeps range, boot, filter and text. Pattern details offer a View entries action in the bar and in the phone header.
- C3: `unit_predicates()`, `app_predicates()` and `unit_for_entry()` in `juno/derive.py` are the only drill-down logic. A cross-place move clears the per-place text and filter, keeps range and boot, sets one unit predicate, and records the origin place, selection, text and filter. The bar's Back action restores all four. Apps use their scope when one exists and fall back to the app ID; an entry only offers Unit details when a captured systemd field resolves to a unit in the snapshot, never by guessing from a scope name.
- C4: `pattern_identity()` groups on a captured `MESSAGE_ID` first and on the template text otherwise. `LogPattern.key` and `key_method` record which basis was used, and pattern details name it. The representative template comes from the longest sample with a newest-first, identity-based tie break, so the full builder and the folded `DerivedViews` produce equal patterns. A pattern drill-down uses a `message_id` predicate for stable groups and a `template` predicate for text groups.
- C5: `classify_entry()` returns security, hardware and origin labels with a method of `field` or `heuristic`. Security needs a captured audit context or a trusted identifier, so a message containing only "denied" produces no security event. `SecurityEvent.method` and `TimelineEvent.method` carry the same method through the derived views, and entry details show it as "Captured field" or "Message text". Fixture events without a method say "Not recorded" rather than implying evidence.
- Export writes `raw_snapshot.to_dict(redact=True, choices=self.redaction)`, so it stays the full raw snapshot and does not yet offer a filtered-view choice. `Redaction` defaults are `boot_id=False`, `identifiers=True`, `secrets=True`, `urls=True`. Boot ID is not redacted by default. Helper snapshots use `redact=False` because the IPC is local.
- `Snapshot.visible_equal(scope="logs-timeline")` checks `logs`, `sources` and `mode`. Without it, an empty field tuple made every refresh on that place look unchanged. The range is part of the window render key, not a snapshot field.
- With a selection, the bar shows that item's chip and actions only; Refresh and Filter move under the overflow menu. `Copy details` is the one filled key. Pause/Live stays visible even at 360 px. The chip label collapsing to "…" beside an open details pane at about 1024 px is LumaUI compact-bar behaviour, not custom styling.

## Health and display

- `Health.reasons` is a computed property from the trigger fields. A bare `SystemState` outside `running`, `ok`, empty and `starting` is "Needs a look" with a visible reason; `starting` suppresses "Needs a look" while the manager boots, including restarts and a low error rate. Failed units, nonzero `StatusErrno` and an error rate above 1.0/min still produce "Degraded". Active unit count only feeds the progress ratio, never the badge.
- No fixed character slice remains in a display path. Width-based ellipsize plus tooltip and details carry the full value. Row-count caps and byte budgets stay because they are budgets, not display shortcuts. See `.agents/skills/lumaui-label-width/SKILL.md`.
- The State matrix has no count badge in its heading. Per-cell counts are the numbers; a caption reports the top-8 cap only when more states exist.
- Pattern rows are two lines: a left-aligned `row-title` template with `wrap=True`, five lines and END ellipsize, and a right-aligned `caption` line from `pattern_metric_line()` reading `N reports, M errors`. Zero errors are omitted and no percentage is shown. The `numeric` type role is not used. First and last seen stay in the details facts.
- Event highlights are capped at 16 and their heading counts only records matching the current query.
- The Connectivity section uses `fact_table()`, the same part as About the system, so it has no inner inset well. A row is omitted when its value is empty. DNS fallback and rate limiting stay log-derived; the other rows come from the `network` source and override stale log text. When no wired link is active the Ethernet row reads `Wired`.
- About the system replaced Identity & posture in the Overview place. There is no posture field in the model; the section lists the host's static facts from `systemd-report` Basic metrics.
- When `SystemState` is `degraded`, the Overview Health section lists the failing units below System state, after Active units. Each line combines the unit description, active state, nonzero `StatusErrno` with its `os.strerror` text, and the newest error log line for that unit. Missing pieces are skipped, the full detail stays in a tooltip, and the list stops at five with a `+N more` caption. Sub state and systemd result are not captured by the collector, so they are never shown.
- The Active units bar uses a fixed accent tone. Health level no longer colours that bar; the badge and the failing-unit list carry the verdict.

## Layout and navigation

- PAGES order is Overview, Logs Timeline, Logs Analysis, Units, Apps, Sources. Overview is first and the default place. Logs Timeline has its own key `logs-timeline` and is second, above Logs Analysis (user directed).
- The sidebar toggle is in the title row through `set_leading`, including on a phone; it opens the drawer below 901 px. Navigation is never in the bar.
- The page header is adapted from Messages without its avatar: a trail-owned Back, an expanding left-aligned title/subtitle cluster and trailing icon actions. `page_header(trail, *, subtitle, actions, active)` reparents the kit's Back button and pins both the button and its image's parent box to 30 px so the glyph stays centred without reserving width before the title. Each place's `Page.header(snapshot, selected)` supplies the data; `header_subtitle()` in `juno/states.py` keeps it derived. The header is inert (transparent, insensitive, hidden) with no selection. See `.agents/skills/phone-detail-trail/SKILL.md`.
- Phone selection uses one shared in-island detail page on `window.trail`, with Back restoring the highlighted row. `DetailsPane` stays for wider widths. H17 slice 2, the `ListFirst` spike, is optional; H11 is covered by the shared trail and must not be rebuilt.
- `JunoWindow._render()` drops the keyed listing cache when `content_narrow` flips, tracked by `_rendered_narrow`. Row layout depends on the narrow state at build time, so reconciliation alone cannot change column widths. See `.agents/skills/lumaui-tier-list-cache/SKILL.md`.
- Section H helpers live in `juno/widgets.py`: `is_narrow()`, `card_grid(bodies, columns=None)` (2 columns when narrow, 3 otherwise), `stat_cell()`, `table_rows(columns, rows)`, `collapsible_section(title, body, open=False, count=None, on_toggle=None)` and `leader()`. Table columns are `(title, width, role)`; only `row-title` cells ellipsize so numeric and caption values keep their full text. `leader()` uses an expanding `Gtk.ProgressBar` with a clamped 0..1 fraction and styles only the `trough` and `progress` nodes.
- `collapsible_section()` uses explicit `add_css_class()` / `remove_css_class()` pairs because the host GTK binding has no `Gtk.Widget.toggle_css_class()`. Collapsible open state is session-only and is not persisted; D3 stays unstarted.
- Inventory is split into three lifecycle groups by `classify_units()` in `juno/derive.py`: Active for `active_state == "active"`, Not active for other states, and Inactive, masked and disabled for `load_state == "masked"`, `active_state == "not-found"` or enablement `disabled`/`masked`. The last check wins on overlap and input order is preserved so bucket counts add up to the filtered total. The last group starts collapsed.
- Apps has three sections: Active apps from `app.running`, Opened during this boot from `started_in_boot()` in `juno/derive.py`, and Installed Flatpak apps behind a closed collapsible section. Running footprints and Recent sessions were replaced, not kept alongside. Desktop apps are a separate closed section with a labelled best-effort note.

## Long lists and derived views

- Long lists are capped on the page instance, not in the model: `INVENTORY_LIMIT = 32` per Units lifecycle bucket, `PATTERN_LIMIT = 40` for Logs Analysis, `EVENT_LIMIT = 16` for highlights, 24 for Logs Timeline and 20 for each Apps list. `cap_footer()` pairs an honest "Showing N of M" note with a "Show %d more" button; `widen_step()` multiplies by four and clamps to the total; `JunoWindow.rerender()` re-renders on an idle. Limits are session-only.
- `LogPattern.member_keys` holds `PATTERN_MEMBER_LIMIT = 24` newest-first record references, built identically by `build_patterns()` and `DerivedViews._build_patterns()` with `(-t, repr(identity))` order. `snapshot_from_dict()` coerces decoded keys to a tuple and `to_dict(redact=True)` clears them because they are internal references, not export data.
- `pattern_occurrences()` in `juno/derive.py` is the single lookup: stored references win, and fixtures or older snapshots without them match by the same `(unit, template)` key the builders use. Its total is the pattern's full count, so the cap note is honest about the bounded read window.
- Most bundled fixture patterns have no matching record in the 19-entry log sample, so their occurrence table deliberately shows the empty state. Use `JUNO_SELECT='Using fallback DNS server <ip>'` for a detail capture with a real occurrence.

## Host helper and packaging

- Sandbox reach was measured in `docs/host-data-approach.md`: `journalctl` and `systemctl` exist without a journal or system bus, `systemd-report` and `flatpak` are absent, host `/usr` cannot be bound, and cgroup and applications roots expose only sandbox data. That resolved the open decision in favour of a narrow host helper.
- The helper lives in `host/juno-host`. Its wire format is `juno/host_protocol.py`: schema `juno-snapshot-1`, a 16 MB ceiling on both sides, and one session-bus method `Collect() -> s`. It validates the caller's app id and live instance, is single-flight, reuses a sample for 2 s and exits after 60 s idle. `host/juno-host --install` writes the activation file and a resource-limited user unit (`MemoryMax=256M`, `TasksMax=16`, `CPUWeight=50`, `NoNewPrivileges`, `RestrictAddressFamilies=AF_UNIX`, `RestrictSUIDSGID`). See `.agents/skills/flatpak-host-helper/SKILL.md`.
- The Flatpak grants only `--talk-name=io.github.kikaraage.JunoHost1`. No new filesystem or system-bus permission was added and `luma-app.toml` declares no portals. The app calls `Collect` directly so D-Bus activation works, then falls back to direct sources with an `Unavailable` helper status on failure. With the helper the mode is `live`; without it the fixture keeps every panel populated and the mode is `demo` or `partial`.
- Caller validation checks app id and live instance, not the deployment signature. A same-id local app could pass. Helper IPC p95, concurrent callers beyond the single-flight guard, and journal rotation or boot-ID change during a sample are unmeasured.
- The same builder command reinstalls the app: `flatpak run org.flatpak.Builder --user --install --force-clean /tmp/opencode/juno-flatpak/build flatpak/io.github.kikaraage.Juno.json`. The manifest's only source is a local `dir`, so there is nothing remote to pin.
- Symptom: the builder and app can fail before any check with `bwrap: Can't find source path /run/user/1000/doc/by-app/<app-id>`. Flatpak binds `by-app/<app-id>` from the document portal FUSE mount at `$XDG_RUNTIME_DIR/doc`, so every app fails at once when that mount is gone, not just Juno. A second document portal started by `dbus-run-session` with the shared runtime dir lazy-unmounts the host mount and removes it when the private session exits ([flatpak/xdg-desktop-portal#2140](https://github.com/flatpak/xdg-desktop-portal/issues/2140)).
- Fix: create nothing under `by-app`. `mkdir -p` only leaves stale directories on tmpfs below the missing mount and masks the real failure. Restart `xdg-document-portal.service` to restore the mount, and give private D-Bus sessions their own `XDG_RUNTIME_DIR` or a mount namespace. See `document-portal-recovery` for the commands.

## Known limits

- No screenshot of an open collapsible group exists. Widgets were checked functionally; offscreen captures record only the closed state.
- Fixture resources have no CPU sample series, so the CPU samples card in the Overview details pane is empty in demo mode. Live snapshots supply it.
- The window cannot open narrower than 416 px even though `minimum_width=360` is declared. The 360 px layout is fine once reached; the floor comes from content minimums, not a clipping defect.
- A cached in-process proxy was benchmarked before the helper existed. No p95 benchmark was run against the real helper. Repaint timing for the uncapped live tree was never measurable, and after the cap padding stays slower than the list, so no frame-lag direction is claimed. See `.agents/skills/honest-host-data-benchmark/SKILL.md`.
- `extract_after()` can raise `IndexError` when a matched key is followed by whitespace without a non-whitespace token. The old `[:80]` slice did not guard this; it is pre-existing and still open.
- `_status()` keeps only the last stderr line, which bounds most details, but one very long line can still make a tall row. Add a visible line cap if scroll cost becomes measurable.
- More than one session can edit this working tree. Take a `git status` and test-failure baseline before editing and recheck at the end. Do not attribute unrelated failures or files to your own change.
- `README.md` still says the Flatpak build has not started and describes five places. Treat this file and `PLAN.md` as current on those points.

## Development loop (procedure, not a decision)

```sh
cd /var/home/ki/repo/juno
DISPLAY=:0 ./run
```

Screenshot hook, read by `juno/application.py` and `juno/window.py`:

```sh
DISPLAY=:0 dbus-run-session -- env JUNO_SHOT=/tmp/shot.png JUNO_WIDTH=360 \
  JUNO_HEIGHT=1100 JUNO_SHOT_DELAY=8000 JUNO_THEME=dark JUNO_PLACE=units \
  JUNO_NO_REFRESH=1 timeout 50 ./run
```

- `JUNO_THEME=dark` exports `LUMA_APPKIT_FIXED_DARK=1`. `JUNO_NO_REFRESH=1` pins the bundled fixture so a fixture-based selection survives the capture; normal launches always refresh live sources. `JUNO_FIXTURE=/path/to/snapshot.json` loads a custom fixture.
- `JUNO_RANGE=<preset>` and `JUNO_BOOT=<boot id>` set the composed query before a capture. Both are dev-only screenshot hooks, not preferences.
- The monitor is 1366×768. The hook renders offscreen, so tall PNGs are fine and are not screen grabs. Use `JUNO_SHOT_DELAY=8000` whenever `JUNO_PLACE` changes the place; the `Gtk.Stack` crossfade can still show the previous island at 3500 ms and 5000 ms. `dbus-run-session` prevents a second launch forwarding `activate` to an already-running window. Use it for width-pinned Flatpak captures.
- Captures live under `/tmp/opencode` and are ephemeral. Recreate them when the directory is cleared. `tools/screenshot_feed.py` serves them at `http://127.0.0.1:8765/`.
- Checks after a change: `python3 -m unittest discover -s tests`, then `flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 lint`, `inspect` and `test`. `inspect` reports `errors: []` and `native_candidate: false`, which is expected because the evidence file is deliberately unfaked. The static `test` lanes run four widths times pointer, touch and keyboard; runtime screenshot, keyboard, screen-reader and portal lanes are not enabled.
