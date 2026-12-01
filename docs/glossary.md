# Juno glossary

Purpose: a shared vocabulary. Use these words when you describe what you want, and I will use them when I explain what I changed. The goal is not vocabulary for its own sake. Precise words let us separate an observed symptom from a proposed fix, and a data field from a UI element.

The vocabulary has three layers:

1. **Luma and LumaUI**: the platform, the design language and the parts we compose.
2. **systemd and the journal**: the source data Juno reads.
3. **Juno**: the app's own model, pipeline and UI concepts.

Each entry gives a plain meaning and, where useful, the file where the term is defined. When the installed toolkit, this glossary and an online guide disagree, the installed toolkit wins.

## 1. Luma, LumaUI and the runtime

| Term | Meaning |
| --- | --- |
| Luma | The operating system Juno targets. Juno also runs on Bluefin, Fedora and Debian. |
| LumaUI | The design language and component library used by Luma apps. It is not a window style. It defines parts, placement rules, colours, type and behaviour. |
| build stamp | The generated `juno/_build_info.py` holding the build commit and build timestamp. `tools/write_build_info.py` writes it at build time; the About dialog reads it through `juno/build_info.py`. It is gitignored, not source. |
| appkit / `luma_appkit` | The Python package that provides LumaUI parts. Juno imports parts from it. |
| Platform 44 / runtime 44 | `org.projectluma.Platform//44`, the runtime that ships the appkit. Code must work against this installed runtime. |
| SDK 44 | `org.projectluma.Sdk//44`, used for `luma lint`, `luma inspect` and `luma test`. |
| API level 13 source tree | The local tree at `~/repo/luma`. It is newer than runtime 44, so a part may exist there and still be unusable in Juno. Read it as reference only. |
| Flatpak | The delivery package. Milestone 8 builds it; visual work happens locally through `./run`. |
| portal | A Flatpak permission mechanism. `luma-app.toml` currently declares none. |
| token | A named colour such as `@luma_accent` or `@luma_muted`. Literal colours in Juno CSS are a defect. |
| type role | A named text role such as `body` or `caption`, applied through `TypeLabel`. It is not a font size. |
| Lucide name | The icon naming scheme used by LumaUI parts, for example `refresh-cw` and `triangle-alert`. |
| material | One of four surfaces: a recessed **well**, a raised **chip**, the floating **bar**, and the **key** (the one primary action). |
| tier | A width class. Under 560 px is `phone`, 560 to 900 px is `compact`, above that is `regular` (`juno/window.py:239`). Width changes layout; it does not identify a device. |
| presentation mode | `windowed` or `fullscreen-mobile`. Input mode is `pointer`, `touch` or `keyboard`. Both are separate from tier. |
| `luma lint` | Checks `luma-app.toml` against the app contract. |
| `luma inspect` | Prints the contract as JSON, including what is missing. `errors: []` is the target. |
| `luma test` | Runs the declared width and input matrix. Static checks do not prove visual correctness. |
| `luma release-check` | Checks native evidence. It is expected to fail until real evidence exists. Never fake it. |
| evidence | `verification/luma-native-evidence.json`, which records only checks that actually ran (`luma-app.toml:40`). |

## 2. LumaUI elements Juno uses

### 2.1 Window and navigation

