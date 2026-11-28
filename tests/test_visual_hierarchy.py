# -*- coding: utf-8 -*-
"""视觉层级回归：参数控件中性化，品牌绿不铺满整条滑轨。"""
from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt5.QtGui import QColor, QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QGraphicsDropShadowEffect,
                             QLabel, QLineEdit, QProgressBar, QPushButton, QSlider, QSpinBox,
                             QToolButton, QWidget)

from app import win32
from app.ui import material, theme
from app.ui.main_window import _EmptyPage
from app.ui.scrubber import Scrubber


class VisualHierarchyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        theme.install(cls.app, theme.ACCENT_DEFAULT)

    def _render(self, widget):
        widget.setAttribute(Qt.WA_DontShowOnScreen, True)
        widget.show()
        self.app.processEvents()
        image = widget.grab().toImage()
        widget.hide()
        return image

    @staticmethod
    def _idle_hover(widget, pos):
        local = QPointF(pos)
        event = QMouseEvent(QEvent.MouseMove, local, local, local,
                            Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        QApplication.sendEvent(widget, event)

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

    def test_focus_states_never_draw_a_ring(self):
        self.assertFalse(hasattr(theme, "FOCUS_RING"), "焦点态不应再有任何环或边框令牌")
        sheet = theme.qss()
        focus_lines = [line for line in sheet.splitlines() if ":focus" in line]
        self.assertTrue(focus_lines)
        for line in focus_lines:
            self.assertNotIn("border", line, line)
        widgets = [QSlider(Qt.Horizontal), QPushButton("按钮"), QLineEdit(),
                   QComboBox(), QSpinBox(), QCheckBox("开关")]
        try:
            for color, _label in theme.ACCENTS:
                self.app.setStyleSheet(theme.set_accent(color))
                for widget in widgets:
                    widget.setAttribute(Qt.WA_DontShowOnScreen, True)
                    widget.setFixedSize(120, 30)
                    widget.show()
                    widget.setFocus()
                    self.app.processEvents()
                    image = widget.grab().toImage()
                    colors = {image.pixelColor(x, y).name()
                              for y in range(image.height()) for x in range(image.width())}
                    self.assertNotIn(theme.ACCENT.lower(), colors, f"{color} {type(widget).__name__}")
                    self.assertNotIn("#d9d3c3", colors, f"{color} {type(widget).__name__}")
                    widget.hide()
        finally:
            self.app.setStyleSheet(theme.set_accent(theme.ACCENT_DEFAULT))

    def test_glass_material_tokens_drive_surfaces(self):
        for token in ("GLASS_TOP", "GLASS_BOTTOM", "GLASS_HIGHLIGHT"):
            self.assertTrue(hasattr(theme, token), f"缺少玻璃材质令牌 {token}")
        sheet = theme.qss()
        self.assertIn("qlineargradient", sheet)
        self.assertIn(theme.GLASS_TOP, sheet)
        self.assertIn(theme.GLASS_BOTTOM, sheet)

    def test_shell_uses_light_glass_instead_of_black_and_white(self):
        self.assertTrue(getattr(theme, "IS_LIGHT", False), "外壳应使用浅色玻璃主题")
        self.assertGreater(QColor(theme.BG).lightness(), 180)
        self.assertLess(QColor(theme.TEXT).lightness(), 90)
        self.assertGreater(QColor(theme.GLASS_TOP).lightness(), 220)
        self.assertTrue(hasattr(theme, "SHADOW"), "缺少柔和阴影令牌")

    def test_primary_controls_and_volume_handle_are_graphite(self):
        self.assertTrue(hasattr(theme, "SLIDER_HANDLE_COLOR"), "缺少独立滑轨把手令牌")
        self.assertNotEqual(theme.SLIDER_HANDLE_COLOR.lower(), "#ffffff")
        self.assertLess(QColor(theme.PRIMARY_FILL).lightness(), 110)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(0)
        slider.setFixedSize(120, 24)
        image = self._render(slider)
        colors = {image.pixelColor(x, y).name()
                  for y in range(image.height()) for x in range(image.width())}
        self.assertIn(theme.SLIDER_HANDLE_COLOR.lower(), colors)
        self.assertNotIn("#ffffff", colors)

    def test_welcome_card_has_a_soft_shadow(self):
        page = _EmptyPage()
        page.setAttribute(Qt.WA_DontShowOnScreen, True)
        page.resize(900, 650)
        page.show()
        self.app.processEvents()
        card = page.findChild(QWidget, "WelcomeCard")
        self.assertIsNotNone(card)
        effect = card.graphicsEffect()
        self.assertIsInstance(effect, QGraphicsDropShadowEffect, "玻璃卡片缺少柔和阴影")
        self.assertEqual(effect.blurRadius(), 42)
        self.assertEqual(effect.offset(), QPointF(0, 12))
        expected = QColor(theme.SHADOW)
        expected.setAlpha(theme.SHADOW_ALPHA)
        self.assertEqual(effect.color(), expected)

        # 用隐藏卡片的同一页作底图，检查实际合成而非 QWidget.grab() 的白色后备缓冲。
        card.hide()
        self.app.processEvents()
        background = page.grab().toImage()
        card.show()
        effect.setEnabled(False)
        self.app.processEvents()
        plain = page.grab().toImage()
        corner = card.pos() + QPoint(2, 2)
        self.assertEqual(plain.pixelColor(corner), background.pixelColor(corner),
                         "圆角外应透出页面底色")
        center = card.pos() + QPoint(card.width() // 2, card.height() // 2)
        self.assertEqual(plain.pixelColor(center).alpha(), 255)
        self.assertNotEqual(plain.pixelColor(center), background.pixelColor(center),
                            "卡片中心必须保留不透明材质")

        effect.setEnabled(True)
        self.app.processEvents()
        shadowed = page.grab().toImage()
        # 在卡片左边界外采样；同一页关闭/开启 effect 的差异只能来自柔影。
        sample = QPoint(card.x() - 8, card.y() + card.height() // 2 + 12)
        plain_color = plain.pixelColor(sample)
        shadow_color = shadowed.pixelColor(sample)
        self.assertLess(shadow_color.red() + shadow_color.green() + shadow_color.blue(),
                        plain_color.red() + plain_color.green() + plain_color.blue(),
                        "圆角外应出现向外延伸的阴影像素")
        page.close()

    def test_welcome_card_tracks_page_pointer_and_uses_glass_material(self):
        page = _EmptyPage()
        page.setAttribute(Qt.WA_DontShowOnScreen, True)
        page.resize(900, 650)
        page.show()
        self.app.processEvents()
        card = page.findChild(QWidget, "WelcomeCard")
        self.assertTrue(page.testAttribute(Qt.WA_MouseTracking))
        self.assertIsNone(page._pointer)
        center = QPointF(card.x() + card.width() / 2, card.y() + card.height() / 2)
        event = QMouseEvent(QEvent.MouseMove, QPointF(center), QPointF(center),
                            QPointF(center), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        QApplication.sendEvent(page, event)
        self.assertAlmostEqual(page._pointer[0], center.x() / page.width())
        self.assertAlmostEqual(page._pointer[1], center.y() / page.height())
        with patch.object(material, "paint_card", wraps=material.paint_card) as paint:
            page.update()
            card.update()
            self.app.processEvents()
        paint.assert_any_call(card, (0.5, 0.5))
        QApplication.sendEvent(page, QEvent(QEvent.Leave))
        self.assertIsNone(page._pointer)
        self.assertIsNone(card._pointer)
        page.close()

    def test_welcome_card_tracks_unmodified_buttons_during_idle_hover(self):
        page = _EmptyPage()
        page.setAttribute(Qt.WA_DontShowOnScreen, True)
        page.resize(900, 650)
        page.show()
        self.app.processEvents()
        card = page.findChild(QWidget, "WelcomeCard")
        for name in ("Primary", "Ghost"):
            with self.subTest(button=name):
                button = card.findChild(QPushButton, name)
                self.assertIsNotNone(button)
                self.assertTrue(button.testAttribute(Qt.WA_MouseTracking),
                                "真实欢迎卡按钮必须启用无按键移动追踪")
                first, second = QPoint(12, 12), QPoint(button.width() - 12, button.height() - 12)
                self._idle_hover(button, first)
                card_expected = ((button.x() + first.x()) / card.width(),
                                 (button.y() + first.y()) / card.height())
                page_expected = ((card.x() + button.x() + first.x()) / page.width(),
                                 (card.y() + button.y() + first.y()) / page.height())
                self.assertEqual(card._pointer, card_expected)
                self.assertEqual(page._pointer, page_expected)
                self._idle_hover(button, second)
                self.assertEqual(card._pointer,
                                 ((button.x() + second.x()) / card.width(),
                                  (button.y() + second.y()) / card.height()))
                self.assertEqual(page._pointer,
                                 ((card.x() + button.x() + second.x()) / page.width(),
                                  (card.y() + button.y() + second.y()) / page.height()))
        page.close()

    def test_welcome_card_buttons_keep_press_release_click_chain(self):
        page = _EmptyPage()
        page.setAttribute(Qt.WA_DontShowOnScreen, True)
        page.resize(900, 650)
        page.show()
        self.app.processEvents()
        card = page.findChild(QWidget, "WelcomeCard")
        actions = []
        page.sig_open_files.connect(lambda: actions.append("files"))
        page.sig_open_dir.connect(lambda: actions.append("dir"))
        for name, action in (("Primary", "files"), ("Ghost", "dir")):
            with self.subTest(button=name):
                button = card.findChild(QPushButton, name)
                self.assertIsNotNone(button)
                events = []
                button.pressed.connect(lambda: events.append("pressed"))
                button.released.connect(lambda: events.append("released"))
                button.clicked.connect(lambda _checked: events.append("clicked"))
                QTest.mouseClick(button, Qt.LeftButton, pos=button.rect().center())
                self.assertEqual(events, ["pressed", "released", "clicked"])
                self.assertEqual(actions, [action])
                actions.clear()
        page.close()

    def test_native_caption_follows_light_shell(self):
        self.assertFalse(win32.caption_is_dark(theme.BG_DEEP))

    def test_empty_page_feels_like_a_native_media_app(self):
        page = _EmptyPage()
        page.setAttribute(Qt.WA_DontShowOnScreen, True)
        page.show()
        self.app.processEvents()
        title = page.findChild(QLabel, "HeroTitle")
        self.assertIsNotNone(title)
        self.assertEqual(title.text(), "打开媒体")
        self.assertNotIn("Serif", title.font().family())
        self.assertIsNone(page.findChild(QLabel, "Eyebrow"))
        self.assertFalse(hasattr(page, "_art"), "首屏不应有营销式巨幅品牌水印")
        page.close()

    def test_sidebar_tab_uses_neutral_material_not_accent(self):
        tab = QToolButton()
        tab.setObjectName("TabBtn")
        tab.setCheckable(True)
        tab.setChecked(True)
        tab.setFixedSize(80, 34)
        image = self._render(tab)
        colors = {image.pixelColor(x, y).name()
                  for y in range(image.height()) for x in range(image.width())}
        self.assertNotIn(theme.ACCENT.lower(), colors)

    def test_primary_timeline_keeps_accent(self):
        scrub = Scrubber()
        scrub.setFixedSize(200, 32)
        scrub.set_state(50, 100)
        image = self._render(scrub)
        colors = {image.pixelColor(x, y).name()
                  for y in range(image.height()) for x in range(image.width())}
        self.assertIn(theme.ACCENT_TEXT.lower(), colors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
