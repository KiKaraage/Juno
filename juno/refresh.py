"""Coalesce refresh requests so at most one collection is in flight.

A request during a running collect bumps the generation and marks the older
result stale; the stale result is discarded when it arrives and exactly one
fresh collect is started. Cancelling bumps the generation again so no pending
callback can be applied after a close, place change or pause.
"""
from __future__ import annotations


class RefreshGate:
    def __init__(self) -> None:
        self.generation = 0
        self.in_flight = False
        self.pending = False
        self.applied = 0
        self.discarded = 0

    def request(self) -> int | None:
        """Return a token to submit now, or None if a collect is running."""
        self.generation += 1
        if self.in_flight:
            self.pending = True
            return None
        self.in_flight = True
        return self.generation

    def is_current(self, token: int) -> bool:
        return token == self.generation

    def resolve(self, token: int) -> tuple[bool, int | None]:
        """A token finished. Return (was_current, token_for_fresh_submit)."""
        current = self.is_current(token)
        self.in_flight = False
        if self.pending:
            self.pending = False
            self.in_flight = True
            self.generation += 1
            return current, self.generation
        return current, None

    def cancel(self) -> None:
        """Make every outstanding result stale, including the one in flight."""
        self.generation += 1
        self.pending = False
        self.in_flight = False
