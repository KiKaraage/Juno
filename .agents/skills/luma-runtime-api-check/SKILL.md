---
name: luma-runtime-api-check
description: Verify a LumaUI part or API value against the installed runtime 44 before using it. Use when adding a new kit part, when a widget works locally but crashes in the Flatpak, or when using a tone, type role or variant literal that may differ between the source tree and runtime 44.
---

# Check the installed runtime, not the source tree

**Trigger:** code works with the local API-level-13 kit but raises in the
Flatpak. The concrete case was `ProgressLine(tone="warning")`: the source tree
allows `warning`, runtime 44 accepts only `accent`, `good`, `neutral`,
`danger` and `chart`.

## Lesson

- `~/repo/luma` is reference only. The installed `org.projectluma.Platform//44`
  wins whenever they disagree.
- Collect every `from luma_appkit import ...` with an AST walk over the package
  and import them in runtime 44 with
  `flatpak run --command=python3 org.projectluma.Platform//44 -c '...'`.
  Do not construct widgets that way; it segfaults without a display. Read the
  installed source under `/usr/lib/python3.14/site-packages/luma_appkit` and
  `/usr/share/luma-appkit` instead.
- For literal values (tones, type roles, variants, sizes), grep the installed
  constant before using a value the source tree happens to accept.
- When a value differs, map it in one pure helper in `juno/states.py` or
  `juno/model.py`, and test every level plus the default against the installed
  allowed set. Do not scatter the fallback across pages.

## Verify

- All imported kit names import cleanly in runtime 44.
- The mapping helper's tests cover every level and an unknown level.
- The place using the value renders in the installed Flatpak with no Python
  error.
