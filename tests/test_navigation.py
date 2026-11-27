"""Keyboard list movement."""
from __future__ import annotations

import unittest

from juno.navigation import move_index


class NavigationTests(unittest.TestCase):
    def test_no_rows(self):
        self.assertEqual(move_index(-1, 1, 0), -1)

    def test_first_key_from_no_selection(self):
        self.assertEqual(move_index(-1, 1, 3), 0)
        self.assertEqual(move_index(-1, -1, 3), 2)

    def test_moves_one_row_and_clamps(self):
        self.assertEqual(move_index(0, 1, 3), 1)
        self.assertEqual(move_index(2, 1, 3), 2)
        self.assertEqual(move_index(0, -1, 3), 0)


if __name__ == "__main__":
    unittest.main()
