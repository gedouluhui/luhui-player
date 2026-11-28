# -*- coding: utf-8 -*-
"""视觉层级回归：参数控件中性化，品牌绿不铺满整条滑轨。"""
from __future__ import annotations

import os
import sys
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QLineEdit,
                             QProgressBar, QPushButton, QSlider, QSpinBox)

from app.ui import theme


class VisualHierarchyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        theme.install(cls.app, theme.ACCENT_DEFAULT)

    def _render(self, widget):
        widget.show()
        self.app.processEvents()
        image = widget.grab().toImage()
        widget.hide()
        return image

    def test_parameter_slider_fill_is_neutral_and_visible(self):
        self.assertTrue(hasattr(theme, "SLIDER_FILL"), "缺少中性滑轨填充令牌")
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(50)
        slider.setFixedSize(200, 20)
        image = self._render(slider)
        filled = image.pixelColor(20, 10).name()
        track = image.pixelColor(150, 10).name()
        self.assertEqual(theme.SLIDER_FILL.lower(), filled)
        self.assertNotEqual(theme.ACCENT.lower(), filled)
        self.assertGreaterEqual(theme.contrast(theme.SLIDER_FILL, theme.BORDER), 3.0)
        self.assertEqual(theme.BORDER.lower(), track)

    def test_checked_switch_track_is_neutral(self):
        self.assertTrue(hasattr(theme, "SWITCH_FILL"), "缺少中性开关轨道令牌")
        checkbox = QCheckBox("测试")
        checkbox.setChecked(True)
        checkbox.setFixedSize(100, 30)
        image = self._render(checkbox)
        self.assertEqual(theme.SWITCH_FILL.lower(), image.pixelColor(5, 15).name())
        self.assertNotEqual(theme.ACCENT_FILL.lower(), image.pixelColor(5, 15).name())

    def test_export_progress_uses_neutral_fill(self):
        self.assertTrue(hasattr(theme, "PROGRESS_FILL"), "缺少中性导出进度令牌")
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(50)
        bar.setFixedSize(200, 6)
        image = self._render(bar)
        self.assertEqual(theme.PROGRESS_FILL.lower(), image.pixelColor(20, 3).name())
        self.assertNotEqual(theme.ACCENT.lower(), image.pixelColor(20, 3).name())

    def test_focus_rings_are_neutral_for_parameter_controls(self):
        self.assertTrue(hasattr(theme, "FOCUS_RING"), "缺少中性焦点环令牌")
        widgets = [QSlider(Qt.Horizontal), QPushButton("按钮"), QLineEdit(),
                   QComboBox(), QSpinBox(), QCheckBox("开关")]
        for widget in widgets:
            widget.setFixedSize(120, 30)
            widget.show()
            widget.setFocus()
            self.app.processEvents()
            image = widget.grab().toImage()
            colors = {image.pixelColor(x, y).name()
                      for y in range(image.height()) for x in range(image.width())}
            self.assertNotIn(theme.ACCENT.lower(), colors, type(widget).__name__)
            if isinstance(widget, QSlider):
                self.assertIn(theme.FOCUS_RING.lower(), colors, type(widget).__name__)
            widget.hide()

    def test_primary_tab_keeps_accent(self):
        self.assertIn("#TabBtn:checked", theme.qss())


if __name__ == "__main__":
    unittest.main(verbosity=2)
