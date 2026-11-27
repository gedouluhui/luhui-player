# -*- coding: utf-8 -*-
"""快捷键守卫：焦点控件自己处理的键，不允许窗口快捷键再触发一次。"""
from __future__ import annotations

from PyQt5.QtCore import QEvent, QObject
from PyQt5.QtWidgets import QApplication

from . import keymap

_GUARD: "ShortcutGuard | None" = None


def install() -> "ShortcutGuard | None":
    """每个应用只装一个守卫，避免多窗口测试/二级窗口累积失效过滤器。"""
    global _GUARD
    app = QApplication.instance()
    if app is None:
        return None
    if _GUARD is None:
        _GUARD = ShortcutGuard(app)
        app.installEventFilter(_GUARD)
    return _GUARD


class ShortcutGuard(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.ShortcutOverride:
            focus = QApplication.focusWidget()
            if focus is not None and keymap.focused_widget_owns_key(focus, event.key()):
                event.accept()
                return True
        return super().eventFilter(obj, event)
