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

from PyQt5.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt, pyqtSignal  # noqa: E402
from PyQt5.QtGui import QColor, QMouseEvent  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import (QApplication, QPushButton, QSlider, QToolButton,
                             QWidget)  # noqa: E402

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

    @staticmethod
    def drag_pointer(widget: QWidget, pos: QPoint) -> None:
        global_pos = widget.mapToGlobal(pos)
        event = QMouseEvent(QEvent.MouseMove, QPointF(pos), QPointF(global_pos),
                            QPointF(global_pos), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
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
            "ENV_TOP",
            "ENV_MID",
            "ENV_BOTTOM",
            "AURORA_ACCENT",
            "AURORA_ACCENT_SOFT",
        ):
            self.assertTrue(hasattr(theme, token), f"缺少玻璃材质令牌 {token}")
            self.assertTrue(QColor(getattr(theme, token)).isValid(), f"{token} 不是有效颜色")
        for token in ("GLASS_REFRACTION", "GLASS_SPECULAR", "GLASS_EDGE"):
            self.assertNotEqual(getattr(theme, token).lower(), theme.BG_RAISE.lower())
        self.assertEqual(0.52, theme.GLASS_ENVIRONMENT_MIX)
        self.assertEqual(5, theme.GLASS_FROST_BLUR)
        self.assertEqual(0.35, theme.GLASS_REFRACTION_STRENGTH)
        self.assertEqual(16, theme.GLASS_SPECULAR_ALPHA)
        for token in ("ENV_TOP", "ENV_MID", "ENV_BOTTOM", "GLASS_TOP", "GLASS_BOTTOM"):
            self.assertLess(QColor(getattr(theme, token)).lightness(), 70, f"{token} 应为深色材质")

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
        points = [image.pixelColor(x, y)
                  for y in range(20, image.height() - 20, 4)
                  for x in range(20, image.width() - 20, 4)]
        colors = {color.name() for color in points}
        self.assertGreater(len(colors), 40)
        white_fraction = sum(1 for color in points
                             if min(color.red(), color.green(), color.blue()) >= 245) / len(points)
        mean_saturation = sum(color.saturation() for color in points) / len(points)
        luminance = [(color.red() + color.green() + color.blue()) / 3 for color in points]
        mean = sum(luminance) / len(luminance)
        deviation = (sum((value - mean) ** 2 for value in luminance) / len(luminance)) ** 0.5
        self.assertLess(white_fraction, 0.05, "黑玻璃不能出现大面积纯白高光")
        self.assertGreater(mean_saturation, 3.0, "黑玻璃内部应保留极弱环境色相")
        self.assertGreater(deviation, 3.0, "黑玻璃仍应有柔和层次")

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
                self.assertGreater(near_excess, 8, f"{edge} 近缘不是柔和蓝色色散")
                self.assertGreaterEqual(
                    near_excess - inner_excess, 3,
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

    def test_shell_tracks_unmodified_child_controls_during_idle_hover(self):
        cfg = {"volume_max": 100, "keymap": {}, "screenshot_include_sub": False}
        for shell in (self.prepare_widget(TitleBar(), 400, 60),
                      self.prepare_widget(ControlsBar(DummyPlayer(), cfg), 1200, 100)):
            for control_type in (QToolButton, QPushButton, QSlider):
                with self.subTest(shell=type(shell).__name__, control=control_type.__name__):
                    control = control_type()
                    self.assertFalse(control.testAttribute(Qt.WA_MouseTracking),
                                     "测试必须从 Qt 默认未追踪状态开始")
                    control.setParent(shell)
                    control.setGeometry(QRect(120, 8, 48, 32))
                    control.show()
                    self.app.processEvents()
                    self.assertTrue(control.testAttribute(Qt.WA_MouseTracking),
                                    "后代必须启用无按键移动追踪")

                    first, second = QPoint(10, 10), QPoint(34, 22)
                    self.move_pointer(control, first.x(), first.y())
                    self.assertEqual(shell._pointer,
                                     ((120 + first.x()) / shell.width(),
                                      (8 + first.y()) / shell.height()))
                    self.move_pointer(control, second.x(), second.y())
                    self.assertEqual(shell._pointer,
                                     ((120 + second.x()) / shell.width(),
                                      (8 + second.y()) / shell.height()))

    def test_title_bar_drag_threshold_starts_one_system_move(self):
        bar = self.prepare_widget(TitleBar(), 400, 60)
        drag = bar.drag_region()
        start = QPoint(20, drag.height() // 2)
        below = start + QPoint(QApplication.startDragDistance() - 1, 0)
        beyond = start + QPoint(QApplication.startDragDistance() + 20, 0)
        with patch("app.ui.title_bar.win32.begin_system_move", return_value=True) as move:
            QTest.mousePress(drag, Qt.LeftButton, pos=start)
            self.drag_pointer(drag, below)
            move.assert_not_called()
            self.drag_pointer(drag, beyond)
            move.assert_called_once_with(int(bar.window().winId()))
            self.drag_pointer(drag, beyond + QPoint(20, 0))
            move.assert_called_once_with(int(bar.window().winId()))
            QTest.mouseRelease(drag, Qt.LeftButton, pos=beyond)

    def test_title_bar_double_click_calls_maximize_once(self):
        maximized = []
        bar = self.prepare_widget(TitleBar(on_max=lambda: maximized.append(True)), 400, 60)
        drag = bar.drag_region()
        QTest.mouseDClick(drag, Qt.LeftButton, pos=drag.rect().center())
        self.assertEqual(maximized, [True])

    def test_caption_button_press_release_click_does_not_drag(self):
        maximized = []
        bar = self.prepare_widget(TitleBar(on_max=lambda: maximized.append(True)), 400, 60)
        events = []
        bar.btn_max.pressed.connect(lambda: events.append("pressed"))
        bar.btn_max.released.connect(lambda: events.append("released"))
        bar.btn_max.clicked.connect(lambda _checked: events.append("clicked"))
        with patch("app.ui.title_bar.win32.begin_system_move") as move:
            QTest.mouseClick(bar.btn_max, Qt.LeftButton, pos=bar.btn_max.rect().center())
        self.assertEqual(events, ["pressed", "released", "clicked"])
        self.assertEqual(maximized, [True])
        move.assert_not_called()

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
