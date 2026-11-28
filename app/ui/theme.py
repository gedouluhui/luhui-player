"""设计令牌与全局样式（黑色曜石玻璃 + 冷灰文字 + Aurora 信号色）。

视觉目标是一块安静的 Native 媒体界面，让视频画面成为主体：

  · 表面层用近黑石墨、低透明玻璃渐变、细噪点和弱蓝色边缘光表达材质；
  · 文字层用冷白与冷灰，主次清楚，不使用刺眼纯白；
  · 信号层使用固定 Aurora 蓝：主操作、时间轴与音量同色相但不同亮度；
  · 键盘焦点不画环、不画边框，只轻微改变填充或把手尺寸。

三条容易踩的规矩，都在这文件里踩过：
  1. QSS 的注释只认 /* */，写 # 会被当成一个 ID 选择器，解析器从那一行起放弃整张表
     ——表现是"主题静默失效、控件回到 Fusion 默认灰"，比报错更难查。
  2. 主色必须在运行时生效：qss() 里的 {ACCENT} 是**构建字符串那一刻**的模块全局值，
     所以 set_accent() 要先改全局再重新生成并 setStyleSheet，光改配置文件没用。
  3. 由 2 派生：qss() 整段是 f-string，所以**注释里也不能出现裸的花括号**
     （写 "QScrollBar:vertical{background:...}" 会被当成替换字段，import 就 NameError）。
     要引用规则就只写选择器名，或者把花括号写成 {{ }}。
"""
from __future__ import annotations

import os
import sys
import weakref
from dataclasses import dataclass

from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPalette

# ---- 表面 ----
IS_LIGHT = False
BG = "#07080A"            # 黑曜石底：与视频暗部同族，播放器不突出
BG_DEEP = "#0B0C0F"       # 标题栏/控制条：再深一档
BG_RAISE = "#111419"      # 抬起的面板（菜单、提示、空状态回执）
BG_HOVER = "#181C22"
BG_ACTIVE = "#222731"
BORDER = "#303743"
BORDER_SOFT = "#1D222A"
SIDEBAR_BG = "#0C0E12"

# ---- 文字 ----
TEXT = "#E6E8EC"          # 冷白：正文与标题，不使用纯白
TEXT_DIM = "#9AA3AF"      # 次要：读数、说明、未选中页签
# 更弱：占位、禁用、拖拽提示；在选中底上也保持 4.5:1 以上。
TEXT_FAINT = "#8A93A0"

# ---- 信号 ----
AURORA_ACCENT = "#0A84FF"         # Aurora 主蓝：玻璃色散与主操作色相基准
AURORA_ACCENT_SOFT = "#5AC8FA"    # Aurora 辅蓝：下/右边缘色散
ACCENT_DEFAULT = "#8BC9A3"      # 芦荟绿：用户选择面，不改 Aurora 信号
DANGER = "#C43D3D"
OK = "#2F7D55"

# 主操作三态都从 Aurora 主蓝压深，白字对最亮的受光端仍有 4.58:1。
# 它们是渐变端点，不是整块纯蓝：qss() 用 HOVER → FILL 形成玻璃明暗层。
PRIMARY_FILL = "#0066D6"
PRIMARY_FILL_HOVER = "#0A72E8"
PRIMARY_FILL_DOWN = "#0056BD"
PRIMARY_INK = "#FFFFFF"

# “打开文件 / 导出”这类主操作使用石墨玻璃，不再与播放键的 Aurora 蓝争夺注意力。
ACTION_FILL = "#2F3640"
ACTION_FILL_HOVER = "#3A424E"
ACTION_FILL_DOWN = "#262C34"
ACTION_INK = "#F2F4F7"
ACTION_BORDER = "rgba(255, 255, 255, 18)"

# 选择色的可选值：设置页从这一份取，别在 UI 里另抄一遍色号。
# 六支只派生文本选择等用户选择面；Aurora 信号与主操作不随这些身份色改变。
ACCENTS: tuple[tuple[str, str], ...] = (
    ("#8BC9A3", "芦荟"),
    ("#D2B27C", "香槟"),
    ("#8FB3D9", "雾蓝"),
    ("#C99AAE", "藕荷"),
    ("#A79BD9", "鸢尾"),
    ("#B9BDB4", "石墨"),
)

# 上一版的六支主色：老配置里存的是这些值。迁移到同色相的新档，而不是让用户
# 打开设置页看见"当前 #4C8DFF"这种像坏了一样的兜底项。
LEGACY_ACCENTS: dict[str, str] = {
    "#4C8DFF": "#8FB3D9",
    "#7C5CFF": "#A79BD9",
    "#12B886": "#8BC9A3",
    "#F76707": "#D2B27C",
    "#ED6A9C": "#C99AAE",
    "#A6ABB8": "#B9BDB4",
}


def normalize_accent(color: str) -> str:
    """老色号 → 这一版同色相的档位；非老色号原样返回。"""
    key = str(color or "").strip().upper()
    return LEGACY_ACCENTS.get(key, str(color or ""))


def is_accent(color: str) -> bool:
    """能不能当主色用：既要在预设里，也要 QColor 认。"""
    c = normalize_accent(color)
    return any(str(c).upper() == v.upper() for v, _ in ACCENTS) and QColor(c).isValid()

# 用户选择色只派生选择面；Aurora 信号 token 固定，六档用户色不能把时间轴带离主操作色系。
ACCENT = ACCENT_DEFAULT          # 用户选择色：文本选中等选择面
ACCENT_FILL = "#4E705B"          # 用户色当**底色**铺白字用
ACCENT_FILL_HOVER = "#567B64"
ACCENT_FILL_DOWN = "#48694F"
ACCENT_TEXT = "#6AB8FF"          # 固定 Aurora 信号色：深色底上保持高对比