| Part | Meaning and Juno use |
| --- | --- |
| `AppWindow` | The window part. It draws the title row, icon, name and window controls. Never add a header bar or title label. |
| `Island` | The rounded content surface. Juno has one island per place; islands never nest (`juno/window.py:122`). |
| `NavigationSidebar` | The places list, using variant `resources` in Juno. |
| `SidebarRow`, `RowLead` | One place row and its leading icon or count. |
| `SidebarFoot` | The footer of the sidebar. In Juno it holds search, the place's filters and Refresh, below the pinned Sources and Help rows. |
| `SidebarToggle` | Shows or hides the sidebar; a drawer when narrow. It lives in the title row, never in the bar. |
| `DetailsPane` | A LumaUI pane for facts about a selection. Juno no longer uses it; facts now appear on the in-island detail page. Keep the import check in `PLAN.md` for reference only. |
| `ActionCenter` | The floating action bar. Refresh, Filter, Export, Copy and Pause live here. |
| `BarAction`, `BarChip` | A bar action and a chip. The bar is about the place and what you do now; its remaining chip names the active filter predicates, not a detail subject. |
| `Toast`, `ToastHost` | Brief past-tense feedback and progress. |
| `panel_list`, `PanelRow` | The small menu grown from a bar action, used today for Filter. It is the safe pattern for a range picker. |
| `Command`, `CommandRegistry` | Keyboard commands with one ID and one accessible label. |
| `EmptyState`, `ListEmptyState` | An explanatory empty panel and the short version used inside a list. |
| `Card` | A padded block for a section of Juno content. |
| `Inset` | A recessed well. `Inset(padding="list")` groups rows without divider lines. |
| `TwoColumnInset` | A fact grid that can collapse to one column when narrow. Juno no longer builds fact strips on it: runtime 44 gives both of its slots exactly half the width, so `facts()` composes rows on a plain `Inset` instead. |
| `Selection` | Applies LumaUI's selection look to a `Gtk.ListBox`. Never draw a selection colour by hand. |
| `CountBadge`, `StatusPill` | A count and a status word with a tone. |
| `ProgressLine` | The single progress look. Its `label=` is accessibility text, not visible text. |
| `Disclosure` | A summary button with a rotating chevron, in `line` or `card` form. Holds `expanded` and reports `connect_toggled`. Import verified in runtime 44; it folds a section, it is not a count-based Show more control. |
| `NavigationTrail`, `PageHeader` | The kit's navigation model and header. `PageHeader(trail)` draws an inline back chevron, the current title and optional meta; never a framed Back button. Import verified in runtime 44. |
| `TypeLabel` | Text in a type role, for example `TypeLabel("Healthy", role="body")`. |
| Section action button | A quiet `Gtk.Button` on a section heading's right edge (`View all`, `See all`) or a plain `Gtk.Button` below a bounded list (`Show N more`). LumaUI has no dedicated Show more part. |
| `ScrollView` | LumaUI's scrolled window. It applies a fade mask on scroll, which is relevant to scroll-cost work. |
| `ModeSwitch` | A small mode picker, verified present in runtime 44. |
| About dialog | A LumaUI modal card, not `Adw.AboutDialog`. `LayerHost.present_modal()` shows a `Card` with a quiet `IconOnlyButton` close and a secondary `Button` version, as a centred card or a bottom drawer at phone width. Juno opens it with the `juno.about` command. |
| Help place | The last place, pinned with Sources at the foot of the sidebar above the search. It renders the bullet points from `HELP_TOPICS` in `juno/guide.py` as cards, with field names in the kit's `mono` face. It has no selectable items or filter picker, and suppresses the Refresh toast while open. |
| Keyboard Shortcuts dialog | The LumaUI modal card opened by `juno.shortcuts` (F1). `shortcut_rows()` walks the live `CommandRegistry`, so its rows cannot drift from the registered commands. A `title-1` heading shares the header row with the close button; each command is one row with keycaps at the end, not a fact table. |

### 2.2 Verified boundary

Parts listed as verified present in runtime 44 in `PLAN.md`: `AppWindow`, `Island`, `NavigationSidebar`, `SidebarFoot`, `SidebarToggle`, `ToastHost`, `ActionCenter`, `BarAction`, `BarChip`, `DetailsPane`, `Inset`, `Card`, `TwoColumnInset`, `ProgressLine`, `TypeLabel`, `CountBadge`, `StatusPill`, `EmptyState`, `ListEmptyState`, `ModeSwitch`, `Disclosure`, `PageHeader`, `NavigationTrailBar` (imports checked on 2026-11-23; visual parity not checked).

