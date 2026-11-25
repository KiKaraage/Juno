"""Clipboard writes must use the introspectable Gdk API, not set_text()."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from juno.clipboard import write_text  # noqa: E402


class FakeClipboard:
    def __init__(self):
        self.written = []

    def set(self, value):
        self.written.append(value.get_string())


class FakeDisplay:
    def __init__(self, clipboard):
        self._clipboard = clipboard

    def get_clipboard(self):
        return self._clipboard


class ClipboardTests(unittest.TestCase):
    def test_write_text_sets_a_string_gvalue(self):
        clipboard = FakeClipboard()
        self.assertTrue(write_text("Health: Degraded", display=FakeDisplay(clipboard)))
        self.assertEqual(clipboard.written, ["Health: Degraded"])

    def test_write_text_without_a_display_is_a_no_op(self):
        with patch("juno.clipboard.Gdk.Display.get_default", return_value=None):
            self.assertFalse(write_text("ignored"))
