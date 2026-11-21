"""Window shell for Juno.

Milestone 1 scaffold: the LumaUI frame, one island and a resting action bar.
Milestone 3 grows this into the five-place shell.
"""
from __future__ import annotations

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")

from gi.repository import Adw, Gtk  # noqa: E402
from luma_appkit import (  # noqa: E402
    ActionCenter,
    AppWindow,
    BarAction,
    Command,
    CommandGroup,
    CommandRegistry,
    Island,
    ToastHost,
    TypeLabel,
    add_style_sheet,
)

from . import APP_ID  # noqa: E402


class JunoWindow(AppWindow):
    def __init__(self, application: Adw.Application) -> None:
        commands = CommandRegistry((CommandGroup("", (
            Command("juno.refresh", "Refresh", self.refresh, "refresh-cw", shortcut=("Ctrl", "R")),
            Command("juno.sidebar", "Show or hide sidebar", lambda: None, "panel-left", shortcut=("F9",)),
            Command("juno.quit", "Quit Juno", self.close, "log-out", shortcut=("Ctrl", "Q")),
        )),))
        super().__init__(application=application, app_id=APP_ID, title="Juno",
                         icon_name=APP_ID, commands=commands,
                         default_width=1180, default_height=780,
                         minimum_width=360, minimum_height=294)
        add_style_sheet(self._style_path())

        self.island = Island()
        self.island.set_hexpand(True)
        self.island.append(TypeLabel("Loading Juno…", role="lead"))
        self.host = ToastHost(self.island)
        self.set_body(self.host)
        self.center = ActionCenter().attach(self.host)
        self.refresh()

    @staticmethod
    def _style_path() -> str:
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        local = os.path.join(os.path.dirname(here), "data", "juno.css")
        if os.path.exists(local):
            return local
        return "/app/share/io.github.kikaraage.Juno/juno.css"

    def refresh(self) -> None:
        self.center.show_bar([
            BarAction("refresh-cw", "Refresh", on_activate=self.refresh, primary=True),
        ])