Parts Juno uses locally but not explicitly on that verified list: `ScrollView`, `Selection`, `PanelRow`, `panel_list`. They work with the source-tree kit. Confirm them under runtime 44 during milestone 8.

Verified absent or unusable in runtime 44: `Sparkline`, `NavigationList`, `DetailsPane(raised=)`, `BarChip(detail=)`.

Present in the newer source tree or online guide but **not verified** in runtime 44: `CornerPill`, `TitleIsland`, `ListFirst`, `EdgeFadeScroller`, `Column` and `TableHeader`. Do not import these for Juno until checked with:

```sh
flatpak run --command=python3 org.projectluma.Platform//44
```

### 2.3 Type roles

Use a role, never a literal font size. In the current kit the roles are roughly:

| Role | Use |
| --- | --- |
| `display`, `hero`, `title-1` | Large headings and numbers. |
| `title-2` | Section headings. |
| `body` | Normal text and log messages. |
| `caption`, `label` | Secondary text, units and field names. |
| `numeric` | Tabular figures, for large counts. |
| `row-title`, `row-subtitle`, `card-title`, `page-title` | Structural row and page text. |

## 3. systemd and unit state

| Term | Meaning |
| --- | --- |
| systemd | The init system and service manager that supplies most of Juno's facts. |
| manager | The systemd instance: system manager or user manager (`--user`). |
| unit | A managed object such as a service, target, socket, timer, mount, scope or slice. |
| `active_state` | What a unit is doing now: `active`, `inactive`, `failed`, `activating`, and so on. Shown in the State matrix. |
| `load_state` | Whether the unit file could be loaded, for example `loaded`, `masked` or `not-found`. |
| enablement | Whether a unit starts at boot: `enabled`, `disabled`, `masked`, `static` or `generated`. Read from `list-unit-files` and cached. |
| `failing` | Juno's test: `active_state == "failed"` or a nonzero `StatusErrno`. |
| `restarting` | Juno's test: `NRestarts > 0` or the flapping flag. |
| flapping | A unit with at least three restarts or at least three state changes in the last hour (`juno/collector.py:208`). |
| `NRestarts` | A systemd-report metric counting unit restarts. Feeds Health and the flapping tracker. |
| `StatusErrno` | A per-unit errno metric. Nonzero means the unit is failing. |
| `SystemState` | The manager's overall state. Outside `running`, `ok`, empty and `starting` it alone produces "Needs a look", not "Degraded"; `starting` suppresses "Needs a look", including restarts and a low error rate. |
| `UnitsByStateTotal` | Counts of units per state, used for the State matrix and Health. |
| `JobsQueued`, `ReloadCount` | Manager metrics shown as Health signals: queued jobs and manager reloads. |
| `ActiveTimestamp` | When a unit entered a state (`event=enter`). A CLOCK_REALTIME value, used for active-since and app start; a clock step can corrupt it. |
| `FinishTimestamp.Monotonic` | CLOCK_MONOTONIC microseconds from kernel start to userspace boot completion. The step-safe proxy for time to graphical. |
| `InactiveExitTimestamp` | When a unit started, before it became active. A CLOCK_REALTIME value, used as the start of a unit's activation span. |
| boot window | Kernel start to graphical finish. A slow unit must enter active inside it, and no window means no ranking (`juno/model.py`). |
| activation span | Seconds from boot start, or a unit's own `InactiveExitTimestamp` when later, to its `ActiveTimestamp` enter stamp. The Boot performance ranking key. |
| latest unit transitions | Units whose `InactiveExitTimestamp` is after graphical finish. They never affect boot duration, so they have their own section. |
| clock step guard | Rejects boot timestamps outside the window derived from snapshot time and uptime, and drops stale unit activation times when no monotonic source is available. |
| cgroup | A control group directory under `/sys/fs/cgroup`. Juno reads its counter files for resource rows. |
| `cgroup.procs` | The file listing process IDs in a cgroup. Its length becomes the task count. |
| slice | The cgroup grouping object that keeps `user@1000.service` from hiding everything in a leaderboard. |
| scope | A systemd unit type for transient processes. Juno also uses "scope" for the system or user manager namespace of a unit. |
| `app-flatpak-<id>-<pid>.scope` | The per-launch scope of a Flatpak app. The PID suffix changes every launch, so app scopes churn. |
| `systemctl list-units` | Command for live unit state. Runs on every poll. |
| `systemctl list-unit-files` | Command for enablement. Cached as a slow provider because systemctl has no single command for both reads. |