# 参数控件不与主操作抢注意力：音量填充是压暗的蓝灰，把手/开关/导出进度保持中性层。
# 双极滑轨仍覆盖为透明，只有普通/音量滑轨的已填充段使用这份 Aurora 蓝灰。
SLIDER_FILL = "#728196"          # 同色相低明度蓝灰，对轨道 3.02:1
SLIDER_HANDLE_COLOR = "#C9CFD8"
SLIDER_HANDLE_HOVER = "#E1E5EA"
SLIDER_HANDLE_DOWN = "#AEB5BF"
SWITCH_FILL = "#3D4147"          # 深色中性玻璃轨道
SWITCH_FILL_FOCUS = "#383C42"
PROGRESS_FILL = "#7A8592"        # 导出进度用冷灰，不冒充品牌状态

# 玻璃材质：不依赖真正的窗口透明合成，避免 mpv 原生子窗口黑屏。
ENV_TOP = "#0B0D11"
ENV_MID = "#161B22"
ENV_BOTTOM = "#0A0C10"
ENV_GLOW_BLUE = "#2F6F9F"
ENV_GLOW_TEAL = "#1F5F5A"
ENV_GLOW_VIOLET = "#4A4670"
GLASS_TOP = "#171A20"
GLASS_BOTTOM = "#0B0D11"
GLASS_REFRACTION = "#12161C"      # 黑玻璃的折射底
GLASS_SPECULAR = "#C9D8EA"        # 高光色，实际 alpha 很低
GLASS_EDGE = "#AFC4DC"            # 弱蓝色上边缘受光
GLASS_HIGHLIGHT = "rgba(255, 255, 255, 40)"
GLASS_BORDER = "rgba(255, 255, 255, 20)"
GLASS_ENVIRONMENT_MIX = 0.52
GLASS_FROST_BLUR = 5
GLASS_REFRACTION_STRENGTH = 0.35
GLASS_SPECULAR_ALPHA = 16
HAIRLINE = "rgba(255, 255, 255, 10)"
FOCUS_FILL = "rgba(255, 255, 255, 18)"
SHADOW = "#000000"
SHADOW_ALPHA = 80

RADIUS = {"window": 20, "panel": 20, "card": 14, "chip": 10, "pill": 999}

# 滑轨尺寸：稍厚的槽与更清楚的把手更像原生系统控件。
GROOVE_H = 4
SLIDER_HANDLE = 14

# 布尔项的开关（轨道的宽高 + 描边）。轨道尺寸必须和 packaging/make_ui_assets.py 里
# 画把手用的 SW_W/SW_H 同一对数：那两张 PNG 是"整条轨道内容区"的画布，Qt 把 image 缩放
# 进内容区时按等比铺，两边数字一旦不同，把手就会偏心或被裁。
SWITCH_W, SWITCH_H, SWITCH_BORDER = 38, 22, 1


@dataclass
class Metrics:
    title_h = 54
    bar_h = 84
    scrub_h = 32
    side_w = 300
    btn = 36
    btn_s = 30
    gutter = 18
    big_play = 48


M = Metrics()

# 三套字体。Qt 的 QSS 认 CSS 字体栈，QFont 不认——代码里自绘的地方用下面三个
# 构造函数拿同一族，别在委托里再抄一遍字体名（抄了就会和样式表漂开）。
FONT_UI = '"Noto Sans SC", "Microsoft YaHei UI", "Segoe UI Variable Text", sans-serif'
FONT_DISPLAY = '"Noto Serif SC", "Source Han Serif SC", "Noto Serif CJK SC", serif'
FONT_MONO = '"Cascadia Mono", "Consolas", "Lucida Console", monospace'


def _qfont(families: list[str], px: int, weight: int = 400) -> QFont:
    f = QFont()
    f.setFamilies(families)
    f.setPixelSize(int(px))
    f.setWeight(int(weight))
    return f


def font_ui(px: int, weight: int = 400) -> QFont:
    return _qfont(["Noto Sans SC", "Microsoft YaHei UI", "Segoe UI Variable Text"], px, weight)


def font_display(px: int, weight: int = 500) -> QFont:
    return _qfont(["Noto Serif SC", "Source Han Serif SC"], px, weight)


def font_mono(px: int, weight: int = 400) -> QFont:
    return _qfont(["Cascadia Mono", "Consolas", "Lucida Console"], px, weight)


