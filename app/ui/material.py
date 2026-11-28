"""标题栏、侧栏与控制条的黑色曜石玻璃：低频环境折射 + 细噪点 + 弱受光边 + 柔和阴影。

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


_ENVIRONMENT_CACHE: dict[tuple[int, int], QPixmap] = {}
_GLASS_CACHE: dict[tuple[int, int, str], QPixmap] = {}


def _remember(cache: dict, key, value, limit: int = 8):
    cache[key] = value
    if len(cache) > limit:
        cache.pop(next(iter(cache)))


def _environment_pixmap(w: int, h: int) -> QPixmap:
    """玻璃背后的可见环境：低饱和极光带，让折射有真实内容可扭曲。"""
    key = (max(1, w), max(1, h))
    if key in _ENVIRONMENT_CACHE:
        return _ENVIRONMENT_CACHE[key]
    w, h = key
    img = QImage(w, h, QImage.Format_ARGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    base = QLinearGradient(0, 0, w, h)
    base.setColorAt(0.0, QColor(theme.ENV_TOP))
    base.setColorAt(0.50, QColor(theme.ENV_MID))
    base.setColorAt(1.0, QColor(theme.ENV_BOTTOM))
    p.fillRect(img.rect(), base)

    for cx, cy, radius, color, alpha in (
        (w * 0.10, h * 0.16, max(w, h) * 0.42, theme.ENV_GLOW_BLUE, 22),
        (w * 0.74, h * 0.10, max(w, h) * 0.38, theme.ENV_GLOW_VIOLET, 18),
        (w * 0.58, h * 0.86, max(w, h) * 0.44, theme.ENV_GLOW_TEAL, 16),
        (w * 0.96, h * 0.70, max(w, h) * 0.30, theme.GLASS_EDGE, 20),
    ):
        glow = QRadialGradient(cx, cy, max(1, radius))
        c = QColor(color)
        c.setAlpha(alpha)
        glow.setColorAt(0.0, c)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(img.rect(), glow)

    for i, (color, width, alpha) in enumerate((
        ("#82D8FF", 86, 0.04),
        ("#9FAEFF", 68, 0.03),
        ("#77E4D6", 52, 0.03),
        ("#FFFFFF", 22, 0.06),
    )):
        path = QPainterPath()
        path.moveTo(-w * 0.16, h * (0.28 + i * 0.08))
        path.cubicTo(w * 0.18, h * (0.02 + i * 0.05),
                     w * 0.60, h * (0.76 - i * 0.04),
                     w * 1.16, h * (0.30 + i * 0.05))
        for expand, opacity in ((14, 0.08), (7, 0.12), (0, 0.24)):
            pen = QPen(QColor(color), max(1, width + expand * 2))
            c = QColor(color)
            c.setAlphaF(alpha * opacity)
            pen.setColor(c)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)

    p.drawTiledPixmap(img.rect(), _noise_tile())
    p.end()
    pixmap = QPixmap.fromImage(img)
    _remember(_ENVIRONMENT_CACHE, key, pixmap)
    return pixmap


def _soften(img: QImage, factor: int) -> QImage:
    factor = max(2, int(factor))
    small = img.scaled(max(1, img.width() // factor), max(1, img.height() // factor),
                       Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return small.scaled(img.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def _warped_environment(w: int, h: int) -> QImage:
    """低成本静态折射：半分辨率采样、正弦位移，再柔焦放大。"""
    source = _soften(_environment_pixmap(w, h).toImage(), theme.GLASS_FROST_BLUR * 2)
    small = source.scaled(max(1, w // 2), max(1, h // 2),
                          Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    sw, sh = small.width(), small.height()
    warped = QImage(sw, sh, QImage.Format_ARGB32)
    strength = theme.GLASS_REFRACTION_STRENGTH
    for y in range(sh):
        for x in range(sw):
            edge_distance = min(x, y, sw - 1 - x, sh - 1 - y)
            edge = math.exp(-edge_distance / 8.0)
            amplitude = strength * (0.8 + edge * 4.2)
            dx = math.sin(y / 12.0 + 0.4) * amplitude + math.cos(x / 20.0) * amplitude * 0.32
            dy = math.cos(x / 14.0 + 0.8) * amplitude * 0.58 + math.sin(y / 24.0) * amplitude * 0.18
            sx = max(0, min(sw - 1, int(round(x + dx))))
            sy = max(0, min(sh - 1, int(round(y + dy))))
            warped.setPixel(x, y, small.pixel(sx, sy))
    return warped.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def _glass_pixmap(w: int, h: int, role: str) -> QPixmap:
    """缓存静态磨砂玻璃；指针高光单独绘制，避免每帧重算像素。"""
    key = (max(1, w), max(1, h), role)
    if key in _GLASS_CACHE:
        return _GLASS_CACHE[key]
    w, h, _role = key
    img = _warped_environment(w, h)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)

    tint = QColor(theme.GLASS_REFRACTION)
    tint.setAlpha(int((1.0 - theme.GLASS_ENVIRONMENT_MIX) * 255))
    p.fillRect(img.rect(), tint)

    vertical = QLinearGradient(0, 0, 0, h)
    vertical.setColorAt(0.0, QColor(255, 255, 255, 10))
    vertical.setColorAt(0.46, QColor(255, 255, 255, 4))
    shadow = QColor(theme.SHADOW)
    shadow.setAlpha(theme.SHADOW_ALPHA)
    vertical.setColorAt(1.0, shadow)
    p.fillRect(img.rect(), vertical)
    p.drawTiledPixmap(img.rect(), _texture_tile())

    dispersion = 12.0
    top = QLinearGradient(0, 0, 0, dispersion)
    top.setColorAt(0.0, _alpha(theme.AURORA_ACCENT, 20))
    top.setColorAt(1.0, _alpha(theme.AURORA_ACCENT, 0))
    p.fillRect(QRectF(0, 0, w, dispersion), top)
    left = QLinearGradient(0, 0, dispersion, 0)
    left.setColorAt(0.0, _alpha(theme.AURORA_ACCENT, 16))
    left.setColorAt(1.0, _alpha(theme.AURORA_ACCENT, 0))
    p.fillRect(QRectF(0, 0, dispersion, h), left)
    bottom = QLinearGradient(0, h, 0, h - dispersion)
    bottom.setColorAt(0.0, _alpha(theme.AURORA_ACCENT_SOFT, 16))
    bottom.setColorAt(1.0, _alpha(theme.AURORA_ACCENT_SOFT, 0))
    p.fillRect(QRectF(0, h - dispersion, w, dispersion), bottom)
    right = QLinearGradient(w, 0, w - dispersion, 0)
    right.setColorAt(0.0, _alpha(theme.AURORA_ACCENT_SOFT, 14))
    right.setColorAt(1.0, _alpha(theme.AURORA_ACCENT_SOFT, 0))
    p.fillRect(QRectF(w - dispersion, 0, dispersion, h), right)

    inner = 18.0
    inner_shadow = QLinearGradient(0, 0, 0, inner)
    inner_shadow.setColorAt(0.0, QColor(20, 32, 48, 16))
    inner_shadow.setColorAt(1.0, QColor(20, 32, 48, 0))
    p.fillRect(QRectF(0, 0, w, inner), inner_shadow)
    bottom_shadow = QLinearGradient(0, h - inner, 0, h)
    bottom_shadow.setColorAt(0.0, _alpha(theme.SHADOW, 0))
    bottom_shadow.setColorAt(1.0, _alpha(theme.SHADOW, theme.SHADOW_ALPHA))
    p.fillRect(QRectF(0, h - inner, w, inner), bottom_shadow)
    p.fillRect(QRectF(0, 0, w, 1), _alpha(theme.GLASS_EDGE, 36))
    p.end()

    pixmap = QPixmap.fromImage(img)
    _remember(_GLASS_CACHE, key, pixmap)
    return pixmap


def _paint_specular(p: QPainter, body: QRectF,
                    pointer: tuple[float, float] | None) -> None:
    """窄而斜的动态高光，不再用大面积白色光晕。"""
    center = _pointer_point(pointer, body)
    span = max(body.width(), body.height())
    dx, dy = span * 0.34, span * 0.22
    streak = QLinearGradient(center.x() - dx, center.y() - dy,
                             center.x() + dx, center.y() + dy)
    streak.setColorAt(0.0, QColor(255, 255, 255, 0))
    streak.setColorAt(0.48, QColor(255, 255, 255, theme.GLASS_SPECULAR_ALPHA))
    streak.setColorAt(0.56, QColor(255, 255, 255, theme.GLASS_SPECULAR_ALPHA // 2))
    streak.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(body, streak)


def paint_environment(w: QWidget) -> None:
    """把与玻璃内部一致的环境光画到根表面。"""
    p = QPainter(w)
    p.drawPixmap(w.rect(), _environment_pixmap(w.width(), w.height()))
    p.end()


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
    """在 w 上画一层柔焦 Aurora Glass。

    role: ``"title"`` / ``"controls"`` / ``"side"``。静态折射与磨砂缓存，
    指针只绘制窄高光，避免每帧重算整面像素。
    """
    p = QPainter(w)
    r = w.rect()
    if role in ("title", "controls"):
        body = r.adjusted(0, 0, 0, -1 if role == "title" else 0)
    else:
        body = r.adjusted(1, 0, 0, 0)
    if body.width() <= 0 or body.height() <= 0:
        p.end()
        return
    p.drawPixmap(body.topLeft(), _glass_pixmap(body.width(), body.height(), role))
    _paint_specular(p, body, pointer)
    p.end()


def paint_card(w: QWidget, pointer: tuple[float, float] | None = None) -> None:
    """画不透明圆角柔焦玻璃；外部柔影仍由调用方的 QGraphicsDropShadowEffect 提供。"""
    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing, True)
    body = w.rect().adjusted(1, 1, -1, -1)
    if body.width() <= 0 or body.height() <= 0:
        p.end()
        return
    path = QPainterPath()
    path.addRoundedRect(QRectF(body), 24, 24)
    p.setClipPath(path)
    p.drawPixmap(body.topLeft(), _glass_pixmap(body.width(), body.height(), "card"))
    _paint_specular(p, body, pointer)
    p.setClipping(False)
    p.setPen(QPen(_alpha(theme.GLASS_EDGE, 40), 1))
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
