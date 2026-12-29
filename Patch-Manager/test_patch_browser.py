"""Exercise the desktop patch browser without launching patch commands."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from patch_manager_gui import QApplication, BULLET_EXPERIMENTS, MCP, NOCLIP, PatchManagerWindow, WORLD_MCP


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

    def test_physics_tabs_keep_independent_versions_and_toggles(self):
        self.load_status()
        window = self.window
        window.results[BULLET_EXPERIMENTS].update(enabled=True, profile="parallel", runtime_version="0.6.0")
        window.results["water-performance"].update(update_available=True, available_version="1.1")
        window.render()
        tabs = window.physics.tabs
        labels = ["Solver", "Collisions", "Water"]
        if "lift-performance" in window.rows:
            labels.append("Lift")
        self.assertEqual([tabs.tabText(i) for i in range(tabs.count())], labels)
        self.assertIn(f"1 of {len(labels)} enabled", window.physics.title())
        self.assertFalse(tabs.tabIcon(2).isNull())
        self.assertTrue(window.bullet_profile.isVisible())
        self.assertTrue(window.rows["renderer-performance"].isVisible())
        for key in (BULLET_EXPERIMENTS, "physics-performance", "water-performance"):
            row = window.rows[key]
            self.assertEqual(window.patches_layout.indexOf(row), -1)
            tabs.setCurrentWidget(row)
            self.assertTrue(row.isVisible())
            with patch.object(window, "run") as run:
                row.versions_button.click()
                run.assert_called_once_with("versions", key)
                run.reset_mock()
                row.button.click()
                run.assert_called_once_with("disable" if key == BULLET_EXPERIMENTS else "enable", key)
        window.build_patch_rows()
        window.render()
        self.assertTrue(window.rows["water-performance"].isVisible())

    def test_parallel_groups_and_lift(self):
        self.load_status()
        window = self.window
        window.results[BULLET_EXPERIMENTS].update(enabled=True, profile="parallel", runtime_version="0.10.0")
        window.render()
        self.assertIn("two groups", window.bullet_quality.text())
        if "lift-performance" in window.rows:
            window.search.setText("lift")
            row = window.rows["lift-performance"]
            self.assertIs(window.physics.tabs.currentWidget(), row)
            with patch.object(window, "run") as run:
                row.button.click()
                run.assert_called_once_with("enable", "lift-performance")

    def test_filters_target_individual_physics_modules(self):
        self.load_status()
        window = self.window
        window.results["water-performance"].update(enabled=True)
        window.results["physics-performance"].update(update_available=True, available_version="1.1")
        window.render()
        tabs = window.physics.tabs
        for query, status, expected in (
            ("momentum", "All patches", BULLET_EXPERIMENTS),
            ("water", "Enabled", "water-performance"),
            ("physics", "Updates available", "physics-performance"),
            ("solver", "Enabled", None),
            ("collisions", "Disabled", "physics-performance"),
        ):
            with self.subTest(query=query, status=status):
                window.search.setText(query)
                window.status_filter.setCurrentText(status)
                self.assertEqual(window.physics.isVisible(), expected is not None)
                if expected:
                    self.assertTrue(window.rows[expected].isVisible())
                    self.assertEqual(sum(tabs.isTabVisible(i) for i in range(tabs.count())), 1)
        window.search.clear()
        window.status_filter.setCurrentText("All patches")
        self.assertTrue(all(tabs.isTabVisible(i) for i in range(tabs.count())))

    def test_reduced_pass_filter_never_writes_or_hides_active_profile(self):
        self.load_status()
        window = self.window
        box = window.bullet_profile
        bullet = window.results[BULLET_EXPERIMENTS]
        with patch.object(window, "run") as run:
            bullet.update(enabled=True, runtime_version="0.8.0", profile="parallel")
            window.render()
            def visible_count():
                return sum(not box.view().isRowHidden(i) for i in range(box.count()))

            self.assertEqual(visible_count(), 5)
            self.assertFalse(box.model().item(box.findData("sprint")).isEnabled())
            window.reduced_passes.setChecked(True)
            self.assertFalse(box.view().isRowHidden(box.findData("sprint")))
            bullet.update(profile="momentum")
            window.render()
            window.reduced_passes.setChecked(False)
            self.assertEqual(box.currentData(), "momentum")
            self.assertEqual(visible_count(), 6)
            run.assert_not_called()

    def test_bullet_profiles_follow_installed_runtime_after_rollback(self):
        self.load_status()
        window = self.window
        profile = window.bullet_profile
        bullet = window.results[BULLET_EXPERIMENTS]
        bullet.update(enabled=True, version="0.9.0", profile="baseline")
        with patch.object(window, "run") as run:
            window.reduced_passes.setChecked(True)
            for minor in (11, 10, 9, 8, 7, 6, 1, 11):
                bullet.update(runtime_version=f"0.{minor}.0")
                window.render()
                for key, required in (("native", 11), ("dynamic", 11), ("parallel4", 11),
                                      ("parallel6", 11), ("parallel8", 11),
                                      ("auto", 8), ("momentum", 7), ("parallel", 6),
                                      ("combined", 2), ("all", 2), ("baseline", 1)):
                    item = profile.model().item(profile.findData(key))
                    self.assertIsNotNone(item, key)
                    self.assertEqual(item.isEnabled(), minor >= required, key)
                    if required == 11:
                        self.assertEqual(profile.view().isRowHidden(profile.findData(key)), minor < 11)
            run.assert_not_called()
            profile.setCurrentIndex(profile.findData("auto"))
            run.assert_called_once_with("profile", BULLET_EXPERIMENTS, key="auto")

    def test_pool_choices_and_downgrade(self):
        self.load_status()
        window = self.window
        box = window.bullet_profile
        bullet = window.results[BULLET_EXPERIMENTS]
        # The active binary determines available choices, even if the catalog is older.
        bullet.update(enabled=True, version="0.10.0", runtime_version="0.11.0", profile="parallel")
        with patch.object(window, "run") as run:
            window.render()
            for key, hint in (("native", "Collisions"), ("dynamic", "shares workers"),
                              ("parallel4", "4 threads"), ("parallel6", "6 threads"), ("parallel8", "8 threads")):
                index = box.findData(key)
                self.assertGreaterEqual(index, 1)
                self.assertFalse(box.view().isRowHidden(index))
                self.assertTrue(box.model().item(index).isEnabled())
                box.setCurrentIndex(index)
                run.assert_called_once_with("profile", BULLET_EXPERIMENTS, key=key)
                run.reset_mock()
                bullet.update(profile=key)
                window.render()
                self.assertIn(hint, window.bullet_quality.text())
            bullet.update(version="0.11.0", runtime_version="0.10.0", profile="parallel")
            window.render()
            self.assertEqual(box.currentData(), "parallel")
            self.assertTrue(box.view().isRowHidden(box.findData("parallel8")))
            run.assert_not_called()

    def test_collision_hint_follows_installed_modules(self):
        self.load_status()
        window = self.window
        bullet = window.results[BULLET_EXPERIMENTS]
        bullet.update(enabled=True, runtime_version="0.13.0", profile="native")
        with patch.object(window, "run") as run:
            for state, hint in (
                ({"enabled": True, "runtime_version": "0.10.0"}, "on and compatible"),
                ({"enabled": True, "runtime_version": "0.11.0"}, "on and compatible"),
                ({"enabled": True, "runtime_version": "0.12.0"}, "on and compatible"),
                ({"enabled": True, "runtime_version": "0.6.0"}, "verified with versions"),
                ({"enabled": False}, "Collisions is off"),
                ({"error": "Unavailable"}, "Compatible with Collisions 0.9 through 0.12"),
            ):
                window.results["physics-performance"] = state
                window.refresh_profiles()
                self.assertIn(hint, window.bullet_quality.text())
                self.assertEqual(window.bullet_profile.currentData(), "native")
            bullet.update(profile="dynamic")
            window.refresh_profiles()
            self.assertIn("optimized row", window.bullet_quality.text())
            run.assert_not_called()

    def test_native_pass_count_follows_profile_and_active_runtime(self):
        self.load_status()
        window = self.window
        box = window.bullet_profile
        bullet = window.results[BULLET_EXPERIMENTS]
        self.assertEqual(box.itemData(0), "parallel")
        self.assertFalse(window.bullet_quality.isVisible())
        with patch.object(window, "run") as run:
            bullet.update(enabled=True, version="0.11.0", runtime_version="0.11.0")
            for index in range(box.count()):
                key = box.itemData(index)
                bullet.update(profile=key)
                window.render()
                self.assertEqual(box.currentData(), key)
                self.assertTrue(window.bullet_quality.isVisible())
                hint = window.bullet_quality.text()
                self.assertIn(hint, box.model().item(index).toolTip())
                if key in ("parallel", "auto", "traction", "native", "dynamic",
                           "parallel4", "parallel6", "parallel8"):
                    self.assertIn("Simple 1–8", hint)
                    self.assertIn("native", hint)
                    self.assertNotIn("210", box.currentText() + hint)
                elif key != "baseline":
                    self.assertIn("Simple 4 only", hint)
            for key in ("parallel", "auto", "traction"):
                bullet.update(runtime_version="0.8.0", profile=key)
                window.render()
                self.assertIn("Simple 4 only", window.bullet_quality.text())
                self.assertIn("210", window.bullet_quality.text())
            run.assert_not_called()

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
