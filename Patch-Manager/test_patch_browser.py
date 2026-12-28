"""Exercise the desktop patch browser without launching patch commands."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from patch_manager_gui import QApplication, MCP, NOCLIP, PatchManagerWindow, WORLD_MCP


class PatchBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=home, APPDATA=home))
        with patch("patch_manager_gui.QTimer.singleShot"), patch("patch_manager_gui.running_image", return_value=None):
            self.window = PatchManagerWindow(Path(home) / "config.json")
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()

    def load_status(self):
        window = self.window
        for field in window.fields.values():
            field.setText("/example")
        window.path_timer.stop()
        window.results = {key: dict(enabled=False, version="1.0") for key in window.rows}
        window.results[MCP]["enabled"] = True
        window.results[NOCLIP].update(update_available=True, available_version="2.0")
        window.render()
        self.app.processEvents()

    def test_search_and_status_filters_survive_catalog_reload(self):
        self.load_status()
        window = self.window
        window.search.setText("  mCp ")
        self.assertTrue(window.rows[WORLD_MCP].isVisible())
        window.status_filter.setCurrentText("Enabled")
        self.assertFalse(window.rows[WORLD_MCP].isVisible())
        self.assertTrue(window.rows[MCP].isVisible())
        window.status_filter.setCurrentText("Updates available")
        self.assertTrue(window.empty.isVisible())
        window.search.clear()
        window.build_patch_rows()
        window.render()
        self.assertFalse(window.empty.isVisible())
        self.assertEqual([key for key, row in window.rows.items() if row.isVisible()], [NOCLIP])

    def test_status_controls_and_version_picker(self):
        window = self.window
        row = window.rows[NOCLIP]
        self.assertTrue(window.folders_button.isChecked())
        self.assertFalse(row.versions_button.isVisible())
        self.load_status()
        self.assertTrue(window.rows[MCP].button.isChecked())
        self.assertIn("1.0", row.versions_button.text())
        self.assertIn("2.0", row.update_button.text())
        with patch.object(window, "run") as run:
            row.versions_button.click()
            run.assert_called_once_with("versions", NOCLIP)
        window.results[NOCLIP] = dict(enabled=False, version=None)
        window.render()
        self.assertFalse(row.button.isVisible())
        self.assertEqual(row.update_button.text(), "Download")

    def test_reflow_and_wrapping_after_status_arrives(self):
        window = self.window
        window.resize(1400, 650)
        self.app.processEvents()
        self.load_status()
        grid = window.patches_layout
        self.assertIsNotNone(grid.itemAtPosition(0, 1))
        for row in window.rows.values():
            self.assertGreaterEqual(row.height(), row.heightForWidth(row.width()), row.name)
        window.resize(620, 650)
        self.app.processEvents()
        self.assertIsNone(grid.itemAtPosition(0, 1))
        self.assertEqual(window.patch_scroll.horizontalScrollBar().maximum(), 0)

    def test_popup_filter(self):
        from patch_manager_gui import QUIET_POPUPS

        self.load_status()
        window = self.window
        self.assertFalse(window.popup_mode.isEnabled())
        with patch.object(window, "run") as run:
            window.results[QUIET_POPUPS].update(enabled=True, mode="all")
            window.render()
            self.assertTrue(window.popup_mode.isEnabled())
            self.assertEqual(window.popup_mode.currentData(), "all")
            run.assert_not_called()
            window.popup_mode.setCurrentIndex(0)
            run.assert_called_once_with("mode", QUIET_POPUPS, key="tiles")

    def test_wheel_over_profile_scrolls_patches_without_switching(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        from patch_manager_gui import BULLET_EXPERIMENTS

        self.load_status()
        window = self.window
        if BULLET_EXPERIMENTS not in window.rows:
            window.patches[BULLET_EXPERIMENTS] = dict(
                name="Bullet Experiments", description="Test profiles", paths=["game"], source=None
            )
            window.build_patch_rows()
            window.results[BULLET_EXPERIMENTS] = dict(version="0.2.0")
        window.results[BULLET_EXPERIMENTS].update(enabled=True, profile="callbacks")
        window.render()
        window.resize(800, 460)
        self.app.processEvents()
        profile = window.bullet_profile
        window.patch_scroll.ensureWidgetVisible(profile)
        profile.setFocus()
        self.app.processEvents()
        bar = window.patch_scroll.verticalScrollBar()
        before = bar.value()
        self.assertLess(profile.width(), window.rows[BULLET_EXPERIMENTS].width() * 0.75)
        with patch.object(window, "run") as run:
            QTest.wheelEvent(window.windowHandle(), profile.mapTo(window, profile.rect().center()), QPoint(0, -120))
            self.app.processEvents()
            self.assertEqual(profile.currentData(), "callbacks")
            run.assert_not_called()
            self.assertGreater(bar.value(), before)
