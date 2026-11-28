# -*- coding: utf-8 -*-
"""Aurora Glass 材质离屏验收：不弹窗，不依赖桌面合成。"""
from __future__ import annotations

import inspect
import os
import sys
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import QEvent, QObject, QPointF, QRect, Qt, pyqtSignal  # noqa: E402
from PyQt5.QtGui import QColor, QMouseEvent  # noqa: E402
from PyQt5.QtWidgets import QApplication, QToolButton, QWidget  # noqa: E402

from app.ui import material, theme  # noqa: E402
from app.ui.controls_bar import ControlsBar  # noqa: E402
from app.ui.title_bar import TitleBar  # noqa: E402


class GlassWidget(QWidget):
    """真实消费者：材质只在 Qt paintEvent 中绘制，避免在事件外直接画 QWidget。"""

    def __init__(self):
        super().__init__()
        self.role = "side"
        self.pointer = None

    def paintEvent(self, _event):          # noqa: N802 — Qt 命名
        material.paint_surface(self, self.role, self.pointer)


class CardWidget(QWidget):
    """欢迎卡材质的真实 paintEvent 消费者。"""

    def __init__(self):
        super().__init__()
        self.pointer = None

    def paintEvent(self, _event):          # noqa: N802 — Qt 命名
        material.paint_card(self, self.pointer)


class RecordingSurface(material.Surface):
    """只记录重绘次数；指针行为仍由真实 Surface 实现。"""

    def __init__(self):
        super().__init__()
        self.update_count = 0

    def update(self, *args):
        self.update_count += 1
        return super().update(*args)


