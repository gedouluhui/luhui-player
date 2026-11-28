"""标题栏、侧栏与控制条的浅色玻璃材质：多层渐变 + 细噪点 + 受光边 + 柔和阴影。

为什么是自绘而不是真正的 DWM Mica/Acrylic：那两条路都要求顶层窗口
`WA_TranslucentBackground`（整窗逐像素透明）。而 mpv 是用 `--wid` 挂进来的**原生子窗口**，
顶层一旦进入 layered/透明合成，子窗口的画面上不上屏就不再由 Qt 保证——黑屏是这类改动
的常见下场。加上验收纪律不许开前台窗口，DWM 合成的实际效果也就没法目检。
所以这里取可控的等价物：渐变、噪点、内阴影全在 Qt 的绘制体系里，Win10/11 表现一致，
视频区仍是一块纯黑，不碰任何窗口合成路径。

约定：
  · 表面**不透明**：渐变第一站 alpha=255，噪点只改 1–3 级亮度，不引入穿透。
  · 只画该让出的那一两行：标题栏留出底部分隔线、侧栏留出左侧发丝线，
    QSS 画的那两根线原样露着，不在这里重描一遍（两处都描会在高 DPI 下发虚）。
"""
from __future__ import annotations

import math
import random

from PyQt5.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt
from PyQt5.QtGui import (QColor, QImage, QLinearGradient, QPainter, QPainterPath,
                         QPen, QPixmap, QRadialGradient)
from PyQt5.QtWidgets import QWidget

from . import theme

_TILE: QPixmap | None = None
_FLOW: QPixmap | None = None
_TEXTURE: QPixmap | None = None


def _noise_tile() -> QPixmap:
    """128×128 的细噪点瓦片：固定种子，alpha 2–4，只轻微打散渐变 banding。"""
    global _TILE
    if _TILE is not None:
        return _TILE
    size = 128
    rnd = random.Random(0x6D696361)      # "mica"：同一台机器每次启动纹理一致
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    for y in range(size):
        for x in range(size):
            v = rnd.random()
            if v < 0.34:
                img.setPixelColor(x, y, QColor(255, 255, 255, rnd.randint(2, 4)))
            elif v < 0.68:
                img.setPixelColor(x, y, QColor(0, 0, 0, rnd.randint(2, 4)))
    _TILE = QPixmap.fromImage(img)
    return _TILE


def _flow_tile() -> QPixmap:
    """低频 Aurora 正弦带：模拟折射位移的色相流向，不采样桌面。"""
    global _FLOW
    if _FLOW is not None:
        return _FLOW
    size = 128
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    for y in range(size):
        for x in range(size):
            wave = (math.sin(x * 0.105 + math.sin(y * 0.052) * 1.8)
                    * math.cos(y * 0.082 - x * 0.027))
            alpha = 2 + int((wave + 1.0) * 1.5)
            color = QColor(theme.AURORA_ACCENT_SOFT if wave >= 0 else theme.AURORA_ACCENT)
            color.setAlpha(alpha)
            img.setPixelColor(x, y, color)
    _FLOW = QPixmap.fromImage(img)
    return _FLOW


def _texture_tile() -> QPixmap:
    """把细噪点与低频带预合成一张瓦片，减少每帧整面 blit。"""
    global _TEXTURE
    if _TEXTURE is None:
        img = _flow_tile().toImage()
        p = QPainter(img)
        p.drawTiledPixmap(QRectF(0, 0, img.width(), img.height()), _noise_tile())
        p.end()
        _TEXTURE = QPixmap.fromImage(img)
    return _TEXTURE