## 4. systemd-report

`systemd-report` is an experimental systemd command that gathers static system facts and runtime metrics from local providers into one timestamped JSON report. It is available in systemd 260 and newer; `generate` was added in 261. This host has systemd 261.2 and the binary at `/usr/lib/systemd/systemd-report`, which is not on `PATH`. Juno finds it through `default_report_binary()`. Local runs use live report data when sources are reachable; the fixture appears only through `JUNO_FIXTURE` or `JUNO_NO_REFRESH=1`.

| Term | Meaning |
| --- | --- |
| `systemd-report generate --json=short` | The command Juno runs to get one compact JSON report. `--user` asks the user manager instead of the system manager (`juno/sources.py:243`). |
| `metrics`, `describe`, `list-sources`, `upload` | Other subcommands. Juno uses only `generate`. |
| field | A label inside a report, such as `type=`, `event=` or `state=`. Fields are labels, not table columns. |
| family | A named group of metrics. One metrics table serves all families; there are about 65 of them. |
| `MetricView` | Juno's index over the report, built once per collect (`juno/collector.py:27`). |
| Basic metrics | The static identity facts: host, OS, kernel, CPU, memory, hardware, virtualization. |
| binary resolution | `default_report_binary()` tries `PATH`, then `/usr/lib/systemd/systemd-report` and `/usr/libexec/systemd/systemd-report` (`juno/sources.py:132`). On this host it resolves to `/usr/lib/systemd/systemd-report`. |

## 5. Journal and logs

