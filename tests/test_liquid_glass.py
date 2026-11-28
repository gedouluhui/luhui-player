# -*- coding: utf-8 -*-
"""Aurora Glass 材质离屏验收：不弹窗，不依赖桌面合成。"""
from __future__ import annotations

import inspect
import os
import sys
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import Qt          # noqa: E402
from PyQt5.QtGui import QColor       # noqa: E402
from PyQt5.QtWidgets import QApplication, QWidget  # noqa: E402

from app.ui import material, theme  # noqa: E402


class GlassWidget(QWidget):
    """真实消费者：材质只在 Qt paintEvent 中绘制，避免在事件外直接画 QWidget。"""

    def __init__(self):
        super().__init__()
        self.role = "side"
        self.pointer = None

    def paintEvent(self, _event):          # noqa: N802 — Qt 命名
        material.paint_surface(self, self.role, self.pointer)


class LiquidGlassTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_widget(self, width: int = 320, height: int = 180) -> GlassWidget:
        widget = GlassWidget()
        widget.setAttribute(Qt.WA_DontShowOnScreen, True)
        widget.resize(width, height)
        widget.show()
        self.app.processEvents()
        self.addCleanup(widget.close)
        return widget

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
        self.assertTrue(all(image.pixelColor(x, y).alpha() == 255
                            for y in range(1, image.height(), 7)
                            for x in range(1, image.width(), 7)),
                        "玻璃材质矩形必须不透明")

    def test_pointer_light_changes_the_specular_region(self):
        widget = self.make_widget()
        left = self.render(widget, "controls", (0.2, 0.2))
        right = self.render(widget, "controls", (0.8, 0.8))
        self.assertNotEqual(left.pixelColor(64, 36), right.pixelColor(64, 36))
        self.assertNotEqual(left.pixelColor(256, 144), right.pixelColor(256, 144))


if __name__ == "__main__":
    unittest.main(verbosity=2)
