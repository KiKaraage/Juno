"""No-change refreshes reuse every row; appends create only the new row."""
from __future__ import annotations

import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.reconcile import RowIdentity, reconcile_plan  # noqa: E402


@dataclass(frozen=True)
class Row:
    kind: str
    key: str
    value: str = ""


class ReconcileTests(unittest.TestCase):
    def test_no_change_reuses_every_row(self):
        before = [Row("unit", "a"), Row("unit", "b")]
        reused, added, removed = reconcile_plan(before, list(before))
        self.assertEqual(len(reused), 2)
        self.assertEqual(added, [])
        self.assertEqual(removed, [])

    def test_append_creates_only_the_new_row(self):
        before = [Row("unit", "a"), Row("unit", "b")]
        after = before + [Row("unit", "c")]
        reused, added, removed = reconcile_plan(before, after)
        self.assertEqual([r.key for r in reused], ["a", "b"])
        self.assertEqual([r.key for r in added], ["c"])
        self.assertEqual(removed, [])

    def test_vanished_rows_are_removed(self):
        before = [Row("unit", "a"), Row("unit", "b")]
        after = [Row("unit", "b")]
        reused, added, removed = reconcile_plan(before, after)
        self.assertEqual([r.key for r in reused], ["b"])
        self.assertEqual(added, [])
        self.assertEqual(removed, [RowIdentity("unit", "a")])

    def test_identity_includes_kind(self):
        reused, added, removed = reconcile_plan([Row("unit", "x")],
                                                [Row("app", "x")])
        self.assertEqual(reused, [])
        self.assertEqual([r.key for r in added], ["x"])
        self.assertEqual(removed, [RowIdentity("unit", "x")])

    def test_changed_value_still_reuses_the_row(self):
        reused, added, removed = reconcile_plan(
            [Row("unit", "a", "1")], [Row("unit", "a", "2")])
        self.assertEqual(reused, [Row("unit", "a", "2")])
        self.assertEqual(added, [])
        self.assertEqual(removed, [])


if __name__ == "__main__":
    unittest.main()