def _lin(hexs: str) -> float:
    """相对亮度（WCAG 定义：逐通道 gamma 线性化后加权）。"""
    c = QColor(hexs)
    ch = []
    for v in (c.redF(), c.greenF(), c.blueF()):
        ch.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def contrast(fg: str, bg: str) -> float:
    """两色对比度（1~21）。放在主题这边而不是只放测试里，是因为**派生令牌要用同一把尺**：
    set_accent 按对比度往下找填充色、往上找文字色，检查用的又是另一套算法的话，
    "算出来达标"和"检查说达标"会各说各话。"""
    a, b = _lin(fg), _lin(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


WHITE = "#FFFFFF"
FILL_REST = 5.2     # 主色当**底色**铺白字时，静态档要的余量
FILL_HOVER = 4.5    # 悬停亮一档之后不许跌破的线
TEXT_MIN = 4.5      # 主色当**文字**用时要求的对比（按它最常落的那块底 BG_ACTIVE 算）


def _fit_fill(accent: str) -> tuple[str, str]:
    """(静态填充, 悬停填充)：从用户选的主色出发，往**深**走到达标为止。

    为什么不直接把主色铺上去再写白字：主色是"身份色"，六预设里有三支铺白字
    只有 2.7~3.6:1，12px 的字压在上面就是"看得见有东西、看不清写的什么"。
    往深走而不是往浅走，是因为要保住的是**色相**：加深只是把亮度压下去，
    换成补色或加黑洗成灰会让六种主题色看起来像同一个。
    """
    c = QColor(accent)
    for _ in range(40):
        if contrast(WHITE, c.name()) >= FILL_REST:
            break
        c = c.darker(106)
    rest = c.name()
    h = QColor(rest)
    for _ in range(40):
        nxt = h.lighter(105)
        if contrast(WHITE, nxt.name()) < FILL_HOVER:
            break
        h = nxt
    return rest, h.name()


def _fit_text(accent: str, bg: str = BG_ACTIVE) -> str:
    """主色当文字/细线用：浅底往深走，深底往亮走，直到达到正文对比度。"""
    c = QColor(accent)
    light_bg = _lin(bg) > 0.5
    for _ in range(40):
        if contrast(c.name(), bg) >= TEXT_MIN:
            break
        c = c.darker(108) if light_bg else c.lighter(108)
    return c.name()


# 危险色的三份用途，和主色那几份是同一个道理（见 `set_accent`）：
# `DANGER` 是**身份色**——关闭按钮 hover 那整块底铺白字；
# `DANGER_DOWN` 是按下档（同一色相压深，否则按下和悬停看起来一样）；
# `DANGER_TEXT` 是**读得清**那一份——快捷键冲突红字、滤镜被内核扔掉的警告行。
DANGER_DOWN = QColor(DANGER).darker(116).name()
DANGER_TEXT = _fit_text(DANGER, BG_RAISE)


def switch_path(on: bool) -> str:
    """开关把手图片在盘上的路径（正斜杠，QSS 认这个）；文件不在则返回空串。

    QSS 一旦点名 `QCheckBox::indicator`，Qt 就不画原生那一样东西了，而 QSS 里画自己的
    图形只有 `image: url(盘上的文件)` 一条路。开关必须**两张**：把手要"关在左、开在右"，
    而 QSS 没有把 image 在 indicator 里左右挪的写法，所以左右两颗分别由
    `packaging/make_ui_assets.py` 画在各自画布上。
    """
    return _asset("switch-on.png" if on else "switch-off.png")


def _bundle_base() -> str:
    """只读资源根：源码运行时是项目根，打包后是 sys._MEIPASS（onedir 的 _internal/）。

    不能拿 `__file__` 往上跳：冻结后模块 __file__ 指向哪一层由打包器决定，
    而 _MEIPASS 是 Qt 资源与 fonts/ui 图片共同的、有保证的根。
    """
    if getattr(sys, "frozen", False):
        return os.path.abspath(getattr(sys, "_MEIPASS", "")
                              or os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _asset(name: str) -> str:
    path = os.path.normpath(os.path.join(_bundle_base(), "packaging", "assets", "ui", name))
    return path.replace("\\", "/") if os.path.isfile(path) else ""


# 随包字体：界面在没装 Noto 的机器上会退回微软雅黑/通用衬线，字号与字重都对不上。
# 字体是 SIL OFL 1.1，允许随应用分发（许可证放在同目录 OFL.txt）。
_FONT_FILES: tuple[tuple[str, str], ...] = (
    ("Noto Sans SC", "NotoSansSC-Regular.otf"),
    ("Noto Sans SC", "NotoSansSC-Medium.otf"),
    ("Noto Sans SC", "NotoSansSC-Bold.otf"),
    ("Noto Serif SC", "NotoSerifSC-Regular.ttf"),
    ("Noto Serif SC", "NotoSerifSC-Medium.ttf"),
)


def install_fonts() -> int:
    """把随包字体注册进 Qt；返回真正新注册的文件数。

    先按家族整体判断：本机已装该族时，同一族的所有字重都不再注册——既省启动时解析
    50MB 字体，也避免"应用里只有 Regular、标题的 Medium/Bold 被合成出来"。
    打包机上通常没有 Noto，就会把三个字重 + 衬线变量字体全装上。
    单个字体坏掉不许把窗口带倒——界面退回字体栈里的后备族仍可读。
    """
    have = set(QFontDatabase().families())
    groups: dict[str, list[str]] = {}
    for family, filename in _FONT_FILES:
        groups.setdefault(family, []).append(filename)
    added = 0
    root = os.path.join(_bundle_base(), "packaging", "assets", "fonts")
    for family, names in groups.items():
        if family in have:
            continue
        for filename in names:
            path = os.path.join(root, filename)
            if not os.path.isfile(path):
                continue
            try:
                if QFontDatabase.addApplicationFont(path) >= 0:
                    added += 1
            except Exception:
                pass
    return added


def _img_decl(path: str) -> str:
    """把裸路径拼成一条 QSS 声明；路径为空就返回空串（宁可不画把手也不把主题带崩）。"""
    return f'image: url("{path}");' if path else ""


def palette() -> QPalette:
    """给 Qt 自己画的零碎准备一份深色调色板。

    为什么 QSS 之外还要这一份：下拉框与自旋框的箭头、焦点框、占位文字、列表选中高亮，
    走的是 **QPalette**，QSS 点不到它们。不覆盖就会出现"深色界面里混着浅色主题的零件"。
    """
    pal = QPalette()
    put = pal.setColor
    put(QPalette.Window, QColor(BG))
    put(QPalette.Base, QColor(BG_RAISE))
    put(QPalette.AlternateBase, QColor(BG_HOVER))
    put(QPalette.ToolTipBase, QColor(BG_ACTIVE))
    put(QPalette.ToolTipText, QColor(TEXT))
    put(QPalette.Text, QColor(TEXT))
    put(QPalette.WindowText, QColor(TEXT))
    put(QPalette.Button, QColor(BG_RAISE))
    put(QPalette.ButtonText, QColor(TEXT))
    put(QPalette.BrightText, QColor(WHITE))
    put(QPalette.Highlight, QColor(ACCENT_FILL))
    put(QPalette.HighlightedText, QColor(WHITE))
    put(QPalette.Link, QColor(ACCENT_TEXT))
    put(QPalette.PlaceholderText, QColor(TEXT_FAINT))
    for grp in (QPalette.Disabled,):
        put(grp, QPalette.Text, QColor(TEXT_FAINT))
        put(grp, QPalette.WindowText, QColor(TEXT_FAINT))
        put(grp, QPalette.ButtonText, QColor(TEXT_FAINT))
    return pal


def install(app, accent: str) -> None:
    """装配层唯一该记的三步：随包字体、深色调色板、主色样式表。"""
    install_fonts()
    sheet = set_accent(str(accent))          # 先改令牌
    app.setPalette(palette())               # 再让调色板读到改过的 ACCENT_FILL
    app.setStyleSheet(sheet)


# 主色是**全局令牌**，而 QSS 只管得了样式表能画到的那一半：QIcon 的像素、自绘文字、
# inline stylesheet 都不在它的管辖内。设置页换色时逐个去问每个控件"你刷新了吗"很容易
# 漏（漏了就是"只有底色变了"）；这里反过来让关心主色的控件登记一个回调。
# 绑定方法用弱引用：窗口/控件销毁后钩子自动作废，不许把整棵 QObject 树吊在模块级。
_ACCENT_HOOKS: list[tuple[str, object]] = []


def on_accent(fn) -> None:
    """登记"主色变了"的回调（无参）。同一个对象重复登记不会去重，登记方自己保证一次。"""
    try:
        ref = weakref.WeakMethod(fn)
    except TypeError:
        _ACCENT_HOOKS.append(("strong", fn))
    else:
        _ACCENT_HOOKS.append(("weak", ref))


def notify_accent() -> None:
    """主色落地之后叫一遍所有登记过的回调；单个回调炸了不许影响别家。"""
    alive: list[tuple[str, object]] = []
    for kind, ref in list(_ACCENT_HOOKS):
        fn = ref() if kind == "weak" else ref
        if fn is None:
            continue
        alive.append((kind, ref))
        try:
            fn()
        except Exception:
            pass
    _ACCENT_HOOKS[:] = alive


def set_accent(color: str) -> str:
    """改用户选择色并返回新的全局样式表；调用方负责 app.setStyleSheet(返回值)。

    ACCENT/ACCENT_FILL 跟随用户选择；ACCENT_TEXT 是固定 Aurora 信号，不随六档用户色漂移。
    主操作与音量因此始终同色相，而选择面仍保留用户的身份色。
    """
    global ACCENT, ACCENT_FILL, ACCENT_FILL_HOVER, ACCENT_FILL_DOWN
    color = normalize_accent(color)
    c = QColor(color or ACCENT_DEFAULT)
    if not c.isValid():
        c = QColor(ACCENT_DEFAULT)
    ACCENT = c.name()
    ACCENT_FILL, ACCENT_FILL_HOVER = _fit_fill(ACCENT)
    # 按下档从填充档**往深**走一档：Qt 的 QSS 没有 darken()，六档主色各自压深才是
    # "同一色相、按下去更实"；直接复用 HOVER 会让按下看起来像悬停。
    ACCENT_FILL_DOWN = QColor(ACCENT_FILL).darker(108).name()
    return qss()


def qss() -> str:
    sw_off = _img_decl(switch_path(False))
    sw_on = _img_decl(switch_path(True))
    chevron_down = _img_decl(_asset("chevron-down.png"))
    chevron_up = _img_decl(_asset("chevron-up.png"))
    chevron_right = _img_decl(_asset("chevron-right.png"))
    check = _img_decl(_asset("check.png"))
    glass = (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, "
             f"stop:0 {GLASS_TOP}, stop:1 {GLASS_BOTTOM})")
    shell = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
             "stop:0 #101319, stop:1 #07080A)")
    glass_soft = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                  "stop:0 rgba(255, 255, 255, 18), stop:1 rgba(255, 255, 255, 6))")
    primary = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
               f"stop:0 {PRIMARY_FILL_HOVER}, stop:0.55 {PRIMARY_FILL_HOVER}, "
               f"stop:1 {PRIMARY_FILL})")
    primary_hover = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                     f"stop:0 {PRIMARY_FILL_HOVER}, stop:0.55 {PRIMARY_FILL_HOVER}, "
                     f"stop:1 {QColor(PRIMARY_FILL).lighter(110).name()})")
    primary_down = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                    f"stop:0 {PRIMARY_FILL_DOWN}, stop:0.55 {PRIMARY_FILL_DOWN}, "
                    f"stop:1 {QColor(PRIMARY_FILL_DOWN).darker(105).name()})")
    primary_focus = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                     f"stop:0 {PRIMARY_FILL_HOVER}, stop:0.55 {PRIMARY_FILL}, "
                     f"stop:1 {PRIMARY_FILL_DOWN})")
    action = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
              f"stop:0 {ACTION_FILL_HOVER}, stop:0.55 {ACTION_FILL_HOVER}, "
              f"stop:1 {ACTION_FILL})")
    action_hover = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                    f"stop:0 {ACTION_FILL_HOVER}, stop:0.55 {ACTION_FILL_HOVER}, "
                    f"stop:1 {QColor(ACTION_FILL).lighter(108).name()})")
    action_down = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                   f"stop:0 {ACTION_FILL_DOWN}, stop:0.55 {ACTION_FILL_DOWN}, "
                   f"stop:1 {QColor(ACTION_FILL_DOWN).darker(104).name()})")
    action_focus = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                    f"stop:0 {ACTION_FILL_HOVER}, stop:0.55 {ACTION_FILL}, "
                    f"stop:1 {ACTION_FILL_DOWN})")
    return f"""
* {{ outline: none; font-family: {FONT_UI}; }}
QWidget {{ color: {TEXT}; font-size: 13px; background: transparent; }}
QToolTip {{
    background: {glass}; color: {TEXT}; border: 1px solid {HAIRLINE};
    padding: 7px 11px; border-radius: {RADIUS['chip']}px; font-size: 12px;
}}
/* 根节点不写 border-radius：无边框窗口的客户区被 chrome 扩到整个窗口矩形，
   圆角由 DWM 在窗口层裁（见 ui/chrome.py），CSS 再画一层只会和 DWM 的半径打架。 */
#Root {{ background: {shell}; border: 1px solid {HAIRLINE}; }}
#TitleBar {{ background: {glass}; border-bottom: 1px solid {HAIRLINE}; }}
#DragRegion {{ background: transparent; }}
/* 品牌字与当前片名：品牌是"这家店叫什么"，片名是"现在在放什么"。
   两者中间隔一条竖向发丝线——不是装饰，是让两个信息不粘成一个长句。 */
#BrandTitle {{ color: {TEXT}; font-size: 12px; font-weight: 600; letter-spacing: 1.4px; }}
#BrandSep {{ background: {BORDER}; }}
#NowTitle {{ color: {TEXT_DIM}; font-size: 12px; letter-spacing: .2px; }}
#AppTitle {{ color: {TEXT_DIM}; font-size: 12px; letter-spacing: .3px; }}
/* 表单行的标题（「画面比例」「旋转」「左右镜像」……）：这一行**在讲什么**，是这一行的主信息，
   所以走正文色＋正文号。 */
#RowLabel {{ color: {TEXT}; font-size: 13px; }}
/* 状态读数（「滤镜链：format、hflip」「A-B：未设置」）：报的是内核**现在**怎样，
   和「这一项叫什么」的行标题不是一类信息。 */
#Status {{ color: {TEXT_DIM}; font-size: 13px; }}
#DocTitle {{ color: {TEXT}; font-size: 14px; font-weight: 600; letter-spacing: .2px; }}
/* 对话框里真正的那行标题：比页内小标题大一档，和副标题（HeroHint）成对出现。 */
#DialogTitle {{ color: {TEXT}; font-size: 18px; font-weight: 600; letter-spacing: .2px; }}
/* 夹在控件行里的说明词（「帧率」）：只做定位，不和行标题争字号。 */
#InlineLabel {{ color: {TEXT_DIM}; font-size: 12px; }}
/* 对话框标题下的那一行解释：比 HeroHint 亮一档。它是"这一页怎么用"，
   不是空状态里可有可无的脚注；12px 的 faint 灰在大屏上读起来很吃力。 */
#DialogHint {{ color: {TEXT_DIM}; font-size: 12px; letter-spacing: .2px; }}
#PathEdit {{ font-family: {FONT_MONO}; font-size: 12px; }}
/* 对话框自己铺底：通用那条 `QWidget {{ background: transparent; }}` 只管子控件，
   顶层对话框不点名的话，那块背板靠的是 Qt 拿**调色板**填的后备缓冲。 */
QDialog {{ background: {BG}; }}
#ControlsBar {{ background: {glass}; border-top: 1px solid {HAIRLINE}; }}
#ChromeHost {{ background: {glass}; }}
#TimeCode {{ color: {TEXT_DIM}; font-family: {FONT_MONO}; font-size: 12px; letter-spacing: .2px; }}
#Scrubber {{ background: transparent; }}
#EmptyPage {{ background: {BG}; }}
#WelcomeCard {{
    background: {glass}; border: 1px solid {HAIRLINE}; border-radius: 24px;
}}
/* 空状态上那句"这次为什么没放起来"：一条窄窄的回执，不是报错弹窗。 */
#EmptyNotice {{ color: {TEXT_DIM}; font-size: 12px; background: {BG_RAISE};
                border: 1px solid {HAIRLINE}; border-left: 2px solid {ACCENT_TEXT};
                border-radius: {RADIUS['card']}px; padding: 10px 14px; }}
/* 侧栏是一整块连续玻璃面：面板自己不再各画一个带框的盒子。 */
#Sidebar {{ background: {glass}; border-left: 1px solid {HAIRLINE}; }}
#Panel {{ background: transparent; border: none; }}
#PanelTitle {{ color: {TEXT}; font-size: 15px; font-weight: 600; letter-spacing: .2px; }}
#PanelCount {{ color: {TEXT_FAINT}; font-size: 11px; font-family: {FONT_MONO};
              background: {BG_HOVER}; border-radius: {RADIUS['pill']}px; padding: 2px 8px; }}
/* 分组间距写在标签自己身上，而不是布局里插一条 addSpacing：统计页整段隐藏时，
   插进去的固定空白不会跟着藏，页面上会留下一条 60px 的"没有内容的缝"。 */
#SectionTitle {{ color: {TEXT_DIM}; font-size: 11px; font-weight: 600; letter-spacing: 1.5px;
                padding-top: 12px; }}
#EmptyTitle {{ color: {TEXT}; font-size: 15px; font-weight: 600; letter-spacing: .2px; }}
/* 首屏是功能性空状态，不是营销落地页：Native 字体、紧凑标题、单一玻璃卡片。 */
#Eyebrow {{ color: {TEXT_FAINT}; font-size: 10px; font-weight: 600; letter-spacing: 2px; }}
#HeroTitle {{ color: {TEXT}; font-family: {FONT_UI}; font-size: 30px; font-weight: 600;
              letter-spacing: -.4px; }}
#HeroSub {{ color: {TEXT_DIM}; font-size: 13px; letter-spacing: 0px; }}
#HeroHint {{ color: {TEXT_FAINT}; font-size: 11px; letter-spacing: .4px; }}
/* 侧栏各页共用的滚动区：viewport 是 Qt 内部造的 QWidget，靠上面那条通用 QWidget
   规则匹配不稳，所以点名给它透明底＋无边框。滚动条不必单独上色——全局那一条
   已经把槽画成透明、把手画成低对比的发丝，压在连续侧栏面上不会切出一根浅柱。 */
#TweakScroll, #StatsScroll, #TransformScroll, #AudioEqScroll {{ background: transparent; border: none; }}
#TweakScroll > QWidget, #StatsScroll > QWidget, #TransformScroll > QWidget,
#AudioEqScroll > QWidget {{ background: transparent; }}
/* 统计页的读数：右对齐、等宽数字，避免一秒一刷时整列左右跳动 */
#StatValue {{ color: {TEXT}; font-size: 12px; font-family: {FONT_MONO}; }}
/* 页签：安静的文字导航，选中态是一块半透明玻璃胶囊，而不是彩色下划线。 */
#SidebarTabs {{ background: transparent; border: none; }}
#TabBtn {{ background: transparent; border: none; border-radius: {RADIUS['chip']}px;
          color: {TEXT_FAINT}; font-size: 12px; font-weight: 500; padding: 9px 0px 8px; }}
#TabBtn:hover {{ color: {TEXT}; background: {glass_soft}; }}
#TabBtn:checked {{ color: {TEXT}; background: rgba(255, 255, 255, 22); }}
#TabBtn:focus {{ background: {FOCUS_FILL}; color: {TEXT}; }}
/* 列表与网格的条目底由自绘委托负责（播放列表行、媒体库卡片）。QSS 只清理默认的
   选中块/左边框，否则它会从圆角卡片边上戳出来。 */
QListWidget, QListView {{ background: transparent; border: none; color: {TEXT}; font-size: 13px; }}
#LibraryGrid::item {{ padding: 0px; border: none; background: transparent; color: {TEXT_DIM}; }}
#LibraryGrid::item:hover, #LibraryGrid::item:selected {{ background: transparent; border: none; }}
#PlaylistList::item {{ padding: 0px; border: none; background: transparent; }}
#PlaylistList::item:hover, #PlaylistList::item:selected {{ background: transparent; border: none; }}
#CaptionBtn {{ background: transparent; border: none; border-radius: 8px; color: {TEXT_DIM}; }}
#CaptionBtn:hover {{ background: {glass_soft}; color: {TEXT}; }}
#CaptionBtn:pressed {{ background: {BG_ACTIVE}; color: {TEXT}; }}
#CloseBtn:hover {{ background: {DANGER}; color: #FFFFFF; }}
#CloseBtn:pressed {{ background: {DANGER_DOWN}; color: #FFFFFF; }}
#ToolBtn {{ background: transparent; border: none; border-radius: {RADIUS['chip']}px; color: {TEXT_DIM}; }}
#ToolBtn:hover {{ background: {glass_soft}; color: {TEXT}; }}
#ToolBtn:pressed {{ background: {BG_ACTIVE}; }}
#ToolBtn:checked {{ background: rgba(255, 255, 255, 22); color: {TEXT}; }}
#ToolBtn:focus {{ background: {FOCUS_FILL}; color: {TEXT}; }}
#ToolBtn:disabled {{ color: {TEXT_FAINT}; }}
/* 主播放键：整条控制条唯一一块 Aurora 蓝玻璃实心。 */
#BigPlay {{ background: {primary}; border: none; border-radius: {M.big_play // 2}px;
           color: {PRIMARY_INK}; }}
#BigPlay:hover {{ background: {primary_hover}; }}
#BigPlay:focus {{ background: {primary_focus}; }}
#BigPlay:pressed {{ background: {primary_down}; }}
#BigPlay:disabled {{ background: {BG_HOVER}; color: {TEXT_FAINT}; }}
/* 数值读数：半透明玻璃胶囊，不排成一列亮白方块。 */
#Chip {{ background: rgba(255, 255, 255, 18); border: 1px solid {HAIRLINE};
        border-radius: {RADIUS['chip']}px; color: {TEXT}; font-family: {FONT_MONO}; font-size: 12px;
        padding: 2px 8px; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(255, 255, 255, 32); border-radius: 3px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(255, 255, 255, 56); }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 6px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: rgba(255, 255, 255, 32); border-radius: 3px; min-width: 28px; }}
QScrollBar::handle:horizontal:hover {{ background: rgba(255, 255, 255, 56); }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; border: none; }}
QLineEdit {{
    background: rgba(255, 255, 255, 18); border: 1px solid {HAIRLINE}; border-radius: {RADIUS['chip']}px;
    padding: 8px 12px; color: {TEXT}; selection-background-color: {ACCENT_FILL};
    selection-color: {WHITE};
}}
QLineEdit:hover {{ border-color: rgba(255, 255, 255, 24); background: rgba(255, 255, 255, 18); }}
QLineEdit:focus {{ background: rgba(255, 255, 255, 30); }}
/* 媒体库/播放列表的搜索框是**胶囊**：它不是"填一个值"，是"在筛这一页"。 */
#SearchField {{ border-radius: {RADIUS['pill']}px; padding: 7px 14px; }}
/* 下拉：值本身是正文（TEXT），不是灰提示；右侧留出 26px 给那枚矢量小箭头。
   没有箭头时它看起来和只读文本框一模一样——"这里能点开"这件事不能只靠悬停才发现。 */
QComboBox {{
    background: rgba(255, 255, 255, 18); border: 1px solid {HAIRLINE}; border-radius: {RADIUS['chip']}px;
    padding: 7px 26px 7px 11px; color: {TEXT}; font-size: 12px; min-height: 20px;
}}
QComboBox:hover {{ border-color: rgba(255, 255, 255, 24); background: rgba(255, 255, 255, 18); }}
QComboBox:focus {{ background: rgba(255, 255, 255, 30); }}
/* 媒体库「最近播放」档会把排序锁上：它是过滤而不是排序，留着能点等于撒谎。
   颜色必须点名，否则 QSS 里那条 `color: TEXT` 会盖过 QPalette 的禁用色。 */
QComboBox:disabled {{ color: {TEXT_FAINT}; background: rgba(255, 255, 255, 8);
                     border-color: {HAIRLINE}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ {chevron_down} width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {BG_RAISE}; border: 1px solid {HAIRLINE}; border-radius: {RADIUS['chip']}px;
    color: {TEXT}; padding: 4px; outline: none;
}}
QComboBox QAbstractItemView::item {{
    min-height: 28px; padding: 2px 10px; border-radius: 6px;
}}
QComboBox QAbstractItemView::item:selected {{ background: rgba(255, 255, 255, 18); color: {TEXT}; }}
QPushButton {{
    background: rgba(255, 255, 255, 8); border: 1px solid {HAIRLINE}; border-radius: {RADIUS['chip']}px;
    padding: 9px 20px; color: {TEXT}; font-weight: 500;
}}
QPushButton:hover {{ background: rgba(255, 255, 255, 18); border-color: rgba(255, 255, 255, 20); }}
QPushButton:focus {{ background: {FOCUS_FILL}; }}
QPushButton:pressed {{ background: {BG_ACTIVE}; }}
QPushButton#Ghost {{ background: rgba(255, 255, 255, 8); border: 1px solid {HAIRLINE}; color: {TEXT_DIM}; }}
QPushButton#Ghost:hover {{ background: rgba(255, 255, 255, 22); color: {TEXT}; }}
QPushButton#Ghost:pressed {{ background: {BG_ACTIVE}; color: {TEXT}; }}
QPushButton#Primary {{ background: {action}; border: 1px solid {ACTION_BORDER};
                       color: {ACTION_INK}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {action_hover}; border-color: rgba(255, 255, 255, 28); }}
QPushButton#Primary:focus {{ background: {action_focus}; }}
QPushButton#Primary:pressed {{ background: {action_down}; border-color: rgba(255, 255, 255, 20); }}
/* 主按钮的禁用档必须点名 id：`QPushButton:disabled` 的特异度低于 `#Primary`。 */
QPushButton#Primary:disabled {{ background: {BG_HOVER}; border-color: {BORDER}; color: {TEXT_FAINT}; }}
/* 页脚/页头的小命令：比正文按钮矮一档，仍保留描边，和"读数胶囊"不是同一种东西。 */
QPushButton#PageAction {{
    background: rgba(255, 255, 255, 10); border: 1px solid {HAIRLINE}; border-radius: {RADIUS['chip']}px;
    padding: 5px 12px; color: {TEXT_DIM}; font-size: 12px; font-weight: 500;
}}
QPushButton#PageAction:hover {{ background: rgba(255, 255, 255, 18); border-color: rgba(255, 255, 255, 24); color: {TEXT}; }}
QPushButton#PageAction:pressed {{ background: {BG_ACTIVE}; }}
QPushButton#PageAction:disabled {{ background: rgba(255, 255, 255, 6); border-color: {HAIRLINE}; color: {TEXT_FAINT}; }}
QCheckBox, QRadioButton {{ spacing: 8px; color: {TEXT}; }}
/* 布尔项是一颗开关，不是打勾的方框。两态各用一张 PNG（把手在左/在右）。 */
QCheckBox::indicator {{ width: {SWITCH_W}px; height: {SWITCH_H}px;
                       border-radius: {SWITCH_H // 2}px; border: {SWITCH_BORDER}px solid {HAIRLINE};
                       background: {BG_HOVER}; {sw_off} }}
QCheckBox::indicator:checked {{ background: {SWITCH_FILL}; border: {SWITCH_BORDER}px solid rgba(255, 255, 255, 18);
                               {sw_on} }}
QCheckBox::indicator:hover {{ border-color: rgba(255, 255, 255, 32); }}
QCheckBox:focus::indicator {{ background: rgba(255, 255, 255, 30); }}
QCheckBox::indicator:checked:focus {{ background: {SWITCH_FILL_FOCUS}; }}
QCheckBox::indicator:checked:hover {{ border-color: rgba(255, 255, 255, 40); }}
QPushButton:disabled, QCheckBox:disabled, QRadioButton:disabled {{ color: {TEXT_FAINT}; }}
/* 禁用态不该是一块更亮的实心片：那会让「改键」「取消」这些不能点的按钮
   比能点的描边按钮更抢眼。留一道极淡的边、底色全透，退到背景里。 */
QPushButton:disabled {{ background: rgba(255, 255, 255, 6); border-color: {HAIRLINE}; }}
QCheckBox::indicator:disabled {{ background: {BG_RAISE}; border: {SWITCH_BORDER}px solid {BORDER_SOFT}; }}
QSpinBox, QDoubleSpinBox {{
    background: rgba(255, 255, 255, 18); border: 1px solid {HAIRLINE}; border-radius: {RADIUS['chip']}px;
    padding: 5px 24px 5px 11px; color: {TEXT}; font-family: {FONT_MONO}; font-size: 12px;
    selection-background-color: {ACCENT_FILL};
}}
QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: rgba(255, 255, 255, 24); background: rgba(255, 255, 255, 18); }}
QSpinBox:focus, QDoubleSpinBox:focus {{ background: rgba(255, 255, 255, 30); }}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; width: 20px; background: transparent; border: none;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ {chevron_up} width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ {chevron_down} width: 10px; height: 10px; }}
/* 导出进度条：只要一根 4px 的细轨，不画边框、不画百分比文字。 */
QProgressBar {{ background: {BG_HOVER}; border: none; border-radius: 2px; text-align: center; }}
QProgressBar::chunk {{ background: {PROGRESS_FILL}; border-radius: 2px; }}
/* 横向把手的实际高度 = groove 高 + 2×|上下 margin|。 */
QSlider::groove:horizontal {{ height: {GROOVE_H}px; background: {BORDER}; border-radius: {GROOVE_H // 2}px; }}
QSlider::sub-page:horizontal {{ background: {SLIDER_FILL}; border-radius: {GROOVE_H // 2}px; }}
QSlider::handle:horizontal {{
    width: {SLIDER_HANDLE}px;
    height: {SLIDER_HANDLE}px;
    margin: -{(SLIDER_HANDLE - GROOVE_H) // 2}px 0; border-radius: {SLIDER_HANDLE // 2}px;
    background: {SLIDER_HANDLE_COLOR};
}}
QSlider::handle:horizontal:hover {{ background: {SLIDER_HANDLE_HOVER}; }}
QSlider::handle:horizontal:pressed {{ background: {SLIDER_HANDLE_DOWN}; }}
QSlider:focus::handle:horizontal {{
    width: {SLIDER_HANDLE + 2}px;
    height: {SLIDER_HANDLE + 2}px;
    margin: -{(SLIDER_HANDLE + 2 - GROOVE_H) // 2}px 0;
}}
/* 双极滑轨：零点在中间，两侧不铺主色——值为 0 时半根彩色轨道会被读成"已经加了一半"。 */
QSlider#BipSlider::sub-page:horizontal, QSlider#BipSlider::add-page:horizontal {{ background: transparent; }}
QSlider#BipSlider::groove:horizontal {{ height: {GROOVE_H}px; background: {BORDER}; border-radius: {GROOVE_H // 2}px; }}
QMenu {{ background: {glass}; border: 1px solid {HAIRLINE}; padding: 7px;
         border-radius: {RADIUS['panel']}px; min-width: 164px; }}
/* 左内边距不能按"离菜单边"来读：Qt 还会先让出 14px 的勾选列，34px 叠上去
   会让字从 56px 处才开始，短菜单看着像被推到了右边。18px 落在勾选列之后 ~7px。 */
QMenu::item {{ padding: 8px 30px 8px 18px; border-radius: 7px; color: {TEXT}; font-size: 13px; }}
QMenu::item:selected {{ background: rgba(255, 255, 255, 18); }}
QMenu::item:checked {{ color: {ACCENT_TEXT}; }}
QMenu::item:disabled {{ color: {TEXT_FAINT}; }}
QMenu::separator {{ height: 1px; background: {BORDER_SOFT}; margin: 6px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 11px; }}
QMenu::indicator:checked {{ {check} }}
QMenu::right-arrow {{ {chevron_right} width: 12px; height: 12px; right: 11px; }}
QGroupBox {{ border: 1px solid {HAIRLINE}; background: rgba(255, 255, 255, 10); border-radius: {RADIUS['panel']}px;
            margin-top: 14px; padding-top: 8px; color: {TEXT_DIM}; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; }}
QTabBar::tab {{ background: transparent; padding: 8px 16px; color: {TEXT_DIM};
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {BORDER}; }}
QPlainTextEdit, QTextEdit {{ background: {BG_RAISE}; border: 1px solid {HAIRLINE};
                            border-radius: {RADIUS['card']}px; color: {TEXT_DIM};
                            selection-background-color: {ACCENT_FILL}; selection-color: {WHITE}; }}
/* 快捷键表：表头与行底保持在同一套浅色玻璃语言里。 */
QTableView, QTableWidget {{ background: {BG_RAISE}; alternate-background-color: {BG_HOVER};
                          border: 1px solid {BORDER_SOFT}; border-radius: {RADIUS['card']}px;
                          gridline-color: {BORDER_SOFT}; color: {TEXT};
                          selection-background-color: {BG_ACTIVE}; selection-color: {TEXT}; }}
QTableView::item, QTableWidget::item {{ padding: 5px 9px; border: none; }}
QTableView::item:selected, QTableWidget::item:selected {{ background: {BG_ACTIVE}; color: {TEXT}; }}
QHeaderView::section {{ background: {BG_DEEP}; color: {TEXT_DIM}; border: none;
                        border-bottom: 1px solid {BORDER}; padding: 8px 10px;
                        font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QTableCornerButton::section {{ background: {BG_DEEP}; border: none; }}
QAbstractScrollArea::corner {{ background: transparent; }}
"""
