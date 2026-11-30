# Juno: next items

This file is a queue, not a record of finished work. Check an item off here when its commit lands, then rewrite this file for the next session. Read `docs/decisions.md` first for settled decisions, current behaviour and the dev loop, then `PLAN.md` for the plan and imported backlog, and `docs/glossary.md` for terms. Use the glossary terms in replies.

`PLAN.md` is local only and gitignored. Never commit it; stage explicit file paths rather than `git add -A`. `docs/decisions.md` and this file are tracked. Use the configured git identity, never fake verification evidence, and use real code scopes as commit prefixes, not item IDs. Do not work in `/var/home/ki/repo/luma` except to read reference source.

Tip after hardware cards: `6fe503a`. Baseline: 377 unit tests pass (skipped 6), `luma lint` and `inspect` report `errors: []`, `luma test` static adaptive/semantic pass. Hardware place now uses Card per hardware type, not table rows: header left side title + CountBadge + optional StatusPill for errors, right edge regular Gtk.Button "View details" opening trail detail; table lives in nested Inset well; no timestamp right side, no Show more, no row GestureClick. Sources.journal() honors window.boot_id via --boot=<id>. Show logs for hardware reads boot range via hardware_scope.

## Queue

- [x] **Hardware boot scan.** One whole boot via `Sources.journal_boot()`, hardware_scope on Snapshot, hardware sections by type, WiFi merges driver and interface, newest 5 records per section, clock-stepped correction, boot_id-aware journal(), Show logs reads boot range. Docs in host-data-approach.md with Flatpak helper p50/p95, above-limit sampled, suspend anchor. Commits `32bf37c`, `5d47820`, `c5adcc8`, `6fe503a`.
- [ ] **B3 semantic views.** Add a Views group to both log places: Important, System, Security, Hardware, Applications belonging to the current user, and All. Derive from trusted fields where present and label heuristics where not. Show counts, compose with the current `Query`, range, filter and search, and keep the group reachable at the narrow tier. Plan: PLAN.md section 12.
- [ ] **B4 structured search.** Add a field picker and match type beside the search entry. Push exact field matches into the source query where possible and evaluate substrings locally over captured fields. Pick and document one case-sensitivity rule, and make one action clear the active query. Plan: PLAN.md section 12.
- [ ] **B5 active-filter strip.** The composed `Query` and scoped derived views already shipped. Add the compact strip showing range, boot, filter and search, and make it the one-click reset surface. Keep it consistent on both log places. Plan: PLAN.md section 12.
- [x] **C2 make the leaderboard actionable.** Shipped with `FieldPredicate` on the composed `Query`, a dismissible filter chip and a View entries action. Plan: PLAN.md section 13.
- [x] **C3 cross-place drill-down.** Shipped with `unit_predicates()`, `app_predicates()` and `unit_for_entry()`; Show logs and Unit details actions use the one `Query` and a Back action restores the origin. Plan: PLAN.md section 13.
- [x] **C4 stable grouping keys.** Patterns group on `MESSAGE_ID` when supplied, else on the template; details name the method. Plan: PLAN.md section 13.
- [x] **C5 trusted-field classification.** Security events require captured fields; hardware and origin labels record `field` or `heuristic` and details show the method. Plan: PLAN.md section 13.
- [ ] **Phase 3 structural work, only when benchmarks justify it.** A1 long-lived journal reader with the command-based fallback, A7 lazy batches for long lists and A10 deferred panels with a formatted-value cache, then the D guidance and E presentation items. Do not start these before the Phase 2 queue is done. Plan: PLAN.md sections 11, 14 and 15.
- [ ] **H17 slice 2, optional.** Spike LumaUI `ListFirst` against the existing `select_list` activation callback and the shared trail. H11 and slice 1 already shipped; do not rebuild them. Plan: PLAN.md section 8.

## Skill adjustments during hardware work

- `phone-detail-trail`: document Card heading pattern (left title + CountBadge + StatusPill, right regular Button View details via heading(action=) custom row) as alternative to select_list rows; rows not selectable, no gesture, only heading button opens trail.
- `juno-headless-gtk-harness`: note Hardware sections are Card widgets, not select_list; detail via Gtk.Button label View details on right edge; table in Inset(padding="list") well with juno-table header; no GestureClick.
- `honest-host-data-benchmark`: when measuring helper, sleep past REUSE=2 s cache and handle Busy error; helper refused error for non-Flatpak callers is expected.
- New pattern: boot scan measurements record first read p50/p95, cursor tail, above-limit sampled flag, suspend anchor. See host-data-approach.md.

## Slice shape

For each item: pure logic with tests, UI, tests, then 360 px and 500 px captures with `JUNO_SHOT_DELAY=8000` and `JUNO_NO_REFRESH=1`; use `JUNO_SELECT` for a detail capture. Then run `python3 -m unittest discover -s tests` plus `luma lint`, `inspect` and `test`. Keep new parts runtime-44 verified, keep long lists capped and reported, keep collapsible state on the page instance, and add helpers to `juno/widgets.py`, `juno/model.py` or `juno/states.py` only when an item needs them. Report exactly what was checked, including what was not measured, and stop with this queue updated.
