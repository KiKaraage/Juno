# Juno: next items

This file is a queue, not a record of finished work. Check an item off here when its commit lands, then rewrite this file for the next session. Read `docs/decisions.md` first for settled decisions, current behaviour and the dev loop, then `PLAN.md` for the plan and imported backlog, and `docs/glossary.md` for terms. Use the glossary terms in replies.

`PLAN.md` is local only and gitignored. Never commit it; stage explicit file paths rather than `git add -A`. `docs/decisions.md` and this file are tracked. Use the configured git identity, never fake verification evidence, and use real code scopes as commit prefixes, not item IDs. Do not work in `/var/home/ki/repo/luma` except to read reference source.

Tip at rewrite: 22b5ebd. Baseline after B4: 229 unit tests pass, and `luma lint`, `inspect` (`errors: []`, `native_candidate: false`) and `test` pass. Take a `git status` and test-failure baseline before editing, since more than one session can use this tree.

B4 landed with field predicates in the composed `Query`, case-sensitive exact pushdown into `journalctl`, and a sidebar search options popover with Field, Match, Range and Clear. The popover state was checked with `juno-widget-logic-check`, not in a PNG. Captures at 360, 500 and 1024 px show the foot's options button at 1024 px, while the phone drawer is absent from offscreen PNGs. The Flatpak was rebuilt and installed afterwards from tip `009ab2b`; a runtime-44 capture at 1024 px rendered the new foot with no Python error, but no Flatpak PNG shows the open popover.

Start with B5.

## Queue

- [ ] **B5 active-filter strip.** The composed `Query`, scoped derived views, semantic views and field predicates shipped. Add the compact strip showing view, range, boot, filter, search and active predicates, and make it the one-click reset surface. Keep it consistent on both log places. Plan: PLAN.md section 12.
- [ ] **C2 make the leaderboard actionable.** Selecting a pattern filters the entry list to that template with a visible chip and one-click reset, while global grouping stays primary. Reuse `Query` rather than adding a second filter path. Plan: PLAN.md section 13.
- [ ] **C3 cross-place drill-down.** Offer "show logs for this unit" from a selected unit or app and unit details from an entry. Reuse `Query`, show the active predicate, and return to the original selection on Back. Plan: PLAN.md section 13.
- [ ] **Phase 3 structural work, only when benchmarks justify it.** A1 long-lived journal reader with the command-based fallback, A7 lazy batches for long lists, A10 deferred panels and formatted-value cache, C4 stable grouping keys, C5 trusted-field classification, then the D guidance and E presentation items. Do not start these before the Phase 2 queue is done. Note that B3 already labels each view's classification method; C5 must extend that rather than add a second classifier. Plan: PLAN.md sections 11, 13, 14 and 15.
- [ ] **H17 slice 2, optional.** Spike LumaUI `ListFirst` against the existing `select_list` activation callback and the shared trail. H11 and slice 1 already shipped; do not rebuild them. Plan: PLAN.md section 8.

## Slice shape

For each item: pure logic with tests, UI, tests, then 360 px and 500 px captures with `JUNO_SHOT_DELAY=8000` and `JUNO_NO_REFRESH=1`; use `JUNO_SELECT` for a detail capture. Add a width above 901 px when a sidebar control must be visible in a PNG, because the phone drawer is a separate modal layer and is absent from offscreen captures. Then run `python3 -m unittest discover -s tests` plus `luma lint`, `inspect` and `test`. Keep new parts runtime-44 verified, keep long lists capped and reported, keep collapsible state on the page instance or window, and add helpers to `juno/widgets.py`, `juno/model.py` or `juno/states.py` only when an item needs them. Report exactly what was checked, including what was not measured, and stop with this queue updated.
