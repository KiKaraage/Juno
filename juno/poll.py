"""Adaptive polling cadence, free of GLib so it can be tested headlessly.

A user action earns a short interval; an unchanged result settles back to the
base interval and repeated unchanged results lengthen it further. Pausing or
unmapping stops the timer entirely; resuming starts with a short interval.
"""
from __future__ import annotations


class PollScheduler:
    def __init__(self, *, base: int = 20, short: int = 5,
                 long: int = 60, idle_after: int = 3) -> None:
        self.base = base
        self.short = short
        self.long = long
        self.idle_after = idle_after
        self.interval = base
        self.paused = False
        self.mapped = False
        self.idle = 0

    @property
    def running(self) -> bool:
        return self.mapped and not self.paused

    def note_activity(self) -> None:
        self.idle = 0
        self.interval = self.short

    def set_mapped(self, value: bool) -> None:
        self.mapped = value
        if value:
            self.note_activity()

    def set_paused(self, value: bool) -> None:
        self.paused = value
        if not value:
            self.note_activity()

    def record(self, changed: bool) -> None:
        if changed:
            self.idle = 0
            self.interval = self.base
        else:
            self.idle += 1
            self.interval = self.long if self.idle >= self.idle_after else self.base