| Term | Meaning |
| --- | --- |
| journal | systemd's structured log store. A journal record is more than a line of text; it has named fields. |
| `journalctl` | The command used to read the journal. |
| `MESSAGE` | The human-readable message field. |
| `SYSLOG_IDENTIFIER` / identifier | The program tag that emitted the line. Juno stores it as `identifier`. |
| `_SYSTEMD_UNIT` | The system unit that emitted the line. |
| `_SYSTEMD_USER_UNIT` / `USER_UNIT` | The user unit. Juno matches it explicitly because plain `-u` misses user units. |
| `_BOOT_ID` | The boot a record belongs to. Cursors and cumulative counters are scoped to it. |
| `__CURSOR` | An opaque, portable marker for one journal position. Juno validates it before use and drops it on boot change. |
| `__REALTIME_TIMESTAMP` | Wall-clock time in microseconds since the epoch. |
| priority | Syslog severity from 0 (emergency) to 7 (debug). Priority 3 or lower counts as an error in Juno. |
| `MESSAGE_ID` | A stable identifier for a message type when the emitter supplies one. Juno's primary grouping key; without it, grouping falls back to the template text and says so in details. |
| field allow-list | The explicit `JOURNAL_FIELDS` list passed with `--output-fields=`. It bounds how much the journal returns. The `__` metadata fields (cursor, seqnum pair, timestamps) and `_BOOT_ID` ride along on every read whether listed or not, which is why they appear on records the list does not name. |
| field predicate | One structured search term: a field, a match type (`contains` or `exact`) and a value. Predicates live in the composed `Query` as a hashable tuple (`juno/model.py`). |
| case-sensitive hint | An uppercase letter anywhere in a predicate value. Free text stays case-insensitive; an uppercase letter is the only way to ask for a case-sensitive field match. |
| pushdown | Emitting a `journalctl` field argument for a case-sensitive exact predicate. Contains and case-insensitive exact matches stay in the local filter over captured fields. |
| journal tail | A bounded recent read using `-n` plus a byte budget. Juno samples the tail instead of reading a whole boot. |
| `--after-cursor` | Reads only entries newer than a stored cursor. This is how an incremental refresh avoids rereading history. |
| log file provider | `log_files()` reads windowed tails of `*.log` files. It is the fallback log source, read only when the journal is unreadable or when `JUNO_USE_JOURNAL=0` asks for it. |
| journal provider | `journal()` reads the journal, the primary log source: one time-ordered stream across every unit and session. `JUNO_USE_JOURNAL=0` turns it off. |
| log entry | One parsed record with time, unit, priority, message, identifier, cursor, boot ID and captured fields. |
| traceback block | A contiguous journal run that carries `Traceback (most recent call last):`. `group_tracebacks()` joins it into one log entry: the header keeps the time and the newest line keeps the cursor (`juno/model.py`). |
| template | A message with variable parts such as IDs, numbers and URLs collapsed into a stable shape. |
| pattern | A group of entries with the same unit and template. Shown as one row with a count instead of many lines. |
| sample | One representative message kept for a pattern. It is not the whole group. |
| first seen / last seen | The earliest and latest timestamps of entries in a pattern group. |
| error ratio | A pattern's error count divided by its occurrence count. |
| event highlight | A labelled timeline entry for a meaningful event such as unit start or fail, session open, Wi-Fi, DNS, NTP, OOM or AVC denial. |
| event group | Event highlights with the same kind, label, unit and detail template, folded into one row with a count, an interval and the first and last time. The Events place shows groups, newest first. |
| severity | The three words an event group shows: `fail`, `warn` or `info`. It comes from the record's journal priority; a label that names a failure stays `fail` even when the emitter logged it lower. |
| timeline | The newest-first list of event highlights. The Events place folds it into event groups; Logs Timeline shows the raw entries instead. |
| read window | One bounded log read: `limit`, `max_bytes`, `since`, `until`, `boot_id` (`juno/model.py:36`). |
| retention | The maximum number of entries kept in memory, currently 8000. |
| sampled | A status flag meaning a read hit its row or byte budget. A labelled sample is honest; an unlabelled one is not. |
| classification method | How a security, hardware or origin label was decided: `field` from captured journal fields or `heuristic` from message text. Shown in entry details. |
| hardware group | One device identifier in the Hardware place: its resolved name, event count, error count, first and last seen, method and bounded occurrences, all folded from one boot. |
| hardware section | The Hardware place groups hardware groups by type, one section per type. A WiFi driver and its `wl*` interface (iwlwifi and wlp3s0) share the WiFi section and list their records together. |
| hardware type | The class a device name maps to (`hardware_class()`): a WiFi driver or `wl*` interface is `wifi`, `enp*`/`eth*` is `ethernet`, `snd_hda` is `audio`, `i915`/`drm`/`amdgpu` is `display`, `nvme` is `storage`, and the remaining bus or subsystem tokens map to USB, Bluetooth, ACPI, Thermal, Firmware, Thunderbolt or PCIe. |
| hardware scope | What a device table covers: `boot` for the selected boot's journal or `window` when the boot read failed and only the bounded log window was available. It carries the record count, span, sampled flag and how many times were rebuilt from the boot clock. |
| boot scan | The `journalctl --boot=<id>` read behind the Hardware place (`Sources.journal_boot()`). The first read of a boot is a full scan bounded by `BOOT_SCAN_LIMIT` and `BOOT_SCAN_MAX_BYTES`; later reads follow their cursor. |
| device resolver | Kernel records only: the first word-bounded device token or interface name in the message. A process whose identifier or _COMM is exactly a device token is also accepted as a `field` match. Daemon chatter from bluetoothd, pkexec or gsd-usb-protection is not a hardware event. |
| device token | Known driver or bus tokens: iwlwifi, amdgpu, i915, xe, nvme, usb, bluetooth, snd_hda, thunderbolt, acpi, thermal, pcieport and interface names like wlan0, wlp*, enp*, eth*. A token must stand alone: letters or digits on either side reject it, so `pkexec`, `fixed` and `0xe0000000` are not devices, while `snd_hda_intel` and `thermal_zone0` still match. |
| device alias | An interface rename learned from a kernel line such as `enp0s25: renamed from eth0`, applied so the old and new names fold into one hardware group. |
| clock-stepped record | A boot record whose recorded realtime came from the clock before NTP set it. `corrected_boot_times()` places it from its monotonic stamp and the boot's synced anchor. |

