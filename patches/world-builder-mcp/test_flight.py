"""Exercise desktop controls without opening a window on the user's desktop."""

import os
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np


class FlightTests(TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from desktop import Canvas

        self.view = SimpleNamespace(
            target=np.zeros(3), angle=0, tilt=30, distance=1, scene=None, queue=lambda: None
        )
        self.canvas = Canvas(self.view)
        self.canvas.show()
        self.canvas.setFocus()
        self.app.processEvents()
        self.addCleanup(self.canvas.close)

    def test_constant_speed_and_layouts(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        for key, distance in [(Qt.Key_Z, 1), (Qt.Key_W, 1500)]:
            self.view.distance = distance
            self.view.target[:] = 0
            QTest.keyPress(self.canvas, key)
            with patch("desktop.time.monotonic", return_value=self.canvas.last_move + 0.05):
                self.canvas.advance()
            np.testing.assert_allclose(self.view.target, [0, 0.6 * np.sqrt(3), -0.6], atol=1e-6)
            QTest.keyRelease(self.canvas, key)
            self.assertFalse(self.canvas.motion.isActive())

    def test_orbit_during_flight_and_focus_loss(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        c = self.canvas
        QTest.keyPress(c, Qt.Key_Q)
        QTest.mousePress(c, Qt.LeftButton, Qt.ShiftModifier, QPoint(40, 40))
        QTest.mouseMove(c, QPoint(90, 40))
        with patch("desktop.time.monotonic", return_value=c.last_move + 0.05):
            c.advance()
        self.assertNotEqual(self.view.angle, 0)
        self.assertLess(self.view.target[0], 0)
        QTest.mouseRelease(c, Qt.LeftButton, pos=QPoint(90, 40))
        c.clearFocus()
        self.assertFalse(c.motion.isActive())
        self.assertFalse(c.held)
