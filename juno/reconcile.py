"""Pure, identity-based plan for reconciling selectable rows.

No GTK here: the window uses the plan to decide which rows to keep, create or
remove, and the tests can check that decision without a display.
"""
from __future__ import annotations

from typing import Iterable, NamedTuple, Protocol


class Identified(Protocol):
    kind: str
    key: str


class RowIdentity(NamedTuple):
    kind: str
    key: str


def identity(item: Identified) -> RowIdentity:
    return RowIdentity(item.kind, item.key)


def reconcile_plan(existing: Iterable[Identified], new: Iterable[Identified]
                   ) -> tuple[list[Identified], list[Identified], list[RowIdentity]]:
    """Items that can reuse a row, items that are new, rows that must go."""
    have = {identity(item) for item in existing}
    wanted = {identity(item) for item in new}
    reused: list[Identified] = []
    added: list[Identified] = []
    seen: set[RowIdentity] = set()
    for item in new:
        ident = identity(item)
        if ident in seen:
            continue
        seen.add(ident)
        (reused if ident in have else added).append(item)
    return reused, added, [ident for ident in have if ident not in wanted]
