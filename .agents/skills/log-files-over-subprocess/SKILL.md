---
name: log-files-over-subprocess
description: Prefer bounded reads of .log files over shelling out to journalctl for host log data, with honest per-provider status and an explicit fallback. Use when adding a log source, replacing journalctl calls, or designing host-data providers.
---

# Read log files first, keep the command as an honest fallback

**Trigger:** An app shells out to `journalctl`/`systemctl` for log data and you need file-based sources, or you are designing a new host log provider.

## Lesson

- Make a **file provider** the default: glob `*.log` in configurable roots, read a **bounded tail per file** (e.g. last 300 lines), and parse common formats (ISO-8601 with optional zone, classic syslog with `tag[pid]:`). Skip unrecognised lines instead of failing the file.
- Return a `SourceResult` with its own honest `SourceStatus`: `ok` only when entries were parsed, count and detail ("300 records from 1 files; 1 unreadable"). Unreadable roots are reported, never replaced with invented zeros.
- Keep the subprocess source as a **fallback** used only when no files were readable, plus an explicit env override. Only include a provider's status in the snapshot if that provider was actually attempted, so "no roots configured" doesn't make the snapshot partial.
- Inject roots and a command runner so tests use temp directories and fake commands. Test the parsers as pure functions.

## Why

Reading files avoids per-refresh process overhead and works in sandboxes where the command isn't available; keeping the fallback preserves live data on journal-only hosts. Honest per-source statuses let the UI show *why* something is empty.

## Verify

Point the provider at a temp dir with one ISO line, one syslog line, one junk line and one unreadable file; assert counts, priorities, timestamps and the status detail. Then confirm the collector skips the fallback when files answered, and uses it when they didn't.
