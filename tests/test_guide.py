"""Shortcut wording and Help topic content."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from juno.guide import HELP_TOPICS, shortcut_rows, shortcut_text


def command(label: str, shortcut: tuple[str, ...] = (), children=(), visible=True):
    return SimpleNamespace(label=label, shortcut=shortcut,
                           children=tuple(children), visible=lambda: visible)


def registry(*groups):
    return SimpleNamespace(visible_groups=lambda: groups)


def group(*commands):
    return SimpleNamespace(commands=tuple(commands))


class GuideTests(unittest.TestCase):
    def test_shortcut_text_joins_keys(self):
        self.assertEqual(shortcut_text(("Ctrl", "R")), "Ctrl + R")
        self.assertEqual(shortcut_text(("F9",)), "F9")
        self.assertEqual(shortcut_text(("Ctrl", "Shift", "S")), "Ctrl + Shift + S")

    def test_shortcut_rows_come_from_every_registered_command(self):
        hidden = command("Hidden", ("Ctrl", "H"), visible=False)
        child = command("Child", ("Ctrl", "D"))
        parent = command("Parent", ("Ctrl", "P"), children=(child, hidden))
        plain = command("About")
        registry_ = registry(group(parent, plain), group(command("Quit", ("Ctrl", "Q"))))
        self.assertEqual(shortcut_rows(registry_), (
            ("Parent", "Ctrl + P"), ("Child", "Ctrl + D"), ("Quit", "Ctrl + Q")))

    def test_topics_cover_the_requested_help(self):
        points = "\n".join(point for _title, group in HELP_TOPICS for point in group)
        body = points.lower()
        for phrase in ("case-insensitive", "message", "unit", "identifier",
                       "message_id", "range preset", "boot menu", "session-bus",
                       "redaction", "serial", "tokens", "passwords", "urls",
                       "cursor", "member keys", "kept by default"):
            self.assertIn(phrase, body)
        self.assertIn("`io.github.kikaraage.JunoHost1`", points)
        self.assertIn("`MESSAGE`", points)
        self.assertIn("`field:value`", points)
        for phrase in ("systemd-report", "generate", "metricview",
                       "finishtimestamp.monotonic", "wall-clock", "host helper",
                       "journalctl", "sampled", "pattern", "8000"):
            self.assertIn(phrase, body)

    def test_topics_are_unwrapped_bullets(self):
        for _title, group in HELP_TOPICS:
            self.assertGreater(len(group), 1)
            for point in group:
                self.assertNotIn("\n", point)

    def test_search_follows_permissions_and_keeps_related_sentences_together(self):
        titles = [title for title, _group in HELP_TOPICS]
        self.assertEqual(titles[0], "Journal records")
        self.assertLess(titles.index("Field names"), titles.index("Systemd report"))
        self.assertLess(titles.index("Permissions"), titles.index("Search"))
        search = dict(HELP_TOPICS)["Search"][0]
        self.assertIn("free text. It matches case-insensitively", search)
        permissions = dict(HELP_TOPICS)["Permissions"][0]
        self.assertIn("on the host. It has no system bus", permissions)


if __name__ == "__main__":
    unittest.main()
