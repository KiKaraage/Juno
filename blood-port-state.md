# Juno on Blood: port state

One live checklist for the Blood port. Check an item when its
verification command passes in this document. Replace this file instead
of accumulating handoff notes.

Branch: `blood-port`. Goal: a native Blood binary that shows Juno's
important items correctly with Blood's `pkg/ui` kit. No Flatpak in
this pass. Search, clipboard, cgroup leaderboards and detail pages
landed in later passes (see Deferred).

Terms follow `docs/glossary.md`: a **place** is a top-level destination
(Overview, Logs Timeline, Events, Logs Analysis, Hardware, Units, Apps,
Sources, Help). A **snapshot** is the single object the UI reads.

## Scope for this pass

- [x] Native Blood package at the repo root (`package.blood`, `entry: "juno.main"`, toolchain pin 0.0.23 in `workspace.blood`, `ffi` symbols for `ui`).
- [x] Live data without `systemd-report` (absent on Debian trixie, systemd 257):
  `systemctl list-units/list-unit-files --output=json`, `journalctl -o json`.
- [x] `systemd-report generate --json=short` optional: probed once per
  collect; identity fields stay empty and the Sources place labels it
  unavailable when absent, never fabricated.

places in scope (first pass), all drawn with `ui.kit` (`tabs`, `card`,
`badge`, `empty_state`, `button`, `section_heading`):

- [x] **Overview**: host facts, health verdict and reasons, failed units, boot timestamps when available.
- [x] **Units**: live unit rows (name, active/load state, description); failing units first.
- [x] **Logs Timeline**: newest journal entries (level, unit, message).
- [x] **Events**: error and warning entries only, newest first.
- [x] **Sources**: per-provider status lines, so missing data is visible.

places out of scope (filtered out, not stubs): Logs Analysis (patterns,
templates, template grouping), Hardware (boot scan, device tokens),
Apps (flatpak/desktop footprints), Help, export, persistent cache,
polling timers beyond manual Refresh. Search, clipboard, detail
pages and drill-down landed in later passes (see Deferred).

## Data model

- [x] `Health` ported from `juno/model.py` (`health_derive`, `health_reasons`).
- [x] `Unit` rows from `systemctl --output=json` (system + user scopes, enablement merged).
- [x] `LogEntry` rows from `journalctl -o json` (traceback runs folded).
- [x] `SourceStatus` per provider (name, ok, detail, count).

## Build and verify

- [x] `blood test --engine vm juno-blood/` passes (30 tests: health
  derive/reasons, journal/unit/enablement/blame/boot-timestamp
  parsers, traceback folding, field predicates, free text, pushdown,
  critical-chain parsing, cgroup parsers, copy texts, formatting).
- [x] `blood check juno-blood/` passes.
- [x] `blood lint juno-blood/` passes (0 findings: needless clones
  removed, `muted` dropped, `entry_is_error` wired into `entry_level`,
  `main` keeps only the used `std.os.Libc` need).