def _alpha(color: str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def _pointer_point(pointer: tuple[float, float] | None, body: QRectF) -> QPointF:
    """把归一化指针限制在材质矩形内；None 使用安静的左上受光位。"""
    if pointer is None:
        x, y = 0.24, 0.16
    else:
        x, y = pointer
    x = max(0.0, min(1.0, float(x)))
    y = max(0.0, min(1.0, float(y)))
    return QPointF(body.left() + body.width() * x,
                   body.top() + body.height() * y)


def _set_local_pointer(w: QWidget, pos: QPointF | QPoint) -> None:
    """记录归一化局部坐标；零尺寸表面没有可用坐标系。"""
    width, height = w.width(), w.height()
    if width <= 0 or height <= 0:
        pointer = None
    else:
        pointer = (max(0.0, min(1.0, pos.x() / width)),
                   max(0.0, min(1.0, pos.y() / height)))
    if pointer != getattr(w, "_pointer", None):
        w._pointer = pointer
        w.update()


def _clear_local_pointer(w: QWidget) -> None:
    if getattr(w, "_pointer", None) is not None:
        w._pointer = None
        w.update()


class _PointerTracker(QObject):
    """观察子控件的移动，不接管它们的事件。

    按钮/滑块会消费自己的鼠标事件；仅在父面上等 Qt 上浮会让高光在控件上停住。
    这里给后代装观察器并始终返回 False，既覆盖整面，也不改变按钮原有行为。
    ChildAdded 让侧栏后来插入的面板与行自动纳入追踪。
    """

    def __init__(self, owner: QWidget):
        super().__init__(owner)
        self._owner = owner

    def eventFilter(self, watched, event):
        if event.type() == QEvent.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                for widget in [child, *child.findChildren(QWidget)]:
                    widget.setMouseTracking(True)
                    widget.installEventFilter(self)
        elif (event.type() == QEvent.MouseMove
              and watched is not self._owner and isinstance(watched, QWidget)):
            # PyQt5 在事件过滤器里对 localPos(QPointF) 调 mapTo 会触发原生
            # fail-fast；整数 QPoint 路径在同一 Qt 版本上稳定。
            _set_local_pointer(self._owner, watched.mapTo(self._owner, event.pos()))
        return False


def _enable_pointer_tracking(w: QWidget) -> None:
    w._pointer: tuple[float, float] | None = None
    w.setMouseTracking(True)
    tracker = _PointerTracker(w)
    w._pointer_tracker = tracker
    w.installEventFilter(tracker)


def paint_surface(w: QWidget, role: str,
                  pointer: tuple[float, float] | None = None) -> None:
    """在 w 上画一层不透明 Aurora Glass。

    role: ``"title"`` / ``"controls"`` / ``"side"``。``pointer`` 使用归一化坐标，
    缺省为左上受光位，因此 TitleBar、ControlsBar 与 Surface 的旧调用保持兼容。
    """
    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing, False)
    r = w.rect()
    if role in ("title", "controls"):
        # 标题栏最后一行留给 QSS 分隔线；控制条占满整个材质矩形。
        body = r.adjusted(0, 0, 0, -1 if role == "title" else 0)
    else:
        # 第一列留给 QSS 的 border-left。
        body = r.adjusted(1, 0, 0, 0)
    if body.width() <= 0 or body.height() <= 0:
        p.end()
        return

    # 角色只改变中间站的亮度，主轴始终是 GLASS_REFRACTION → GLASS_BOTTOM。
    g = QLinearGradient(0, body.top(), 0, body.bottom())
    g.setColorAt(0.0, QColor(theme.GLASS_REFRACTION))
    g.setColorAt(0.38 if role == "side" else 0.46, QColor(theme.GLASS_TOP))
    g.setColorAt(1.0, QColor(theme.GLASS_BOTTOM))
    p.fillRect(body, g)

    # 细噪点与低频 Aurora 正弦带预合成一张瓦片，减少每帧整面 blit。
    p.drawTiledPixmap(body, _texture_tile())

    # 左上第二光源：偏冷的轮廓光，和指针暖白高光分开。
    span = max(body.width(), body.height())
    rim = QRadialGradient(body.left(), body.top(), span * 0.92)
    rim.setColorAt(0.0, QColor(220, 235, 255, 82))
    rim.setColorAt(0.45, QColor(220, 235, 255, 24))
    rim.setColorAt(1.0, QColor(220, 235, 255, 0))
    p.fillRect(body, rim)

    # 宽而柔的指针高光：中心保留一小片完整令牌色，向外连续衰减。
    center = _pointer_point(pointer, body)
    specular = QRadialGradient(center, span * 0.78)
    specular.setColorAt(0.0, QColor(theme.GLASS_SPECULAR))
    specular.setColorAt(0.10, QColor(theme.GLASS_SPECULAR))
    soft = QColor(theme.GLASS_SPECULAR)
    soft.setAlpha(150)
    specular.setColorAt(0.42, soft)
    specular.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(body, specular)

    # 14px 窄边缘色散：上/左主蓝、下/右辅蓝，边缘处最高约 23% alpha。
    # 只做确定性的 SourceOver 混色，不位移背景、不降低主体的 alpha=255。
    dispersion = 14.0
    top = QLinearGradient(0, body.top(), 0, body.top() + dispersion)
    top.setColorAt(0.0, _alpha(theme.AURORA_ACCENT, 58))
    top.setColorAt(1.0, _alpha(theme.AURORA_ACCENT, 0))
    p.fillRect(QRectF(body.left(), body.top(), body.width(), dispersion), top)

    left_dispersion = QLinearGradient(body.left(), 0, body.left() + dispersion, 0)
    left_dispersion.setColorAt(0.0, _alpha(theme.AURORA_ACCENT, 58))
    left_dispersion.setColorAt(1.0, _alpha(theme.AURORA_ACCENT, 0))
    p.fillRect(QRectF(body.left(), body.top(), dispersion, body.height()), left_dispersion)

    bottom = QLinearGradient(0, body.bottom(), 0, body.bottom() - dispersion)
    bottom.setColorAt(0.0, _alpha(theme.AURORA_ACCENT_SOFT, 50))
    bottom.setColorAt(1.0, _alpha(theme.AURORA_ACCENT_SOFT, 0))
    p.fillRect(QRectF(body.left(), body.bottom() - dispersion,
                      body.width(), dispersion), bottom)

    right = QLinearGradient(body.right(), 0, body.right() - dispersion, 0)
    right.setColorAt(0.0, _alpha(theme.AURORA_ACCENT_SOFT, 50))
    right.setColorAt(1.0, _alpha(theme.AURORA_ACCENT_SOFT, 0))
    p.fillRect(QRectF(body.right() - dispersion, body.top(),
                      dispersion, body.height()), right)

    # 14–22px 内缘压暗，给玻璃一点厚度；底部阴影仍画在材质矩形内部。
    edge = 22 if role == "side" else 18
    left = QLinearGradient(body.left(), 0, body.left() + edge, 0)
    left.setColorAt(0.0, QColor(30, 45, 62, 26))
    left.setColorAt(1.0, QColor(30, 45, 62, 0))
    p.fillRect(QRectF(body.left(), body.top(), edge, body.height()), left)
    right = QLinearGradient(body.right(), 0, body.right() - edge, 0)
    right.setColorAt(0.0, QColor(30, 45, 62, 18))
    right.setColorAt(1.0, QColor(30, 45, 62, 0))
    p.fillRect(QRectF(body.right() - edge, body.top(), edge, body.height()), right)

    shadow_h = min(30.0, float(body.height()))
    shadow = QLinearGradient(0, body.bottom() - shadow_h, 0, body.bottom())
    shadow_color = QColor(theme.SHADOW)
    shadow_color.setAlpha(theme.SHADOW_ALPHA + 12)
    shadow.setColorAt(0.0, _alpha(theme.SHADOW, 0))
    shadow.setColorAt(1.0, shadow_color)
    p.fillRect(QRectF(body.left(), body.bottom() - shadow_h,
                      body.width(), shadow_h), shadow)

    # 1–2px 亮上边缘：最后画，保证不受下方阴影削弱。
    p.fillRect(QRectF(body.left(), body.top(), body.width(), 1.5),
               QColor(theme.GLASS_EDGE))
    p.end()


