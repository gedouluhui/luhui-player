# -*- coding: utf-8 -*-
"""核心控件必须可键盘操作、可被读屏识别，快捷键不能抢走控件的按键。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLineEdit, QPushButton, QSlider, QToolButton, QWidget, QShortcut

from app import config as cfgmod
from app.engine.player import MpvPlayer
from app.ui import keymap, theme
from app.ui.controls_bar import ControlsBar
from app.ui.settings_dialog import SettingsDialog


class AccessibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = cfgmod.Config(path=os.path.join(self.tmp.name, "config.json"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_controls_are_focusable_and_named(self):
        bar = ControlsBar(MpvPlayer(self.cfg), self.cfg)
        buttons = bar.findChildren(QToolButton)
        self.assertGreaterEqual(len(buttons), 15)
        for button in buttons:
            self.assertNotEqual(Qt.NoFocus, button.focusPolicy(), button.objectName())
            self.assertTrue(button.accessibleName().strip(), button.objectName())
        self.assertNotEqual(Qt.NoFocus, bar.vol.focusPolicy())
        self.assertTrue(bar.vol.accessibleName().strip())
        bar.deleteLater()

    def test_settings_controls_are_focusable_and_named(self):
        dialog = SettingsDialog(self.cfg)
        self.assertGreaterEqual(len(dialog._widgets), 10)
        for key, widget in dialog._widgets.items():
            self.assertNotEqual(Qt.NoFocus, widget.focusPolicy(), key)
            self.assertTrue(widget.accessibleName().strip(), key)
        dialog.deleteLater()

    def test_focused_widget_owns_its_keys(self):
        edit = QLineEdit()
        button = QPushButton("播放")
        slider = QSlider(Qt.Horizontal)
        self.assertTrue(keymap.focused_widget_owns_key(edit, Qt.Key_A))
        self.assertTrue(keymap.focused_widget_owns_key(button, Qt.Key_Space))
        self.assertTrue(keymap.focused_widget_owns_key(button, Qt.Key_Return))
        self.assertTrue(keymap.focused_widget_owns_key(slider, Qt.Key_Left))
        self.assertFalse(keymap.focused_widget_owns_key(button, Qt.Key_A))

    def test_shortcut_guard_does_not_recurse_and_lets_widget_handle_keys(self):
        try:
            from app.ui.shortcut_guard import ShortcutGuard
        except ImportError as exc:
            self.fail(f"ShortcutGuard is missing: {exc}")
        window = QWidget()
        edit = QLineEdit(window)
        button = QPushButton("播放", window)
        shortcut_hits = []
        click_hits = []
        shortcut = QShortcut(QKeySequence("A"), window, context=Qt.WindowShortcut)
        shortcut.activated.connect(lambda: shortcut_hits.append("A"))
        play = QShortcut(QKeySequence("Space"), window, context=Qt.WindowShortcut)
        play.activated.connect(lambda: shortcut_hits.append("Space"))
        button.clicked.connect(lambda: click_hits.append("clicked"))
        guard = ShortcutGuard(window)
        self.app.installEventFilter(guard)
        try:
            window.show()
            edit.setFocus()
            QTest.keyClick(edit, Qt.Key_A)
            self.assertEqual("a", edit.text())
            self.assertEqual([], shortcut_hits)
            button.setFocus()
            QTest.keyClick(button, Qt.Key_Space)
            self.assertEqual(["clicked"], click_hits)
            self.assertEqual([], shortcut_hits)
        finally:
            self.app.removeEventFilter(guard)
            window.close()
            window.deleteLater()

    def test_theme_has_visible_focus_style(self):
        qss = theme.qss()
        self.assertIn("#ToolBtn:focus", qss)
        self.assertIn("QSlider:focus", qss)
        self.assertIn("QCheckBox:focus", qss)


if __name__ == "__main__":
    unittest.main(verbosity=2)