class RecordingButton(QToolButton):
    """子按钮自己必须仍收到移动事件，证明父级追踪不吞事件。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DontShowOnScreen, True)
        self.setMouseTracking(True)
        self.move_count = 0

    def mouseMoveEvent(self, event):
        self.move_count += 1
        super().mouseMoveEvent(event)


class DummyPlayer(QObject):
    sig_time = pyqtSignal(float)
    sig_duration = pyqtSignal(float)
    sig_buffered = pyqtSignal(float)
    sig_chapters = pyqtSignal(list)
    sig_pause = pyqtSignal(bool)
    sig_volume = pyqtSignal(int)
    sig_mute = pyqtSignal(bool)
    sig_speed = pyqtSignal(float)
    sig_info = pyqtSignal(dict)
    sig_idle = pyqtSignal(bool)


class LiquidGlassTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_widget(self, width: int = 320, height: int = 180) -> GlassWidget:
        return self.prepare_widget(GlassWidget(), width, height)

    def prepare_widget(self, widget: QWidget, width: int, height: int) -> QWidget:
        widget.setAttribute(Qt.WA_DontShowOnScreen, True)
        widget.resize(width, height)
        widget.show()
        self.app.processEvents()
        self.addCleanup(widget.close)
        return widget

    @staticmethod
    def move_pointer(widget: QWidget, x: float, y: float) -> None:
        event = QMouseEvent(QEvent.MouseMove, QPointF(x, y), QPointF(x, y),
                            QPointF(x, y), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        QApplication.sendEvent(widget, event)

    def render(self, widget: GlassWidget, role: str,
               pointer: tuple[float, float] | None = None):
        widget.role = role
        widget.pointer = pointer
        widget.update()
        self.app.processEvents()
        return widget.grab().toImage()

    def test_glass_tokens_are_distinct_from_flat_panel(self):
        for token in (
            "GLASS_REFRACTION",
            "GLASS_SPECULAR",
            "GLASS_EDGE",
            "AURORA_ACCENT",
            "AURORA_ACCENT_SOFT",
        ):
            self.assertTrue(hasattr(theme, token), f"缺少玻璃材质令牌 {token}")
            self.assertTrue(QColor(getattr(theme, token)).isValid(), f"{token} 不是有效颜色")
        for token in ("GLASS_REFRACTION", "GLASS_SPECULAR", "GLASS_EDGE"):
            self.assertNotEqual(getattr(theme, token).lower(), theme.BG_RAISE.lower())

    def test_aurora_tokens_match_exact_brand_contract(self):
        self.assertEqual(theme.AURORA_ACCENT, "#0A84FF")
        self.assertEqual(theme.AURORA_ACCENT_SOFT, "#5AC8FA")

    def test_paint_surface_accepts_optional_pointer(self):
        pointer = inspect.signature(material.paint_surface).parameters.get("pointer")
        self.assertIsNotNone(pointer, "paint_surface 缺少 pointer 参数")
        self.assertIsNone(pointer.default, "pointer 必须默认 None 以保持旧调用兼容")

    def test_glass_surface_has_layered_color_and_edge_light(self):
        widget = self.make_widget()
        image = self.render(widget, "side", (0.72, 0.28))
        colors = {
            image.pixelColor(x, y).name()
            for y in range(0, image.height(), 3)
            for x in range(0, image.width(), 3)
        }
        self.assertGreater(len(colors), 40)
        self.assertIn(theme.GLASS_SPECULAR.lower(), colors)

    def test_each_edge_has_local_blue_dispersion(self):
        widget = self.make_widget()
        image = self.render(widget, "controls", (0.5, 0.5))
        cx, cy = image.width() // 2, image.height() // 2

        def blue_excess(x: int, y: int) -> int:
            color = image.pixelColor(x, y)
            return color.blue() - color.red()

        # 同一行/列比较近缘与内侧，竖向渐变本身在左右采样点不会产生这种局部色差。
        # 纯白亮边的 blue-red 为 0，现有中性压暗也只有约 2–4 级的局部差。
        for edge, near, inner in (
            ("top", (cx, 3), (cx, 22)),
            ("left", (3, cy), (22, cy)),
            ("right", (image.width() - 4, cy), (image.width() - 23, cy)),
            ("bottom", (cx, image.height() - 4), (cx, image.height() - 23)),
        ):
            with self.subTest(edge=edge):
                near_excess = blue_excess(*near)
                inner_excess = blue_excess(*inner)
                self.assertGreater(near_excess, 20, f"{edge} 近缘不是蓝色色散")
                self.assertGreaterEqual(
                    near_excess - inner_excess, 8,
                    f"{edge} 近缘缺少局部蓝色色散：{near_excess} vs {inner_excess}",
                )

    def test_material_body_is_opaque_for_every_role(self):
        widget = self.make_widget()
        for role in ("title", "side", "controls"):
            with self.subTest(role=role):
                image = self.render(widget, role)
                left = 1 if role == "side" else 0
                bottom = image.height() - 1 if role == "title" else image.height()
                self.assertTrue(
                    all(image.pixelColor(x, y).alpha() == 255
                        for y in range(bottom)
                        for x in range(left, image.width())),
                    f"{role} 玻璃材质主体必须逐像素不透明",
                )

    def test_surface_tracks_normalized_pointer_and_repaints(self):
        surface = self.prepare_widget(RecordingSurface(), 320, 180)
        self.assertIsNone(surface._pointer)
        self.assertTrue(surface.testAttribute(Qt.WA_MouseTracking))
        before = surface.update_count

        self.move_pointer(surface, 80, 45)
        self.assertEqual(surface._pointer, (0.25, 0.25))
        self.assertGreater(surface.update_count, before)

        before = surface.update_count
        QApplication.sendEvent(surface, QEvent(QEvent.Leave))
        self.assertIsNone(surface._pointer)
        self.assertGreater(surface.update_count, before)

    def test_surface_does_not_normalize_against_zero_size(self):
        surface = self.prepare_widget(material.Surface(), 320, 180)
        surface.resize(0, 0)
        self.move_pointer(surface, 10, 10)
        self.assertIsNone(surface._pointer)

    def test_title_bar_forwards_pointer_to_glass(self):
        bar = self.prepare_widget(TitleBar(), 400, 60)
        self.move_pointer(bar, bar.width() / 2, bar.height() / 2)
        with patch.object(material, "paint_surface", wraps=material.paint_surface) as paint:
            bar.update()
            self.app.processEvents()
        self.assertTrue(bar.testAttribute(Qt.WA_MouseTracking))
        paint.assert_any_call(bar, "title", (0.5, 0.5))

    def test_controls_bar_forwards_pointer_to_glass(self):
        cfg = {"volume_max": 100, "keymap": {}, "screenshot_include_sub": False}
        bar = self.prepare_widget(ControlsBar(DummyPlayer(), cfg), 1200, 100)
        self.move_pointer(bar, bar.width() / 2, bar.height() / 2)
        with patch.object(material, "paint_surface", wraps=material.paint_surface) as paint:
            bar.update()
            self.app.processEvents()
        self.assertTrue(bar.testAttribute(Qt.WA_MouseTracking))
        paint.assert_any_call(bar, "controls", (0.5, 0.5))

    def test_shell_tracks_child_button_without_consuming_move(self):
        cfg = {"volume_max": 100, "keymap": {}, "screenshot_include_sub": False}
        for shell in (self.prepare_widget(TitleBar(), 400, 60),
                      self.prepare_widget(ControlsBar(DummyPlayer(), cfg), 1200, 100)):
            with self.subTest(shell=type(shell).__name__):
                button = RecordingButton(shell)
                button.setGeometry(QRect(120, 8, 40, 32))
                button.show()
                self.app.processEvents()
                self.move_pointer(button, 10, 10)
                self.assertEqual(button.move_count, 1, "父级不得吞掉按钮的移动事件")
                self.assertEqual(shell._pointer,
                                 ((120 + 10) / shell.width(), (8 + 10) / shell.height()))

    def test_paint_card_accepts_optional_pointer_and_layers_light(self):
        pointer = inspect.signature(material.paint_card).parameters.get("pointer")
        self.assertIsNotNone(pointer, "paint_card 缺少 pointer 参数")
        self.assertIsNone(pointer.default, "pointer 必须默认 None")
        card = self.prepare_widget(CardWidget(), 320, 220)
        card.pointer = (0.2, 0.2)
        card.update()
        self.app.processEvents()
        left = card.grab().toImage()
        card.pointer = (0.8, 0.8)
        card.update()
        self.app.processEvents()
        right = card.grab().toImage()
        self.assertNotEqual(left.pixelColor(64, 44), right.pixelColor(64, 44))
        self.assertNotEqual(left.pixelColor(256, 176), right.pixelColor(256, 176))
        self.assertEqual(right.pixelColor(160, 110).alpha(), 255)

    def test_pointer_light_changes_the_specular_region(self):
        widget = self.make_widget()
        left = self.render(widget, "controls", (0.2, 0.2))
        right = self.render(widget, "controls", (0.8, 0.8))
        self.assertNotEqual(left.pixelColor(64, 36), right.pixelColor(64, 36))
        self.assertNotEqual(left.pixelColor(256, 144), right.pixelColor(256, 144))


if __name__ == "__main__":
    unittest.main(verbosity=2)