def paint_card(w: QWidget, pointer: tuple[float, float] | None = None) -> None:
    """画不透明圆角欢迎卡：玻璃底、指针高光、边缘色散与内阴影。

    卡片外部柔影仍由调用方的 QGraphicsDropShadowEffect 提供；这里画的是卡片
    自身的内阴影，避免玻璃看起来像一张贴在背景上的平面白底。
    """
    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing, True)
    body = w.rect().adjusted(1, 1, -1, -1)
    if body.width() <= 0 or body.height() <= 0:
        p.end()
        return
    path = QPainterPath()
    path.addRoundedRect(QRectF(body), 24, 24)
    p.setClipPath(path)

    g = QLinearGradient(body.left(), body.top(), body.left(), body.bottom())
    g.setColorAt(0.0, QColor(theme.GLASS_REFRACTION))
    g.setColorAt(0.46, QColor(theme.GLASS_TOP))
    g.setColorAt(1.0, QColor(theme.GLASS_BOTTOM))
    p.fillRect(body, g)
    p.drawTiledPixmap(body, _texture_tile())

    span = max(body.width(), body.height())
    rim = QRadialGradient(body.left(), body.top(), span * 0.9)
    rim.setColorAt(0.0, QColor(220, 235, 255, 70))
    rim.setColorAt(1.0, QColor(220, 235, 255, 0))
    p.fillRect(body, rim)

    center = _pointer_point(pointer, body)
    specular = QRadialGradient(center, span * 0.7)
    specular.setColorAt(0.0, QColor(theme.GLASS_SPECULAR))
    specular.setColorAt(0.12, QColor(theme.GLASS_SPECULAR))
    soft = QColor(theme.GLASS_SPECULAR)
    soft.setAlpha(145)
    specular.setColorAt(0.46, soft)
    specular.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(body, specular)

    edge = 12.0
    for vertical, start, end, color in (
        (True, body.top(), body.top() + edge, theme.AURORA_ACCENT),
        (False, body.left(), body.left() + edge, theme.AURORA_ACCENT),
        (True, body.bottom(), body.bottom() - edge, theme.AURORA_ACCENT_SOFT),
        (False, body.right(), body.right() - edge, theme.AURORA_ACCENT_SOFT),
    ):
        dispersion = (QLinearGradient(body.left(), start, body.left(), end)
                      if vertical else
                      QLinearGradient(start, body.top(), end, body.top()))
        dispersion.setColorAt(0.0, _alpha(color, 48))
        dispersion.setColorAt(1.0, _alpha(color, 0))
        p.fillRect(body, dispersion)

    inner = 26.0
    top_shadow = QLinearGradient(0, body.top(), 0, body.top() + inner)
    top_shadow.setColorAt(0.0, QColor(30, 45, 62, 24))
    top_shadow.setColorAt(1.0, QColor(30, 45, 62, 0))
    p.fillRect(QRectF(body.left(), body.top(), body.width(), inner), top_shadow)
    bottom_shadow = QLinearGradient(0, body.bottom(), 0, body.bottom() - inner)
    shadow = QColor(theme.SHADOW)
    shadow.setAlpha(theme.SHADOW_ALPHA)
    bottom_shadow.setColorAt(0.0, shadow)
    bottom_shadow.setColorAt(1.0, _alpha(theme.SHADOW, 0))
    p.fillRect(QRectF(body.left(), body.bottom() - inner,
                      body.width(), inner), bottom_shadow)

    p.setClipping(False)
    p.setPen(QPen(QColor(255, 255, 255, 170), 1))
    p.drawPath(path)
    p.end()


class Surface(QWidget):
    """一块自绘材质的普通容器（侧栏用）；其余行为与 QWidget 相同。"""

    def __init__(self, parent=None, role: str = "side"):
        super().__init__(parent)
        self._role = role
        # 子类默认不画 QSS 背景/边框；侧栏那条左侧发丝线与底色交给样式画，
        # 材质只覆盖它让出的区域（见 paint_surface 的 adjusted）。
        self.setAttribute(Qt.WA_StyledBackground, True)
        _enable_pointer_tracking(self)

    def paintEvent(self, _ev):          # noqa: N802 — Qt 命名
        paint_surface(self, self._role, self._pointer)

    def mouseMoveEvent(self, ev):       # noqa: N802 — Qt 命名
        _set_local_pointer(self, ev.localPos())
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):           # noqa: N802 — Qt 命名
        _clear_local_pointer(self)
        super().leaveEvent(ev)
