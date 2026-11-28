---
name: journal-multiline-records
description: Rebuild a multi-line stderr write such as a Python traceback that journald stored as one record per line. Use when a log view shows a stack trace as many rows, or when changing journal parsing, cursors or pattern grouping.
---

# journald stores one record per stderr line

**Trigger:** A traceback or another multi-line write appears as one timeline row per line, or a change touches `journal()` parsing, `group_tracebacks()` or the log cursor.

## Why the rows split

A service writes a traceback to stderr; journald captures the stream and stores each line as its own record. The lines share `_SYSTEMD_UNIT`, `SYSLOG_IDENTIFIER`, `_PID` and `__SEQNUM_ID`, and their `__SEQNUM` values are consecutive. A single write also shares one exact `__REALTIME_TIMESTAMP`, but Python prints a traceback in more than one write, so timestamp equality alone splits it into two blocks. Group by the seqnum run and the content marker instead.

## The grouping rule

`group_tracebacks()` in `juno/model.py`, called at the end of `sources.journal()`:

- Partition records with a `__SEQNUM` into runs of consecutive seqnums from one process (same unit, user unit, identifier, PID and `__SEQNUM_ID`).
- Inside a run, find the first message that starts with `Traceback (most recent call last):`. Join from that header to the end of the run.
- The merged entry keeps the header's `t`, the newest line's `cursor` and `fields`, and writes the joined text into both `message` and `fields["MESSAGE"]`. The newest cursor is what lets the next incremental read skip the block.
- A seqnum gap, a different process or a missing header leaves the records apart. File-sourced records have no seqnum and are never grouped.

## Verify

1. Unit: a fake `journalctl` output of three newest-first rows with seqnums 10, 11, 12 returns one entry whose cursor is `c12` and whose `fields["__SEQNUM"]` is `12`.
2. Live: decode a saved snapshot, run `group_tracebacks()`, and assert the traceback block shrinks by `len(block) - 1` entries and produces exactly one message starting with the header.
3. Read the PNG: the timeline row wraps the whole traceback, and the detail page's `Message` card carries it. The header names the unit, not the message.

## Pitfall

Do not merge a run just because the messages look indented. A chatty process can emit unrelated lines in one seqnum run; require the traceback header, and stop at the run boundary rather than guessing where an exception ends.
