"""Build stamp generation, fallback and About dialog wiring."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from juno.build_info import (build_commit, build_timestamp, display_version,  # noqa: E402
                             local_build_date)
from write_build_info import UNKNOWN, main  # noqa: E402


def stamp(commit: str, timestamp: str) -> ModuleType:
    module = ModuleType("juno._build_info")
    module.BUILD_COMMIT = commit
    module.BUILD_TIMESTAMP = timestamp
    return module


class BuildInfoTests(unittest.TestCase):
    def test_version_shows_the_build_commit(self):
        with patch.dict(sys.modules, {"juno._build_info": stamp("abc1234", "now")}):
            self.assertEqual(display_version(), "0.1.0 (abc1234)")

    def test_build_date_uses_the_local_timezone(self):
        with patch.dict(sys.modules, {
                "juno._build_info": stamp("abc1234", "2026-11-25T05:56:32Z")}):
            expected = datetime(2026, 11, 25, 5, 56, 32, tzinfo=timezone.utc)
            local = expected.astimezone()
            shown = local_build_date()
        self.assertTrue(shown.startswith(local.strftime("%d %b %Y, %H:%M")))

    def test_missing_stamp_is_honest(self):
        with patch.dict(sys.modules, {"juno._build_info": None}):
            self.assertEqual(build_commit(), UNKNOWN)
            self.assertEqual(build_timestamp(), UNKNOWN)
            self.assertEqual(display_version(), "0.1.0 (unknown)")

    def test_blank_stamp_values_fall_back_to_unknown(self):
        with patch.dict(sys.modules, {"juno._build_info": stamp("", "")}):
            self.assertEqual(build_commit(), UNKNOWN)
            self.assertEqual(build_timestamp(), UNKNOWN)

    def test_generator_writes_a_readable_stamp_without_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(main(root), 0)
            values = {}
            exec((root / "juno/_build_info.py").read_text(), values)
            self.assertEqual(values["BUILD_COMMIT"], UNKNOWN)
            datetime.strptime(values["BUILD_TIMESTAMP"], "%Y-%m-%dT%H:%M:%SZ")

    def test_generator_honours_source_date_epoch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {"SOURCE_DATE_EPOCH": "1767225600"}
            with patch.dict(os.environ, env):
                main(root)
            values = {}
            exec((root / "juno/_build_info.py").read_text(), values)
            self.assertEqual(values["BUILD_TIMESTAMP"], "2026-01-01T00:00:00Z")

    def test_description_matches_the_app_metadata(self):
        about = (ROOT / "juno/about.py").read_text()
        self.assertIn(
            'DESCRIPTION = "An insightful dashboard for your system & app logs"',
            about)
        meta = (ROOT / "data/io.github.kikaraage.Juno.metainfo.xml").read_text()
        self.assertIn(
            "<summary>An insightful dashboard for your system &amp; app logs</summary>",
            meta)
        desktop = (ROOT / "data/io.github.kikaraage.Juno.desktop").read_text()
        self.assertIn("Comment=An insightful dashboard for your system & app logs",
                      desktop)

    def test_generator_prefers_an_explicit_build_timestamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {"JUNO_BUILD_TIMESTAMP": "2026-11-26T03:22:39Z",
                   "SOURCE_DATE_EPOCH": "0"}
            with patch.dict(os.environ, env):
                main(root)
            values = {}
            exec((root / "juno/_build_info.py").read_text(), values)
            self.assertEqual(values["BUILD_TIMESTAMP"], "2026-11-26T03:22:39Z")

    def test_manifest_stamps_before_installing_the_package(self):
        manifest = json.loads(
            (ROOT / "flatpak/io.github.kikaraage.Juno.json").read_text())
        commands = manifest["modules"][0]["build-commands"]
        stamp_at = next(i for i, c in enumerate(commands)
                        if "python3 tools/write_build_info.py" in c)
        install_at = next(i for i, c in enumerate(commands)
                          if "install -m644 juno/*.py" in c)
        self.assertLess(stamp_at, install_at)

    def test_about_is_a_registered_command(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn('Command("juno.about", "About Juno", self._show_about, "info")',
                      shell)
        self.assertIn("from .about import show_about", shell)
        self.assertIn("show_about(self)", shell)
        about = (ROOT / "juno/about.py").read_text()
        self.assertIn("LayerHost.window_host(window).present_modal(", about)
        self.assertIn('IconOnlyButton("x", "Close")', about)
        self.assertIn('Button(display_version(), variant="fill", size="sm")', about)
        self.assertIn("identity.append(_spacer(8))", about)
        self.assertIn('"Built " + local_build_date()', about)
        self.assertEqual(about.count("set_halign(Gtk.Align.CENTER)"), 6)
        self.assertEqual(about.count("label.set_xalign(0.5)"), 2)
        self.assertNotIn("About Juno", about)
        self.assertNotIn("facts(", about)


if __name__ == "__main__":
    unittest.main()
