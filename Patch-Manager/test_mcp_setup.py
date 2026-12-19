"""Check both clipboard menus and the profile used when launching the live bridge."""

import os
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from patch_manager import MCP, WORLD_MCP, launch_mcp
from patch_manager_config import Settings

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from patch_manager_gui import MANAGER, QApplication, PatchManagerWindow, QPushButton


class SetupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=home, APPDATA=home))
        self.settings = Path(home) / "config.json"

    def test_both_menus_copy_the_selected_server_and_client(self):
        image = "/tmp/Scrap Mechanic's Manager.AppImage"
        with patch("patch_manager_gui.QTimer.singleShot"):
            window = PatchManagerWindow(self.settings)
        self.addCleanup(window.close)
        for server, args in ((MCP, ["mcp", "serve"]), (WORLD_MCP, ["world-mcp"])):
            buttons = window.rows[server].findChildren(QPushButton)
            menu = next(b.menu() for b in buttons if b.text() == "Copy setup")
            self.assertEqual([a.text() for a in menu.actions()], ["Codex", "Claude Code"])
            self.assertEqual(any(b.text() == "Open live plan…" for b in buttons), server == WORLD_MCP)
            self.assertEqual(any(b.text() == "Open World Studio" for b in buttons), server == WORLD_MCP)
            for appimage in ("", image):
                os.environ["APPIMAGE"] = appimage
                for action in menu.actions():
                    action.trigger()
                    command = shlex.split(self.app.clipboard().text())
                    prefix = (["codex", "mcp", "add"] if action.text() == "Codex" else
                              ["claude", "mcp", "add", "--scope", "user", "--transport", "stdio"])
                    project = MANAGER.parent.parent / "patches" / server
                    launch = ([image, "--" + args[0], *args[1:]] if appimage else
                              ["uv", "run", "--project", str(project), "python", str(MANAGER), *args])
                    self.assertEqual(command, [*prefix, server, "--", *launch])

    def test_live_bridge_uses_saved_path_and_respects_manual_override(self):
        Settings(user_data="/tmp/Saved profile").write(self.settings)
        with patch("patch_manager.config_path", return_value=self.settings), \
                patch("patch_manager.installed_package", return_value=None) as installed, \
                patch("patch_manager.os.execv") as execute:
            for args, expected in ((["serve"], "/tmp/Saved profile"),
                                   (["--user-data", "/tmp/Other", "serve"], "/tmp/Other")):
                launch_mcp(args)
                installed.assert_called_with(MCP, None, Path(expected).resolve())
                self.assertEqual(execute.call_args.args[1][-3:], ["--user-data", expected, "serve"])

    def test_toggling_does_not_scroll_to_another_patch(self):
        from PySide6.QtWidgets import QScrollArea

        Settings(game="/tmp/Game", user_data="/tmp/User").write(self.settings)
        with patch("patch_manager_gui.QTimer.singleShot"):
            window = PatchManagerWindow(self.settings)
        self.addCleanup(window.close)
        window.results = {key: dict(enabled=False, version="1.0.0") for key in window.rows}
        window.render()
        window.show()
        self.app.processEvents()
        scroll = window.findChild(QScrollArea)
        bar = scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        with patch.object(window.process, "start"):
            for key, row in window.rows.items():
                button = row.button
                scroll.ensureWidgetVisible(button)
                button.setFocus()
                self.app.processEvents()
                before = bar.value()
                button.click()
                self.app.processEvents()
                during = bar.value()
                window.results[key]["enabled"] = True
                window.complete()
                self.app.processEvents()
                self.assertEqual((during, bar.value()), (before, before), key)
