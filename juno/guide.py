"""Pure help content and shortcut wording for Juno's Help place and dialog."""
from __future__ import annotations


def shortcut_text(shortcut) -> str:
    """Render one registered shortcut tuple as keycaps joined by plus signs."""
    if isinstance(shortcut, str):
        shortcut = (shortcut,)
    return " + ".join(str(part) for part in shortcut if str(part).strip())


def _collect(command, rows: list[tuple[str, str]]) -> None:
    if command.shortcut:
        rows.append((command.label, shortcut_text(command.shortcut)))
    for child in command.children:
        if child.visible():
            _collect(child, rows)


def shortcut_rows(registry) -> tuple[tuple[str, str], ...]:
    """Every registered shortcut, in registry order, from the live registry."""
    rows: list[tuple[str, str]] = []
    for group in registry.visible_groups():
        for command in group.commands:
            _collect(command, rows)
    return tuple(rows)


HELP_TOPICS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Journal records", (
        "A journal record is a structured entry with named fields, not a line of plain text. Juno reads the journal first through `journalctl`, because it is one time-ordered stream across every unit and session; it falls back to bounded tails of log files only when the journal is unreadable.",
        "One read window has a row limit, a byte budget and a time range. A read that hits its budget is labelled sampled, so a busy host gives an honest slice instead of a whole boot.",
        "A `__CURSOR` marks one position in the journal. Juno validates it, scopes it to a boot ID and drops it when the boot changes, so an incremental read never reuses a stale position.",
        "Repeated messages form a pattern grouped by `MESSAGE_ID` when the emitter supplies one, otherwise by the message template. One row shows a count, the span it covers and a representative sample.",
        "Logs Analysis groups patterns under the unit that emitted them, so the loudest source is named first and every row says where it came from. Message patterns and every noisy unit are shown; the section captions wrap and the page header subtitle stays on one line with an ellipsis when space is tight.",
        "An event is a labelled moment such as a unit start, a session or a network change. Repeated events fold into one row with a count and an interval, newest first, and severity comes from the record's priority. Events counts folded groups in the sidebar, while Logs Analysis carries no sidebar count.",
        "A record at priority 3 or lower counts as an error. That count feeds the pattern error ratio and Health's recent error rate.",
        "Juno keeps at most 8000 records in memory. A capped view shows a centred `Show N more` button, not a `Showing N of M` line. Occurrence tables in pattern and event details list Time and Message, with Message taking multiple lines instead of one truncated line, and widen with the same centred button.",
        "Selecting a row opens a detail page on the `NavigationTrail` only. It does not set a search predicate and does not drop a chip into the bottom action bar. Use View entries in the detail header to drill down, which then sets a `template` or `message_id` predicate and shows a filter chip that can be cleared.",
    )),
    ("Field names", (
        "Captured journal fields appear in entry details and in export.",
        "Juno reads `MESSAGE`, `PRIORITY`, `_PID`, `_COMM`, `_SYSTEMD_UNIT`, `_SYSTEMD_USER_UNIT`, `USER_UNIT`, `SYSLOG_IDENTIFIER`, `MESSAGE_ID`, `_BOOT_ID`, `__CURSOR`, `__REALTIME_TIMESTAMP`, `_SOURCE_REALTIME_TIMESTAMP`, `CODE_FUNC` and `SELINUX_CONTEXT`.",
        "Pattern groups use `unit`, `template` and `message_id`; drill-down uses `unit` and `identifier`. Logs Analysis also records the emitting unit in each pattern row's caption and its rate line.",
        "A record without a captured field is never guessed from message text.",
    )),
    ("Systemd report", (
        "Juno reads static host facts, unit state, resource counters and boot timing from `systemd-report`, a systemd command that gathers local providers into one timestamped JSON report.",
        "The command is `systemd-report generate --json=short`. Juno also runs it with `--user` for the user manager, and `default_report_binary()` finds the binary at `/usr/lib/systemd/systemd-report` on this host because it is not on `PATH`.",
        "The tool is available in systemd 260 and newer, while `generate` was added in systemd 261. An older host leaves the report source unavailable rather than filled with invented values.",
        "One report has a `metrics` array, and `describe`, `list-sources` and `upload` are other subcommands. Juno uses only `generate`, and a `MetricView` indexes the metrics once per collect.",
        "A field such as `event=`, `state=` or `type=` is a label inside a metric, not a table column. A family groups metrics, and a report has about 65 families.",
        "Boot start comes from the earliest journal stamp and graphical finish from the manager's `ActiveTimestamp` field with `event=enter`. The step-safe duration uses the `FinishTimestamp.Monotonic` metric in microseconds when the host exports it.",
        "`ActiveTimestamp` is a wall-clock value that an NTP step can corrupt. Juno flags stamps outside the boot window and hides a wall-clock duration when no monotonic source exists.",
        "A slow unit is ranked by its activation span: from boot start or its own `InactiveExitTimestamp`, whichever is later, to the `ActiveTimestamp` enter stamp. Only units that entered active before graphical finish can be slow, so a service started later appears under `Latest unit transitions` instead.",
        "The Flatpak cannot run `systemd-report` inside the sandbox, so the host helper supplies the report. Without the helper the mode is partial, or cached when the last saved snapshot is shown, instead of fabricated zeros.",
    )),
    ("Ranges and boots", (
        "Range presets are All records, Past 15 minutes, Past hour, Today, Yesterday, Last three days and Selected boot.",
        "A preset is resolved into fixed bounds when you choose it, then combined with the search text and filter.",
        "The Boot menu lists boots found in the current read window, newest first.",
        "Selecting one scopes records to that boot and resets counter deltas; Unscoped, all boots removes the scope.",
        "Records without a boot ID are never assumed to belong to the current boot.",
    )),
    ("Permissions", (
        "Juno asks for one session-bus name, `io.github.kikaraage.JunoHost1`, so a small unprivileged helper can read the journal, systemd state and cgroup counters on the host. It has no system bus and no blanket host filesystem grant, and declares no portals.",
        "If the helper is not installed or a provider is blocked, Sources shows that provider as unavailable and the snapshot is partial, or cached when a last saved snapshot exists, instead of invented zeros. With no saved snapshot the mode is unavailable.",
    )),
    ("Search", (
        "The search field in the sidebar foot is free text. It matches case-insensitively as a substring of a record's message, unit and identifier.",
        "There is no `field:value` syntax; field narrowing comes from the filter menu and from drill-down actions such as View entries and Show logs. Opening a detail does not narrow the list and leaves the action bar without a Pattern chip; View entries is the explicit drill-down that adds the chip.",
        "Clear the field to show every record in the active range. Clear Predicates via the chip's dismiss removes any active drill-down without changing range, boot or search text.",
    )),
    ("Apps", (
        "The Apps place lists installed Flatpaks, desktop entries and live scopes. Active apps shows running apps with a bar of current memory versus total system memory, plus an icon from the theme or the Icon path.",
        "Opened during this boot lists app scopes that started inside the current boot window, with start time and session duration inside an Inset well with increased row padding.",
        "Logs from apps in this boot groups journal records by app scope or app ID, showing up to 5 snippets per app; clicking opens that app's detail page. Rows blend with the well background and highlight on hover via `juno-app-log-row`.",
        "Flatpak apps and Desktop apps are behind closed Disclosure sections. Desktop entries are matched to a running cgroup scope by normalized name, including AppImage suffix stripping and substring containment, so an AppImage with two PIDs counts as one instance, not ambiguous.",
        "An app's detail page shows source, match method, scope, CPU, memory, IO, tasks, start time, session duration and log errors, plus up to 500 matching log records in a time and message table.",
        "App icons use themed names first (Icon=opencode-rune resolves via xdg-data/icons:ro), with an absolute file fallback for custom locations. Store icons under ~/.local/share/icons/hicolor/512x512/apps/ for sandbox visibility.",
    )),
    ("Redaction", (
        "Export writes the full snapshot with redaction on by default; it is best-effort.",
        "Identifiers, on by default, replace hardware and machine IDs: serial, uuid and machine id.",
        "Secrets, on by default, replace Tailscale keys, tokens, passwords, long hex digests and the journal cursor.",
        "URLs, on by default, replace http and https URLs in text.",
        "Boot IDs are kept by default because they help compare a report with logs; turn on Boot ID to redact snapshot, identity and per-boot IDs.",
        "Pattern member keys are internal references and are always removed.",
        "A value can stay visible in Juno and still be absent from the exported file.",
    )),
)
