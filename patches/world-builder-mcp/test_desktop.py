"""Exercise editor controls with a temporary profile and no display or GPU."""

import os
from unittest import TestCase
from unittest.mock import patch

import test_projects


class DesktopTests(TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from desktop import Window

        test_projects.EditorTests.setUp(self)
        self.warning = self.enterContext(patch("desktop.QMessageBox.warning"))
        self.enterContext(patch("desktop.Renderer"))
        self.enterContext(patch.object(Window, "draw"))
        self.window = Window(self.root, self.root)
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.warning.assert_not_called()

    def test_library_edit_and_history(self):
        from PySide6.QtWidgets import QToolButton

        w = self.window
        w.kind.setCurrentText("Terrain assets")
        w.query.setText("oak")
        w.list.setCurrentRow(0)
        self.assertFalse(w.open_button.isEnabled())
        w.show_draft(w.studio.create("Forest", size=4), True)
        refresh = next(b for b in w.findChildren(QToolButton) if b.accessibleName() == "Refresh library")
        refresh.click()
        self.assertTrue(w.open_button.isEnabled())
        self.assertFalse(w.properties.isVisible())
        w.open_button.click()
        self.assertTrue(w.properties.isVisible())
        self.assertTrue(w.assign.isEnabled())
        w.fields["x"].setValue(9)
        w.apply.click()
        self.assertEqual(w.draft["assets"][0]["x"], 9)
        w.undo.trigger()
        self.assertEqual(w.draft["assets"][0]["x"], 0)
        w.redo.trigger()
        self.assertEqual(w.draft["assets"][0]["x"], 9)

    def test_groups_checks_and_cutaway(self):
        from dataclasses import asdict
        from studio import assign_group
        from tile_format import Asset

        w = self.window
        self.assertFalse(w.export_action.isEnabled())
        d = w.studio.create("Forest", size=4)
        d["assets"].append(asdict(Asset(self.asset, 1, 2)))
        assign_group(d, [0], "Trees")
        w.show_draft(w.studio.save(d), True)
        self.assertTrue(w.export_action.isEnabled())
        self.assertTrue(w.compare_button.isEnabled())
        w.tree.setCurrentItem(w.nodes["Trees"])
        self.assertTrue(w.transform.isEnabled())
        self.assertFalse(w.ceiling.isVisible())
        w.cutaway.trigger()
        self.app.processEvents()
        self.assertTrue(w.ceiling.isVisible())
        w.show_draft(w.studio.create("Empty", size=4), True)
        self.app.processEvents()
        self.assertFalse(w.ceiling.isVisible())
        self.assertFalse(w.compare_button.isEnabled())
        self.assertFalse(w.transform.isEnabled())