- [x] wgpu-native v29 installed to `/usr/local` (`/usr/local/include/webgpu/webgpu.h`, `/usr/local/lib/libwgpu_native.so`, 228 `wgpu*` symbols). The user-local `~/.local/wgpu-native` prefix is refused by Blood (`headers outside package root`); `/usr/local` is required.
- [x] Native `blood test juno-blood/` passes (11 passed, 5 cached) and `blood build juno.main -o juno-blood-bin` succeeds (1.9M binary), via a vendored `ui` (see below). Upstream form still blocked: Blood appends `-fno-gnu-inline-asm` to external compiles while `pkg/ui/linux/ui_linux.h` emits `.deplibs` via GNU `__asm__` (anomalyco/blood#229, open; Windows sibling #214).
- [x] GUI smoke: `./juno-blood-bin` opens its window and stays running until killed by timeout (exit 124 from `timeout 8`), on Wayland (`WAYLAND_DISPLAY=wayland-0`, Vulkan Venus).
- [x] Vendored `ui` under `vendor/` (workspace members `vendor/ui`, `vendor/abi`, `vendor/ui/{authority,doc,handoff,render_plan,tokens,app}`) with the #229 `#pragma comment(lib)` patch in `vendor/ui/linux/ui_linux.h`. Editing the fetched `.blood/pkgs/` copy is refused (locked-tree hash); vendoring is the supported local override. Vendored `*_tests.blood` files are excluded (they need `verify`/`std` test batches). Delete `vendor/` and restore `.Blood` deps once #229 lands.

## Deferred

- [x] Search with field predicates and pushdown (Python `Query`): free
  text, field picker, Contains/Exact match, Clear; case-insensitive
  unless the value carries uppercase; pushdown emits
  `FIELD=value` only for case-sensitive exact predicates.
- [x] Clipboard text write via Approach B (`Runner.next` loop):
  `juno/main.blood` replaces `ui.app.run` with `Runner.open` +
  `Runner.next`; `on` sets `pending_copy`/`pending_label`, the loop
  body after `next` returns calls
  `ui.engine.host_clipboard_write(handle, text)` and sets the toast
  only on a `true` result ("Copy failed" otherwise). Copy summary
  and Copy health details on Overview, Copy details on detail
  pages. Verified: `blood check/lint/test` and native build pass,
  GUI smoke stays alive under `timeout 8` (exit 124). Not measured
  from this shell: the compositor lacks `wlr-screencopy` (`grim`
  refused) and `wl-paste` blocks on read, so the write-then-read
  round-trip through `wl-paste` could not be completed here; the
  `host_clipboard_write` bool is the in-process evidence.
- [ ] App icons from the freedesktop icon theme: blocked upstream,
  Linux `UI_CAP_ICONS` stays unset and `blood_ui_evict_icon` is a
  stub in vendored `ui` (`vendor/ui/linux/shell_linux.c`), so theme
  icons cannot render yet.
- [ ] Flatpak packaging and the D-Bus host helper.
- [x] `systemd-analyze blame` / critical-chain boot analysis: system
  and user blame plus critical chains parsed and shown in Overview
  Boot performance; Sources reports the combined analyze status.
- [x] cgroup resource leaderboards: `collect_cgroups` walks
  `/sys/fs/cgroup` (cpu.stat, memory.current/peak, io.stat,
  cgroup.procs), `Resource` rows merge into the snapshot,
  `resource_top` ranks CPU since boot, Memory, IO read and Tasks;
  Overview shows the top 5 per metric with a Details button.
  Sources reports `cgroupfs` with the object count.
- [x] Detail pages and cross-place drill-down: one in-place detail
  view (`detail_kind` unit/resource/entry) with Back and Copy
  details; unit rows, leaderboard rows and log rows open it,
  resource and entry details link onward to the unit detail page.

## Host setup (Debian trixie)

See `docs/blood-port-setup.md` for the exact command list. Short form:

```sh
sudo apt update
sudo apt install -y clang-19 libwayland-dev libxkbcommon-dev libxcb1-dev libxcb-randr0-dev libfreetype-dev libharfbuzz-dev libfontconfig-dev mesa-vulkan-drivers vulkan-tools curl ca-certificates
curl -fsSL -o /tmp/install-blood.sh https://raw.githubusercontent.com/anomalyco/blood/HEAD/tools/install/install.sh
sh /tmp/install-blood.sh
export PATH="$HOME/.blood/bin:$PATH" BLOOD_CC=clang-19
```

Notes: `clang` on trixie is clang 19; `BLOOD_CC=clang-19` is explicit
insurance. Linux `pkg/ui` also needs wgpu-native v29 (prebuilt release
in `/usr/local`, or a `BLOOD_CC` wrapper). Headless `blood test` works
without it; opening a window does not.

Minimum CPU: the default Blood build is `-march=x86-64-v3` and faults
with SIGILL (`mulx`/BMI2, 123 occurrences) on pre-Haswell CPUs (GitHub
issue #1). Ship two assets: the v3 binary and a v2 binary built with
`BLOOD_CPU=x86-64-v2` (verified: 0 BMI2/FMA/AVX instructions, GUI smoke
alive under `timeout 8`). See `docs/blood-port-setup.md` section 5.
CI (`.github/workflows/blood-build.yml`, regular Ubuntu runner) builds
both baselines, guards the v2 binary with an instruction scan, uploads
artifacts on every run, and attaches both binaries to the release on
`v*-blood.*` tags.
