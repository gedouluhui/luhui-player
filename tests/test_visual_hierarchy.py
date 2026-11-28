# -*- coding: utf-8 -*-
"""视觉层级回归：参数控件中性化，品牌绿不铺满整条滑轨。"""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import QEvent, QPoint, QPointF, QSize, Qt
from PyQt5.QtGui import QColor, QHoverEvent, QIcon, QImage, QMouseEvent, QPixmap
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QGraphicsDropShadowEffect,
                             QLabel, QLineEdit, QListView, QMenu, QProgressBar, QPushButton,
                             QSlider, QSpinBox, QListWidgetItem, QTabBar, QToolButton, QWidget)

from app import config as cfgmod, win32
from app.ui import icons, material, theme
from app.ui.library_panel import LibraryPanel
from app.ui.main_window import _EmptyPage
from app.ui.playlist_panel import ROLE_CURRENT
from app.ui.scrubber import Scrubber
from app.ui.settings_dialog import SettingsDialog

_ASSET_SOURCE = os.path.join(ROOT, "packaging", "make_ui_assets.py")
_SPEC = importlib.util.spec_from_file_location("make_ui_assets", _ASSET_SOURCE)
make_ui_assets = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(make_ui_assets)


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
        widget.repaint()
        image = widget.grab().toImage()
        widget.hide()
        return image

    @staticmethod
    def _idle_hover(widget, pos):
        local = QPointF(pos)
        event = QMouseEvent(QEvent.MouseMove, local, local, local,
                            Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        QApplication.sendEvent(widget, event)

    @staticmethod
    def _hue_distance(a, b):
        delta = abs(QColor(a).hue() - QColor(b).hue())
        return min(delta, 360 - delta)

    @staticmethod
    def _colors(image):
        return {image.pixelColor(x, y).name()
                for y in range(image.height()) for x in range(image.width())}

    def test_primary_and_volume_share_hue_family(self):
        accent = theme.AURORA_ACCENT
        for token in ("PRIMARY_FILL", "PRIMARY_FILL_HOVER", "PRIMARY_FILL_DOWN"):
            color = getattr(theme, token)
            self.assertLess(self._hue_distance(color, accent), 18, token)
            self.assertGreater(QColor(color).saturation(), 120, token)
            self.assertGreaterEqual(theme.contrast(theme.PRIMARY_INK, color), 4.5, token)
        self.assertLess(self._hue_distance(theme.SLIDER_FILL, accent), 18)
        self.assertGreaterEqual(theme.contrast(theme.SLIDER_FILL, theme.BORDER), 3.0)
        self.assertGreaterEqual(abs(QColor(theme.PRIMARY_FILL).lightness()
                                    - QColor(theme.SLIDER_FILL).lightness()), 12)
        for token in ("SLIDER_HANDLE_COLOR", "SLIDER_HANDLE_HOVER", "SLIDER_HANDLE_DOWN"):
            handle = QColor(getattr(theme, token))
            self.assertLess(self._hue_distance(handle.name(), accent), 18, token)
            self.assertLessEqual(handle.saturation(), 80, token)
            self.assertLess(handle.lightness(), 130, token)

    def test_aurora_signal_is_stable_across_user_accents(self):
        signal = theme.ACCENT_TEXT
        primary = theme.PRIMARY_FILL
        self.assertLess(self._hue_distance(signal, theme.AURORA_ACCENT), 18)
        self.assertGreaterEqual(theme.contrast(signal, theme.BG_ACTIVE), 4.5)
        for color, label in theme.ACCENTS:
            with self.subTest(accent=label):
                self.app.setStyleSheet(theme.set_accent(color))
                self.assertEqual(theme.ACCENT_TEXT, signal)
                self.assertEqual(theme.PRIMARY_FILL, primary)
        self.app.setStyleSheet(theme.set_accent(theme.ACCENT_DEFAULT))

    def test_selection_color_setting_is_scoped_and_renders_all_accents(self):
        dialog = SettingsDialog(cfgmod.Config(path=os.path.join(ROOT, "tests", ".missing-config.json")))
        dialog.setAttribute(Qt.WA_DontShowOnScreen, True)
        dialog.show()
        self.app.processEvents()
        try:
            row = dialog._rows["theme_accent"]
            labels = [label.text() for label in row.findChildren(QLabel)
                      if label.objectName() == "RowLabel"]
            self.assertEqual(["选择色"], labels)
            combo = dialog._widgets["theme_accent"]
            self.assertEqual("选择色", combo.accessibleName())
            self.assertIn("仅用于文本选中", combo.toolTip())
            self.assertIn("Aurora 主操作与状态色固定", combo.toolTip())
        finally:
            dialog.close()
            dialog.deleteLater()
            self.app.processEvents()

        signal, primary = theme.ACCENT_TEXT, theme.PRIMARY_FILL
        selection_pixels = []
        try:
            for color, label in theme.ACCENTS:
                with self.subTest(accent=label):
                    self.app.setStyleSheet(theme.set_accent(color))
                    edit = QLineEdit()
                    edit.setText("选中文本")
                    edit.selectAll()
                    edit.setFixedSize(180, 34)
                    image = self._render(edit)
                    colors = self._colors(image)
                    self.assertIn(theme.ACCENT_FILL.lower(), colors,
                                  "用户选择色必须真实进入 QLineEdit 选择面")
                    selection_pixels.append(next(
                        image.pixelColor(x, y).name()
                        for y in range(image.height()) for x in range(image.width())
                        if image.pixelColor(x, y).name() == theme.ACCENT_FILL.lower()))
                    self.assertEqual(signal, theme.ACCENT_TEXT)
                    self.assertEqual(primary, theme.PRIMARY_FILL)
                    edit.close()
            self.assertEqual(6, len(set(selection_pixels)),
                             "六档用户色必须产生六个不同的真实选择面像素")
        finally:
            self.app.setStyleSheet(theme.set_accent(theme.ACCENT_DEFAULT))

    def test_parameter_slider_fill_is_muted_aurora_and_visible(self):
        self.assertTrue(hasattr(theme, "SLIDER_FILL"), "缺少滑轨填充令牌")
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(50)
        slider.setFixedSize(200, 20)
        image = self._render(slider)
        filled = image.pixelColor(20, 10).name()
        track = image.pixelColor(150, 10).name()
        self.assertEqual(theme.SLIDER_FILL.lower(), filled)
        self.assertLess(self._hue_distance(filled, theme.AURORA_ACCENT), 18)
        self.assertGreater(QColor(filled).saturation(), QColor(theme.SLIDER_HANDLE_COLOR).saturation())
        self.assertGreaterEqual(theme.contrast(theme.SLIDER_FILL, theme.BORDER), 3.0)
        self.assertEqual(theme.BORDER.lower(), track)

    def test_volume_handle_rim_contrasts_with_filled_track_in_all_states(self):
        for state, token in (("normal", "SLIDER_HANDLE_COLOR"),
                             ("hover", "SLIDER_HANDLE_HOVER"),
                             ("pressed", "SLIDER_HANDLE_DOWN")):
            with self.subTest(state=state):
                slider = QSlider(Qt.Horizontal)
                slider.setRange(0, 100)
                slider.setValue(50)
                slider.setFixedSize(200, 20)
                slider.setAttribute(Qt.WA_DontShowOnScreen, True)
                slider.show()
                self.app.processEvents()
                try:
                    if state == "hover":
                        slider.setAttribute(Qt.WA_UnderMouse, True)
                        local, previous = QPointF(100, 10), QPointF(99, 10)
                        QApplication.sendEvent(slider, QHoverEvent(
                            QEvent.HoverMove, local, previous, Qt.NoModifier))
                        self.app.processEvents()
                        self.assertTrue(slider.underMouse())
                    elif state == "pressed":
                        QTest.mousePress(slider, Qt.LeftButton, pos=QPoint(100, 10))
                        self.app.processEvents()
                        self.assertTrue(slider.isSliderDown())
                    slider.repaint()
                    image = slider.grab().toImage()
                    filled = image.pixelColor(91, 10)
                    rim = image.pixelColor(92, 10)
                    core = image.pixelColor(100, 10)
                    self.assertEqual(theme.SLIDER_FILL.lower(), filled.name())
                    self.assertEqual(getattr(theme, token).lower(), core.name())
                    self.assertGreaterEqual(theme.contrast(rim.name(), filled.name()), 3.0,
                                            f"{state} 把手边界对填充段不足 3:1")
                    self.assertGreater(rim.lightness(), 180, "收边应为浅色中性材质")
                    self.assertLess(rim.saturation(), 40, "收边不应抢 Aurora 信号")
                finally:
                    if slider.isSliderDown():
                        QTest.mouseRelease(slider, Qt.LeftButton, pos=QPoint(100, 10))
                    slider.close()

    def test_checked_switch_track_is_neutral_with_white_knob(self):
        self.assertTrue(hasattr(theme, "SWITCH_FILL"), "缺少中性开关轨道令牌")
        checkbox = QCheckBox("测试")
        checkbox.setChecked(True)
        checkbox.setFixedSize(100, 30)
        image = self._render(checkbox)
        track = image.pixelColor(5, 15)
        knob = image.pixelColor(29, 15)
        self.assertEqual(theme.SWITCH_FILL.lower(), track.name())
        self.assertLess(track.saturation(), 35)
        self.assertNotEqual(theme.ACCENT_FILL.lower(), track.name())
        self.assertGreaterEqual(min(knob.red(), knob.green(), knob.blue()), 245)
        self.assertNotEqual(knob, track)

    def test_switch_rim_defines_white_knob_on_both_tracks(self):
        for checked in (False, True):
            with self.subTest(checked=checked):
                checkbox = QCheckBox("开关")
                checkbox.setChecked(checked)
                checkbox.setFixedSize(100, 30)
                image = self._render(checkbox)
                knob = image.pixelColor(29 if checked else 11, 15)
                track = image.pixelColor(1, 15)
                if checked:
                    self.assertGreaterEqual(theme.contrast(knob.name(), track.name()), 3.0)
                else:
                    rim = image.pixelColor(3, 15)
                    self.assertGreaterEqual(theme.contrast(rim.name(), track.name()), 3.0)
                checkbox.close()

    @staticmethod
    def _foreground_mask(image, background, tolerance=4):
        """已知宿主底色上的前景掩码；新增外轮廓会改变这个集合。"""
        return {(x, y) for y in range(image.height()) for x in range(image.width())
                if max(abs(image.pixelColor(x, y).red() - background.red()),
                       abs(image.pixelColor(x, y).green() - background.green()),
                       abs(image.pixelColor(x, y).blue() - background.blue())) > tolerance}

    def test_action_and_checked_switch_focus_changes_fill_without_outline(self):
        controls = []
        hosts = []
        primary = QPushButton("播放")
        primary.setObjectName("Primary")
        primary.setFixedSize(140, 36)
        controls.append(("Primary", primary))
        big_play = QToolButton()
        big_play.setObjectName("BigPlay")
        big_play.setFixedSize(48, 48)
        controls.append(("BigPlay", big_play))
        switch = QCheckBox("开关")
        switch.setChecked(True)
        switch.setFixedSize(100, 30)
        controls.append(("CheckedSwitch", switch))
        try:
            for name, widget in controls:
                with self.subTest(control=name):
                    host = QWidget()
                    hosts.append(host)
                    host.setObjectName("FocusHost")
                    host.setFixedSize(widget.width() + 40, widget.height() + 40)
                    host.setStyleSheet(f"#FocusHost {{ background: {theme.BG}; }}")
                    widget.setParent(host)
                    widget.move(20, 20)
                    host.setAttribute(Qt.WA_DontShowOnScreen, True)
                    host.show()
                    self.app.processEvents()
                    widget.clearFocus()
                    self.app.processEvents()
                    self.assertFalse(widget.hasFocus())
                    host.repaint()
                    before = host.grab().toImage()
                    self.app.setActiveWindow(host)
                    host.activateWindow()
                    widget.setFocus()
                    self.app.processEvents()
                    self.assertTrue(widget.hasFocus(), "离屏焦点状态必须真实成立")
                    host.repaint()
                    after = host.grab().toImage()
                    self.assertEqual(before.size(), after.size())
                    changed = interior_changed = 0
                    for y in range(after.height()):
                        for x in range(after.width()):
                            old, new = before.pixelColor(x, y), after.pixelColor(x, y)
                            if max(abs(old.red() - new.red()), abs(old.green() - new.green()),
                                   abs(old.blue() - new.blue())) > 2:
                                changed += 1
                                if min(x, y, after.width() - 1 - x,
                                       after.height() - 1 - y) >= 3:
                                    interior_changed += 1
                    self.assertGreaterEqual(changed, 24, "焦点必须产生可见的填充反馈")
                    self.assertGreaterEqual(interior_changed, 16, "反馈不能只是外沿描边")
                    background = before.pixelColor(0, 0)
                    self.assertEqual(theme.BG.lower(), background.name())
                    self.assertEqual(self._foreground_mask(before, background),
                                     self._foreground_mask(after, background),
                                     "焦点不得新增或消隐前景外轮廓")
                    if isinstance(widget, QCheckBox):
                        track = after.pixelColor(25, 35)
                        knob = after.pixelColor(49, 35)
                        self.assertNotEqual(theme.SWITCH_FILL.lower(), track.name())
                        self.assertLess(track.saturation(), 35)
                        self.assertGreaterEqual(min(knob.red(), knob.green(), knob.blue()), 245)
                        self.assertGreaterEqual(theme.contrast(knob.name(), track.name()), 3.0)
                    host.close()
        finally:
            for host in hosts:
                host.close()

    def test_primary_and_big_play_render_aurora_glass(self):
        for name, size in (("Primary", (140, 36)), ("BigPlay", (48, 48))):
            with self.subTest(control=name):
                button = QToolButton() if name == "BigPlay" else QPushButton("播放")
                button.setObjectName(name)
                button.setFixedSize(*size)
                image = self._render(button)
                top = image.pixelColor(10, 3)
                bottom = image.pixelColor(10, image.height() - 4)
                for sample in (top, bottom):
                    self.assertLess(self._hue_distance(sample.name(), theme.AURORA_ACCENT), 18)
                    self.assertGreater(sample.saturation(), 120)
                    self.assertGreaterEqual(theme.contrast(theme.PRIMARY_INK, sample.name()), 4.5)
                self.assertNotEqual(top, bottom, "主操作应有可辨的玻璃明暗层")
                button.close()

    def test_menu_selection_is_neutral_and_checked_ink_is_aurora(self):
        menu = QMenu()
        action = menu.addAction("使用 Aurora")
        action.setCheckable(True)
        action.setChecked(True)
        menu.setAttribute(Qt.WA_DontShowOnScreen, True)
        menu.show()
        self.app.processEvents()
        try:
            menu.setActiveAction(action)
            self.app.processEvents()
            image = menu.grab().toImage()
            colors = self._colors(image)
            self.assertIn(theme.ACCENT_TEXT.lower(), colors)
            self.assertNotIn(theme.AURORA_ACCENT.lower(), colors)
        finally:
            menu.close()

    def test_selected_library_card_and_playlist_row_use_aurora_signal(self):
        from app.ui.library_panel import _CardDelegate, LibraryModel, ROLE_PROGRESS

        poster = QPixmap(176, 99)
        poster.fill(QColor("#334455"))
        model = LibraryModel()
        model.reset_rows([("影片", "00:10", ("00:10", "00:10"), 0.5, "C:/film.mp4")],
                         [QIcon(poster)])
        index = model.index(0, 0)
        self.assertEqual(index.data(ROLE_PROGRESS), 0.5)
        grid = QListView()
        grid.setObjectName("LibraryGrid")
        grid.setViewMode(QListView.IconMode)
        grid.setModel(model)
        grid.setItemDelegate(_CardDelegate(grid))
        grid.setIconSize(QSize(176, 99))
        grid.setGridSize(QSize(192, 158))
        grid.setFixedSize(220, 180)
        grid.selectionModel().select(index, grid.selectionModel().Select)
        colors = self._colors(self._render(grid))
        self.assertIn(theme.ACCENT_TEXT.lower(), colors)
        grid.close()

        from PyQt5.QtWidgets import QListWidget
        from app.ui.playlist_panel import _PlaylistDelegate

        rows = QListWidget()
        rows.setItemDelegate(_PlaylistDelegate(rows))
        item = QListWidgetItem("正在播放")
        rows.addItem(item)
        item.setData(ROLE_CURRENT, True)
        rows.setFixedSize(240, 38)
        image = self._render(rows)
        self.assertIn(theme.ACCENT_TEXT.lower(), self._colors(image))
        rows.close()

    def test_library_scope_icon_stays_neutral_when_checked(self):
        button = QToolButton()
        button.setCheckable(True)
        owner = SimpleNamespace(btn_scope=button)
        neutral = icons.icon("history", 16, theme.TEXT_DIM, theme.TEXT)
        for checked in (False, True, False):
            button.setChecked(checked)
            LibraryPanel._paint_scope_icon(owner)
            self.assertEqual(button.icon().cacheKey(), neutral.cacheKey())
        button.close()

    def test_scrubber_handle_and_bubble_shadow_fit_light_shell(self):
        scrub = Scrubber()
        scrub.setFixedSize(200, 32)
        scrub.set_state(50, 100)
        self._idle_hover(scrub, QPoint(150, 16))
        image = self._render(scrub)
        colors = self._colors(image)
        self.assertIn(theme.SLIDER_HANDLE_COLOR.lower(), colors)
        self.assertIn(theme.GLASS_EDGE.lower(), colors)
        shadow = image.pixelColor(150, 22)
        expected = QColor(theme.SHADOW)
        self.assertGreater(shadow.alpha(), 0, "气泡下方应画出柔和阴影")
        self.assertLessEqual(max(abs(shadow.red() - expected.red()),
                                 abs(shadow.green() - expected.green()),
                                 abs(shadow.blue() - expected.blue())), 4,
                             "气泡阴影应使用浅色外壳的石墨阴影令牌")

    def test_export_progress_uses_neutral_fill(self):
        self.assertTrue(hasattr(theme, "PROGRESS_FILL"), "缺少中性导出进度令牌")
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(50)
        bar.setFixedSize(200, 6)
        image = self._render(bar)
        self.assertEqual(theme.PROGRESS_FILL.lower(), image.pixelColor(20, 3).name())
        self.assertNotEqual(theme.ACCENT.lower(), image.pixelColor(20, 3).name())

    def test_focus_never_draws_border(self):
        self.assertFalse(hasattr(theme, "FOCUS_RING"), "焦点态不应再有任何环或边框令牌")
        sheet = theme.qss()
        focus_lines = [line for line in sheet.splitlines() if ":focus" in line]
        self.assertTrue(focus_lines)
        for line in focus_lines:
            self.assertNotIn("border", line, line)
        factories = [lambda: QSlider(Qt.Horizontal), lambda: QPushButton("按钮"),
                     QLineEdit, QComboBox, QSpinBox, lambda: QCheckBox("开关")]
        try:
            for color, label in theme.ACCENTS:
                self.app.setStyleSheet(theme.set_accent(color))
                for factory in factories:
                    with self.subTest(accent=label, control=factory.__name__):
                        widget = factory()
                        widget.setAttribute(Qt.WA_DontShowOnScreen, True)
                        widget.setFixedSize(120, 30)
                        if isinstance(widget, QSlider):
                            widget.setRange(0, 100)
                            widget.setValue(50)
                        widget.show()
                        widget.clearFocus()
                        self.app.processEvents()
                        self.assertFalse(widget.hasFocus())
                        widget.repaint()
                        before = widget.grab().toImage()
                        self.app.setActiveWindow(widget)
                        widget.activateWindow()
                        widget.setFocus()
                        self.app.processEvents()
                        self.assertTrue(widget.hasFocus(), "离屏焦点状态必须真实成立")
                        widget.repaint()
                        after = widget.grab().toImage()
                        for y in range(after.height()):
                            for x in range(after.width()):
                                if min(x, y, after.width() - 1 - x, after.height() - 1 - y) < 2:
                                    old, new = before.pixelColor(x, y), after.pixelColor(x, y)
                                    self.assertLessEqual(max(abs(old.red() - new.red()),
                                                             abs(old.green() - new.green()),
                                                             abs(old.blue() - new.blue())), 2,
                                                         "焦点不得新增外沿轮廓或边框")
                        colors = self._colors(after)
                        self.assertNotIn(theme.ACCENT.lower(), colors)
                        self.assertNotIn("#d9d3c3", colors)
                        widget.close()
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

    def test_volume_handle_stays_graphite(self):
        self.assertTrue(hasattr(theme, "SLIDER_HANDLE_COLOR"), "缺少独立滑轨把手令牌")
        self.assertNotEqual(theme.SLIDER_HANDLE_COLOR.lower(), "#ffffff")
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(0)
        slider.setFixedSize(120, 24)
        image = self._render(slider)
        colors = self._colors(image)
        self.assertIn(theme.SLIDER_HANDLE_COLOR.lower(), colors)
        self.assertNotIn("#ffffff", colors)

    def test_generated_assets_match_committed_pngs_without_writing(self):
        class CapturedImage(QImage):
            images = {}

            def save(self, path, *args, **kwargs):
                self.images[os.path.basename(path)] = QImage(self)
                return True

        expected = {"switch-off.png", "switch-on.png", "chevron-down.png",
                    "chevron-up.png", "chevron-right.png", "check.png"}
        with patch.object(make_ui_assets, "QImage", CapturedImage), \
                patch.object(make_ui_assets.os, "makedirs"), \
                patch.object(make_ui_assets.os.path, "getsize", return_value=0), \
                patch("builtins.print"):
            self.assertEqual(0, make_ui_assets.main())
        self.assertEqual(expected, set(CapturedImage.images))
        for name in sorted(expected):
            with self.subTest(asset=name):
                generated = CapturedImage.images[name]
                committed = QImage(theme._asset(name))
                self.assertFalse(committed.isNull())
                self.assertEqual(committed.size(), generated.size())
                self.assertEqual(committed, generated,
                                 "生成源与提交 PNG 漂移；请内存重绘比对后重新生成")

    def test_generated_glyphs_are_dark_graphite(self):
        for name in ("chevron-down.png", "chevron-up.png", "chevron-right.png", "check.png"):
            with self.subTest(asset=name):
                image = QImage(theme._asset(name))
                self.assertFalse(image.isNull())
                opaque = [image.pixelColor(x, y) for y in range(image.height())
                          for x in range(image.width()) if image.pixelColor(x, y).alpha() == 255]
                self.assertTrue(opaque)
                self.assertTrue(all(max(c.red(), c.green(), c.blue()) <= 96 for c in opaque))
                self.assertTrue(all(c.saturation() <= 90 for c in opaque))

    def test_tabs_remain_neutral(self):
        tabs = QTabBar()
        tabs.addTab("播放")
        tabs.addTab("媒体库")
        tabs.setCurrentIndex(0)
        tabs.setFixedSize(240, 34)
        colors = self._colors(self._render(tabs))
        self.assertNotIn(theme.ACCENT_TEXT.lower(), colors)
        tabs.close()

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