## 6. Juno's own concepts

### 6.1 Structure

| Term | Meaning |
| --- | --- |
| place | A top-level destination: Overview, Logs Timeline, Events, Logs Analysis, Hardware, Units, Apps, Sources or Help. One place, one page, one island. Sources and Help are the two bottom places pinned above the search field. |
| section | A titled card inside a place, for example "Inventory" or "Boot performance". |
| page | The Python object that renders one place and builds its detail-page content. |
| detail page | The one in-island view for an item's facts, opened on `window.trail` from a row on every tier. It carries a subject (`kind`, `key`) and a `PageHeader` with Back and the item's actions. `Page.detail_title()` may override the header title; a log entry names its unit there and puts the time and level in the subtitle. |
| island | The one scrollable content surface of a place. |
| details pane | The retired side pane that once showed facts on desktop widths. Read `detail page` for current behaviour. |
| action center | The contextual bar at the foot of the island. |
| sidebar foot | Search, filters and Refresh for the current place. |
| item | A selectable thing with a kind, key, title, subtitle, meta and status (`juno/widgets.py:26`). Activating its row opens a detail page with this item as subject; the row keeps no persistent selection. |
| `select_list` | The helper that builds a reused `Gtk.ListBox` inside an `Inset` well. |
| `facts` | The fact strip used in detail pages and cards: one narrow name column sized to the strip's longest name, and values that take the remaining width; stacks name over value when narrow (`juno/widgets.py:274`). |
| registered field | A captured journal field the detail page presents under its own name, such as PID, Sequence Number and Sequence Number ID, instead of the raw key. The captured-fields card does not repeat a registered field (`juno/pages/log_timeline.py`). |
| leader | One leaderboard row: label, proportional track and formatted value (`juno/widgets.py:113`). |
| query / filter | The composed filter: free text, the per-place filter key, range, boot and field predicates. One frozen object is read by the collector, the derived views and every page. |
| "search by field" | A field predicate in the composed `Query`, chosen in the sidebar foot's options popover and named in the active-predicate caption. |
| render key | The tuple of place, query, tier, active subpage and detail subject. With `visible_equal()` it lets Juno skip a render when nothing visible changed. |

### 6.2 Data pipeline

