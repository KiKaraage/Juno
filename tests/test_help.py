"""Static checks for the Help place, bottom sidebar and shortcuts dialog."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


class HelpTests(unittest.TestCase):
    def test_help_is_a_place_below_sources(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn("HelpPage()", shell)
        self.assertLess(shell.index("SourcesPage()"), shell.index("HelpPage()"))
        page = (ROOT / "juno/pages/help.py").read_text()
        self.assertIn('key = "help"', page)
        self.assertIn('title = "Help"', page)
        self.assertIn("HELP_TOPICS", page)
        self.assertIn("filters = ()", page)
        self.assertIn("return []", page)
        self.assertIn("bullet(point)", page)
        self.assertNotIn("Card(child=intro)", page)
        self.assertIn("Short answers about journal records, fields, systemd report, ranges, permissions, search and export in Juno.", page)

    def test_help_bullets_wrap_only_at_spaces(self):
        widgets = (ROOT / "juno/widgets.py").read_text()
        self.assertIn("Pango.attr_allow_breaks_new(False)", widgets)
        self.assertIn("Pango.WrapMode.WORD", widgets)
        self.assertIn("label.label.set_hexpand(True)", widgets)
        self.assertIn("if wrap:\n        label.label.set_hexpand(True)", widgets)

    def test_help_place_has_no_refresh_toast(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn('if self.place != "help" and not lookup and self._refresh_progress is None:', shell)
        self.assertIn('if changed and not lookup and self.place != "help":', shell)

    def test_app_menu_has_shortcuts_but_no_help_command(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertNotIn('Command("juno.help"', shell)
        self.assertIn('Command("juno.shortcuts", "Keyboard Shortcuts"', shell)
        self.assertIn('shortcut=("F1",)', shell)
        self.assertIn("def _show_shortcuts", shell)
        self.assertNotIn("show_help", shell)

    def test_sources_and_help_are_pinned_above_the_search(self):
        shell = (ROOT / "juno/window.py").read_text()
        self.assertIn('BOTTOM_PLACES: frozenset[str] = frozenset({"sources", "help"})', shell)
        self.assertIn("self.sidebar.footer.prepend(self.bottom_list)", shell)
        self.assertIn("self.bottom_list.connect(\"row-activated\", self._place_activated)", shell)
        self.assertIn("if item.key in BOTTOM_PLACES:", shell)
        self.assertIn("self.bottom_list.select_row(row)", shell)
        self.assertLess(shell.index("footer.prepend(self.bottom_list)"),
                        shell.index("append_footer(self.foot)"))
        css = (ROOT / "data/juno.css").read_text()
        self.assertIn("list.juno-sidebar-bottom", css)
        self.assertIn("border-top: 1px solid @luma_line;", css)

    def test_shortcut_dialog_uses_rows_of_keycaps(self):
        source = (ROOT / "juno/shortcuts.py").read_text()
        self.assertIn("Inset(padding=\"list\")", source)
        self.assertIn("juno-shortcut-row", source)
        self.assertIn("juno-shortcut-key", source)
        self.assertIn("IconOnlyButton(\"x\", \"Close\")", source)
        self.assertIn('text("Keyboard Shortcuts", "title-1")', source)
        self.assertIn("header.append(title)", source)
        self.assertNotIn("fact_table", source)
        self.assertNotIn("HELP_TOPICS", source)
        css = (ROOT / "data/juno.css").read_text()
        self.assertIn("box.juno-shortcut-key", css)
        self.assertIn("background: @luma_control_fill;", css)
        self.assertNotIn("min-width: 22px", css)


if __name__ == "__main__":
    unittest.main()