| Term | Meaning |
| --- | --- |
| source | One provider of raw data: systemd-report, journalctl, log files, systemctl, cgroupfs, flatpak list, network commands (nmcli, resolvectl, tailscale, timedatectl). |
| `SourceStatus` | The honest report for one provider: `ok`, `mode`, `detail`, `count`, `sampled`, `cached` and sample age. |
| mode | `live` when all sources work, `partial` when some fail, `cached` when the last-good snapshot is shown, `demo` only through an explicit dev hook, `unavailable` when no data was ever saved. |
| slow provider | A provider whose data rarely changes, such as installed apps and unit enablement. Reused for 180 seconds. |
| cache hit | A reused last-good result with a truthful sample age. It is never presented as fresh. |
| last-good snapshot | The most recent snapshot with at least one usable source, saved unredacted in Juno's XDG cache folder and read back at startup or on a failed refresh. |
| cached snapshot | A last-good snapshot shown when no source can be read now. Its source statuses carry `cached` and the sample age from the saved read. |
| snapshot | The single object the UI reads, assembled by the collector from all sources. |
| collector | The layer that calls sources and merges their results into a snapshot. |
| model | Pure dataclasses for snapshots, units, logs, patterns, apps and resources. |
| derive | Pure functions that turn log entries into patterns, timeline, connectivity and security views. |
| fold | Incremental derivation: add new entries and subtract evicted ones instead of rebuilding the view. |
| reconcile | Update rows in place by identity: reuse, append, remove, reorder. Avoids rebuilding widgets on every refresh. |
| generation guard | A token on each refresh so a stale result cannot overwrite a newer one, and no callback fires after close. |
| poll | The timer-driven refresh. It is suspended while unmapped or paused. |
| fixture | `data/fixtures/snapshot.json`, loaded only through `JUNO_FIXTURE` or `JUNO_NO_REFRESH=1` so every panel is populated for a capture. |
| cap | A hard limit on displayed rows or retained records. A cap should be reported, for example "showing 24 of 900". |
| budget | A limit on work or bytes per refresh, such as the default 500 kB parsed-log budget. |
| truncation | Shortening text by character count. Juno is moving away from this toward ellipsize by available width. |
| ellipsize | Let Pango shorten text to the width actually allocated, with the full value in a tooltip. |
| redaction | Removal of identifiers, keys and URLs before export. Values may be visible in the UI and still be redacted from a file. |
| honest gap | An unavailable source shown as unavailable, not filled with invented zeros. |

## 7. Everyday words to precise words

| If you say | I will understand |
| --- | --- |
| "the box" or "the tile" | A `Card` or an `Inset` well, depending on whether it is raised or recessed. |
| "the list" | A `select_list` ListBox inside an `Inset(padding="list")` well. |
| "big numbers" | A type role such as `numeric` or `title-1`, not a CSS font size. |
| "dropdown" | A `BarAction` panel built with `panel_list`, or `ModeSwitch` for a few presets. |
| "page with a back button" | The `NavigationTrail` detail page in the island, with `PageHeader` and the kit's Back. It is used on every tier. |
| "the thing at the bottom of the sidebar" | `SidebarFoot`. |
| "the top right pill" | `CornerPill`, which is not verified in runtime 44 here. |
| "the bar" | `ActionCenter`, not a toolbar we draw ourselves. |
| "the side panel" | `DetailsPane`, now retired. The current equivalent is the detail page. |
| "health is wrong" | A specific Health level and one of its triggers: failed units, errno units, error rate, restarts or `SystemState`. |
| "services" | systemd units, grouped by `active_state`, `load_state` and enablement. |
| "app" | An `AppFootprint`, seeded from `flatpak list` and joined to `app-flatpak-*` scopes. |
| "repeated logs" | A pattern: entries grouped by unit and template. |
| "raw logs" | Log entries in the journal or log-file provider, including members of repeated patterns. |
| "time filter" | A `ReadWindow` range with `since` and `until`, shown as a range preset control. |
| "it is slow" | A scroll-cost or refresh-cost symptom that needs a measured before and after. |
| "it says 120 records" | A `SourceStatus.detail` count with the wrong noun for flatpak apps. |
| "mobile" | The `phone` tier, under 560 px. |

## 8. Starter phrases

Use these shapes when you ask for a change. They remove most ambiguity.

- **Place and section first.** "Units, Inventory: group rows into Active, Not active and Disabled."
- **Name the part or field.** "Use a `TypeLabel` with role `numeric`" or "base Health on `error_log_rate`".
- **Separate symptom from theory.** "I observed X; I suspect Y. Diagnose before changing."
- **Give the constraint.** "Stay inside runtime-44-verified parts" or "keep polling suspended while unmapped".
- **Ask for a thin slice.** "Do data, UI, tests and one screenshot pass in the same commit."
- **Ask for honesty.** "Report what you measured, what you did not measure, and the exact command."
- **Teach me while you work.** "When you use a new term, tell me which glossary entry it matches."
- **Flag a missing part.** "If LumaUI lacks the part, say so and compose existing parts. Do not ship a look-alike."

Examples:

> Overview, Health: show the reason for "Degraded". Use the existing trigger fields, add a test for each trigger, and check 360 px and 1280 px.

> Logs, Logs Timeline: add a range preset. The range must become a `ReadWindow` and appear in the render key so the heading updates.

> Apps, Installed Flatpak apps: make it a `Disclosure`, closed by default. Keep Active apps and Opened during this boot always visible.

## 9. References

- Luma build guide: <https://simplyluma.com/agents/build-an-app.md>
- LumaUI components: <https://simplyluma.com/agents/components.md>
- `PLAN.md` section 1 for the runtime rule and section 8 for the criticism plan.
- `PLAN.md` sections 9 to 18 for the imported backlog and the work-item vocabulary used in commits.
- `docs/decisions.md` for settled decisions, current behaviour and the dev loop.
- `systemd-report(1)`: <https://freedesktop.org/software/systemd/man/latest/systemd-report.html>
- `journalctl(1)` and `systemd.journal-fields(7)`: <https://www.freedesktop.org/software/systemd/man/latest/journalctl.html>
### Boot analysis (systemd-analyze enrichments)

| Term | Meaning | Defined in |
| --- | --- | --- |
| boot phases | Firmware, loader, kernel, initrd, userspace durations derived from monotonic timestamps (FirmwareTimestampMonotonic etc from systemctl show + FinishTimestampMonotonic fallback). boot_phases property orders them. | juno/model.py BootInfo |
| blame / longest to init | Units ordered by activation duration from systemd-analyze blame, includes devices/mounts that slowest_units filters out. Stored as list[tuple[name, secs]] top 40, cached per boot_id via _slow. | juno/sources.py systemd_analyze |
| critical-chain | Time-critical dependency tree to graphical.target (system) or default.target (user), explaining why boot was slow. Parsed as list[dict unit/at/plus/depth] top 40. | juno/sources.py systemd_analyze |
| boot timestamps provider | systemctl show --property=FirmwareTimestampMonotonic etc, cached per boot_id as boot-timestamps:{boot_id} | juno/sources.py |
| systemd boot analysis provider | Batched sh call: systemd-analyze blame; echo marker; critical-chain graphical.target; --user blame; --user critical-chain default.target, fallback to 4 separate calls. Cached per boot_id. | juno/sources.py |
| security exposure | systemd-analyze security --no-pager scores 0.1-9.9 with label SAFE/OK/MEDIUM/EXPOSED/UNSAFE per unit. Cached per boot_id. | juno/model.py Unit, juno/sources.py systemd_security, juno/pages/units.py |
| user blame | Units from systemd-analyze --user blame ordered by activation duration, e.g. 28.988s brew-preinstall.service. Collected alongside system blame in one batched sh call, cached per boot_id. | juno/model.py BootInfo.user_blame |
| user critical-chain | Time-critical dependency tree for default.target in the user manager, explaining why the user session was slow. Parsed like system chain. | juno/model.py BootInfo.user_critical_chain |
| journal boot disk cache | Per-boot persisted file journal-boot-<boot_id>.json under XDG cache directory. Each boot\'s journal_boot scan is serialized (t, unit, priority, message, boot_id, cursor, fields, monotonic) and reused on startup, avoiding a full 100k line scan. TTL 7 days, capped to 16 files, GC on save. Biggest wall-time win for Hardware grouping. | juno/snapshot_cache.py |
| boot analysis page | Drill-down from Overview Boot performance via View analysis button (NavigationTrail pattern). Shows phases bar, Longest to init leader rows, Critical path timeline (gutter dot warn when +duration >1s), User session blame/chain, Slowest activation reference. | juno/pages/overview.py |


