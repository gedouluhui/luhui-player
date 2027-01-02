# -*- coding: utf-8 -*-
"""LuHui播放器 2.0.0 商用级离线回归（不依赖 mpv / ffmpeg / 真实图形桌面）。

覆盖：
  A 版本一致性与发行文件契约
  B HDR/色域/直通/独占/源码直通 可调表、白名单与启动参数
  C GLSL 画质增强白名单/路径约束/热切确认/缺失文件诚实失败
  D 内嵌文本字幕候选判定与工坊对话框/主窗路由
  E 默认应用 Capabilities 纯函数、UserChoice 零触碰、HKCU 临时子树往返
  F Inno Setup 脚本安全/语法/语言包/扩展名覆盖
  G 便携包校验器与确定性 ZIP（合成夹具）
  H 商业许可审计工具分类与退出码（合成夹具）
  I 单实例管道 UserAccessOption、M3U/PLS 展开、启动几何补偿竞态
  J 设置页默认应用按钮（monkeypatch，绝不写真实注册表）

用法：python tests/test_commercial_v2.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest.mock as mock

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

# 必须在 import app.config 之前隔离用户数据目录（DATA_DIR 在导入期求值）
TMP_DATA = tempfile.mkdtemp(prefix="luhui-v2-offline-")
os.environ["LUHUI_DATA"] = TMP_DATA
os.environ["GELU_DATA"] = TMP_DATA

FAILS: list[str] = []
TOTAL = 0
CLEANUP_DIRS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    global TOTAL
    TOTAL += 1
    print(("[PASS] " if ok else "[FAIL] ") + name + (f" ｜ {detail}" if detail else ""), flush=True)
    if not ok:
        FAILS.append(name)
    return bool(ok)


def read(rel: str) -> str:
    try:
        with open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


# ============ 应用内导入（全部在隔离数据目录之后） ============
from PyQt5.QtWidgets import QApplication  # noqa: E402
from PyQt5.QtNetwork import QLocalServer  # noqa: E402
from PyQt5.QtCore import QObject, pyqtSignal  # noqa: E402

from app import config as cfgmod  # noqa: E402
from app import main as appmain  # noqa: E402
from app import openwith  # noqa: E402
from app.engine import gif as gifmod  # noqa: E402
from app.engine import player as playermod  # noqa: E402
from app.engine import shaders, tweaks  # noqa: E402
from app.ui import gif_dialog as gifdlgmod  # noqa: E402
from app.ui.settings_dialog import SettingsDialog  # noqa: E402

APP = QApplication.instance() or QApplication([])


def test_a_versions() -> None:
    check("A1 APP_VERSION=2.0.0 且与便携版本资源/app.manifest/安装器/README 一致",
          cfgmod.APP_VERSION == "2.0.0"
          and "filevers=(2, 0, 0, 0)" in read("packaging/portable_version.txt")
          and 'version="2.0.0.0"' in read("packaging/app.manifest")
          and '#define AppVersion "2.0.0"' in read("packaging/installer.iss")
          and "2.0.0" in read("README.md"))
    b = read("packaging/build_portable.py")
    check("A2 构建器版本锚定 2.0.0 且必备清单含 shader/许可/SOURCE 戳",
          'APP_VERSION = "2.0.0"' in b
          and "_internal/packaging/assets/shaders/detail.glsl" in b
          and "licenses/GPL-3.0.txt" in b
          and "SOURCE-STAMP.json" in b)
    check("A3 仓库内随车许可全文与源码说明齐备",
          all(os.path.getsize(os.path.join(ROOT, "licenses", n)) > 400 for n in
              ("GPL-3.0.txt", "LGPL-3.0.txt", "LGPL-2.1.txt", "GPL-2.0.txt",
               "OFL-1.1.txt", "PSF-Python.txt"))
          and os.path.isfile(os.path.join(ROOT, "SOURCE.txt"))
          and "不是 LGPL" in read("THIRD_PARTY_NOTICES.md")
          and "zhongfly/mpv-winbuild" in read("SOURCE.txt"))
    check("A4 文档无个人绝对路径泄漏（ci_leak_scan 规则）",
          "Users" not in read("docs/commercial-release.md").replace("当前用户", ""),
          "docs/commercial-release.md 不得写盘符用户目录")


def test_b_tweaks() -> None:
    tone_vals = [v for v, _t in tweaks.TONE_MAPPING.options]
    check("B1 tone-mapping 含 4 个实测可热切现代 HDR 曲线",
          all(v in tone_vals for v in ("bt.2390", "bt.2446a", "st2094-40", "st2094-10")),
          f"opts={tone_vals}")
    gamut_vals = [v for v, _t in tweaks.GAMUT_MAPPING.options]
    check("B2 gamut-mapping 含 desaturate/darken/clip（实测可热切）",
          all(v in gamut_vals for v in ("desaturate", "darken", "clip")), f"opts={gamut_vals}")
    check("B3 新增 TARGET_COLORSPACE / AUDIO_SPDIF / AUDIO_EXCLUSIVE 入表",
          tweaks.spec("target-colorspace-hint") is tweaks.TARGET_COLORSPACE
          and tweaks.spec("audio-spdif") is tweaks.AUDIO_SPDIF
          and tweaks.spec("audio-exclusive") is tweaks.AUDIO_EXCLUSIVE)
    d = tweaks.defaults()
    check("B3b 默认值：直通 auto / 独占 False / 源码直通 空串",
          d.get("target_colorspace_hint") == "auto"
          and d.get("audio_exclusive") is False and d.get("audio_spdif") == "")
    check("B4 枚举白名单：audio-spdif 非法串（含换行/选项注入）回落默认空串",
          tweaks.mpv_value(tweaks.AUDIO_SPDIF, "ac3,eac3") == "ac3,eac3"
          and tweaks.mpv_value(tweaks.AUDIO_SPDIF, "--script=x\nbad") == ""
          and tweaks.mpv_value(tweaks.TARGET_COLORSPACE, "bogus") == "auto")
    check("B5 same_value：布尔回报兼容 + audio-spdif 空串/列表归一",
          tweaks.same_value(tweaks.TARGET_COLORSPACE, "yes", True) is True
          and tweaks.same_value(tweaks.TARGET_COLORSPACE, "no", False) is True
          and tweaks.same_value(tweaks.TARGET_COLORSPACE, "auto", "auto") is True
          and tweaks.same_value(tweaks.AUDIO_SPDIF, "", "") is True
          and tweaks.same_value(tweaks.AUDIO_SPDIF, "", []) is True
          and tweaks.same_value(tweaks.AUDIO_SPDIF, "ac3,eac3", "ac3,eac3") is True
          and tweaks.same_value(tweaks.AUDIO_SPDIF, "ac3,eac3", "") is False)
    cfg = {"audio_exclusive": True, "audio_spdif": "ac3,eac3", "target_colorspace_hint": "yes",
           "shader_preset": "off"}
    args = tweaks.startup_args(cfg)
    check("B6 启动参数带独占/源码直通/HDR 直通且不含换行",
          "--audio-exclusive=yes" in args and "--audio-spdif=ac3,eac3" in args
          and "--target-colorspace-hint=yes" in args
          and all("\n" not in a and "\r" not in a for a in args),
          f"tail={args[-4:]}")
    bad_cfg = {"audio_spdif": "x\n--script=evil", "target_colorspace_hint": "evil"}
    args_bad = tweaks.startup_args(bad_cfg)
    check("B7 脏配置启动参数回落默认档，不注入额外选项",
          "--audio-spdif=" in args_bad and "--target-colorspace-hint=auto" in args_bad
          and all("evil" not in a for a in args_bad))


def test_c_shaders() -> None:
    detail = shaders.resolve_files("detail")
    crisp = shaders.resolve_files("crisp")
    check("C1 白名单档位解析到仓内随包 .glsl",
          shaders.resolve_files("off") == [] and len(detail) == 1 and len(crisp) == 1
          and detail[0].endswith("detail.glsl") and os.path.isfile(detail[0])
          and "双边引导" in read("app/engine/shaders.py"))
    check("C2 路径穿越/未知档位/None 一律拒绝",
          shaders.resolve_files("../../windows/win.ini") == []
          and shaders.resolve_files("detail/../crisp") == []
          and shaders.resolve_files("") == [] and shaders.resolve_files(None) == [])
    empty_dir = tempfile.mkdtemp(prefix="luhui-no-shader-")
    CLEANUP_DIRS.append(empty_dir)
    check("C3 缺失目录返回空（诚实缺文件）",
          shaders.resolve_files("detail", assets_dir=empty_dir) == []
          and shaders.startup_args({"shader_preset": "detail"}, assets_dir=empty_dir) == [])
    check("C4 pid_from_list：空=off、预设匹配、外部列表=None、垃圾=None",
          shaders.pid_from_list([]) == "off"
          and shaders.pid_from_list(detail) == "detail"
          and shaders.pid_from_list(["C:/some/custom.glsl"]) is None
          and shaders.pid_from_list("nonsense") is None
          and shaders.pid_from_list(None) is None)
    args = shaders.startup_args({"shader_preset": "detail"})
    check("C5 启动参数追加 --glsl-shaders=<绝对路径>，非法档位不发参数",
          len(args) == 1 and args[0].startswith("--glsl-shaders=")
          and args[0].endswith("detail.glsl")
          and shaders.startup_args({"shader_preset": "../../evil"}) == [])

    class FakePlayer(QObject):
        sig_info = pyqtSignal(dict)

        def __init__(self, running: bool):
            super().__init__()
            self.running = running
            self.cfg = cfgmod.Config(os.path.join(TMP_DATA, "shader_cfg.json"))
            self.reqs: list[list] = []
            self._props_lock = __import__("threading").RLock()
            self._props = {"glsl-shaders": []}
            self.next_get = None

        def _req(self, cmd, timeout=3.0):
            self.reqs.append(list(cmd))
            return None

        def get(self, name, default=None):
            return self.next_get

    fp = FakePlayer(False)
    msg, ok = shaders.apply(fp, "crisp", persist=True)
    check("C6 内核未起：记入配置、返回成功提示，不发 IPC",
          ok and fp.cfg["shader_preset"] == "crisp" and fp.reqs == [] and "播放后生效" in msg)
    fr = FakePlayer(True)
    fr.next_get = list(crisp)
    emitted = []
    fr.sig_info.connect(lambda d: emitted.append(d))
    msg2, ok2 = shaders.apply(fr, "crisp", persist=True)
    check("C7 内核运行：change-list set → 读回一致才落配置/缓存/广播",
          ok2 and fr.reqs and fr.reqs[0][:3] == ["change-list", "glsl-shaders", "set"]
          and fr.cfg["shader_preset"] == "crisp"
          and fr._props["glsl-shaders"] == list(crisp)
          and emitted and emitted[-1].get("glsl-shaders") == list(crisp))
    fm = FakePlayer(True)
    fm.cfg["shader_preset"] = "off"
    fm.next_get = []                     # 内核拒绝/未生效
    msg3, ok3 = shaders.apply(fm, "detail", persist=True)
    check("C8 内核回报不一致：返回失败、不谎报落配置",
          not ok3 and fm.cfg["shader_preset"] == "off" and "未确认" in msg3)
    fmiss = FakePlayer(True)
    msg4, ok4 = shaders.apply(fmiss, "detail", persist=True, assets_dir=empty_dir)
    check("C9 着色器文件缺失：失败且不下发任何 IPC",
          not ok4 and "缺失" in msg4 and fmiss.reqs == []
          and fmiss.cfg["shader_preset"] != "detail")
    fo = FakePlayer(True)
    fo.next_get = []
    msg5, ok5 = shaders.apply(fo, "off", persist=True)
    check("C10 关闭档：clr 命令且读回空列表成功",
          ok5 and fo.reqs and fo.reqs[0][:3] == ["change-list", "glsl-shaders", "clr"]
          and fo.cfg["shader_preset"] == "off")


def test_d_subtitles() -> None:
    tr_ext = [{"type": "sub", "id": 1, "selected": True, "external": True,
               "external-filename": "C:/x/a.srt", "codec": "subrip", "ff-index": 2}]
    tr_embedded = [
        {"type": "video", "id": 1, "selected": True},
        {"type": "audio", "id": 1, "selected": True},
        {"type": "sub", "id": 1, "selected": True, "external": False,
         "lang": "chi", "codec": "subrip", "ff-index": 2},
        {"type": "sub", "id": 2, "selected": False, "external": False,
         "title": "English", "codec": "ass", "ff-index": 3},
    ]
    info = gifmod.embedded_sub_info(tr_embedded)
    check("D1 内嵌文本轨：优先用 ff-index 精确流映射",
          info is not None and info["map"] == "0:2" and info["label"] == "chi"
          and info["codec"] == "subrip")
    no_ff = [{k: v for k, v in t.items() if k != "ff-index"} for t in tr_embedded]
    info2 = gifmod.embedded_sub_info(no_ff)
    check("D2 无 ff-index 回退按非外挂 sub 序号（0:s:<N>）",
          info2 is not None and info2["map"] == "0:s:0", f"got={info2}")
    second = [dict(t) for t in tr_embedded]
    second[2]["selected"] = False
    second[3]["selected"] = True
    second = [{k: v for k, v in t.items() if k != "ff-index"} for t in second]
    info3 = gifmod.embedded_sub_info(second)
    check("D3 选中的第二条内嵌轨映射为 0:s:1 且标签用 title",
          info3 is not None and info3["map"] == "0:s:1" and info3["label"] == "English")
    pgs = [dict(tr_embedded[2], codec="hdmv_pgs_subtitle")]
    dvd = [dict(tr_embedded[2], codec="dvd_subtitle")]
    check("D4 观察外挂轨/图形字幕(PGS/DVD)/未选中/垃圾输入一律返回 None",
          gifmod.embedded_sub_info(tr_ext) is None
          and gifmod.embedded_sub_info(pgs) is None
          and gifmod.embedded_sub_info(dvd) is None
          and gifmod.embedded_sub_info([{"type": "sub", "selected": False,
                                         "codec": "subrip", "ff-index": 2}]) is None
          and gifmod.embedded_sub_info(None) is None
          and gifmod.embedded_sub_info({"not": "list"}) is None)
    ext_dir = tempfile.mkdtemp(prefix="luhui-extsub-")
    CLEANUP_DIRS.append(ext_dir)
    ext_srt = os.path.join(ext_dir, "a.srt")
    open(ext_srt, "w", encoding="utf-8").write("1\n00:00:01,000 --> 00:00:02,000\nhi\n")
    tr_ext_real = [dict(tr_ext[0], **{"external-filename": ext_srt})]
    check("D5 sub_file_of 外部行为不变（外挂返回路径、内嵌返回空串）",
          gifmod.sub_file_of(tr_ext_real) == ext_srt
          and gifmod.sub_file_of(tr_embedded) == "")

    class Cfg(dict):
        def save(self):
            return True

    d = gifdlgmod.GifDialog(Cfg(gif_include_sub=True),
                            lambda: {"video": "C:/v.mp4", "pos": 1.0, "duration": 60.0,
                                     "ab": None, "sub": "",
                                     "sub_embed": {"map": "0:2", "label": "chi"}})
    d.refresh()
    sp = d.spec()
    check("D6 工坊：仅内嵌文本轨时启用烧字幕、标签说明、spec 带 sub_embed",
          d.chk_sub.isEnabled() and "内嵌轨" in d.lbl_sub.text() and "chi" in d.lbl_sub.text()
          and sp.get("sub") == "" and sp.get("sub_embed") == {"map": "0:2", "label": "chi"},
          f"label={d.lbl_sub.text()!r} spec={sp}")
    d2 = gifdlgmod.GifDialog(Cfg(gif_include_sub=False),
                             lambda: {"video": "C:/v.mp4", "pos": 1.0, "duration": 60.0,
                                      "ab": None, "sub": ""})
    d2.refresh()
    sp2 = d2.spec()
    check("D7 无任何可烧字幕轨：禁用并点名内嵌限制；spec 保持 6 字段零 sub_embed",
          (not d2.chk_sub.isEnabled()) and "内嵌" in d2.lbl_sub.text()
          and "sub_embed" not in sp2 and set(sp2) == {"video", "start", "dur", "width", "fps", "sub"})

    checks = []

    class FakeGif(QObject):
        sig_progress = pyqtSignal(int, float, float)
        sig_done = pyqtSignal(int, bool, str, str)

        def __init__(self):
            super().__init__()
            self.calls = []

        def cancel(self):
            pass

        def busy(self):
            return False

        def start(self, *a, **k):
            self.calls.append(("start", a, k))
            return 1, ""

        def start_embedded(self, *a, **k):
            self.calls.append(("start_embedded", a, k))
            return 2, ""

    win = appmain_win(cfgmod.Config(os.path.join(TMP_DATA, "gif_route_cfg.json")))
    try:
        fg = FakeGif()
        win.gif = fg
        win._gif_export({"video": "C:/v.mp4", "start": 2.0, "dur": 3.0, "width": 480,
                         "fps": 12, "sub": "", "sub_embed": {"map": "0:2", "label": "chi"}})
        checks.append(len(fg.calls) == 1 and fg.calls[0][0] == "start_embedded"
                      and fg.calls[0][2].get("sub_map") == "0:2")
        fg.calls.clear()
        win._gif_export({"video": "C:/v.mp4", "start": 2.0, "dur": 3.0, "width": 480,
                         "fps": 12, "sub": "C:/x/a.srt", "sub_embed": {"map": "0:2", "label": "chi"}})
        checks.append(len(fg.calls) == 1 and fg.calls[0][0] == "start"
                      and fg.calls[0][2].get("sub_file") == "C:/x/a.srt")
    finally:
        win.close()
    check("D8 主窗路由：无外挂+有内嵌 → start_embedded；有外挂优先走 start", all(checks))


def appmain_win(cfg):
    return appmain_mainwindow()(cfg, files=[])


def appmain_mainwindow():
    from app.ui.main_window import MainWindow
    return MainWindow


def test_e_openwith() -> None:
    exe = os.path.join(ROOT, "LuHui播放器.exe")
    rows = openwith.plan_capabilities(exe, base="Software")
    keys = [e.key for e in rows]
    check("E1 plan_capabilities 纯函数：任何键都不含 UserChoice 且不改扩展名默认值",
          rows and all("UserChoice" not in k for k in keys)
          and not any(k.lower().endswith("\\shell") for k in keys))
    reg = [(e.key, e.name, e.value) for e in rows if e.key.endswith("RegisteredApplications")]
    check("E2 RegisteredApplications 指向 Capabilities 且值名固定 LuHuiPlayer",
          len(reg) == 1 and reg[0][1] == "LuHuiPlayer"
          and reg[0][2] == "Software\\Classes\\Applications\\LuHui播放器.exe\\Capabilities",
          f"reg={reg}")
    fa = [e for e in rows if e.key.endswith("Capabilities\\FileAssociations")]
    exts = {e.name for e in fa}
    check("E3 FileAssociations 覆盖全部视频/列表格式且不抢音频格式（无 .mp3/.flac）",
          exts == set(openwith.DEFAULT_CAP_EXTS) and len(exts) == len(openwith.DEFAULT_CAP_EXTS)
          and ".mkv" in exts and ".mp4" in exts and ".m3u" in exts and ".pls" in exts
          and not (exts & {".mp3", ".flac", ".wav", ".aac", ".m4a"}),
          f"n={len(exts)}")
    check("E4 所有 FileAssociations 值都指向同一个 ProgID，且 ProgID 打开命令含 %1",
          all(e.value == openwith.PROGID for e in fa)
          and any(e.key.endswith("LuHuiPlayer.Media\\shell\\open\\command")
                  and "%1" in e.value for e in rows))
    check("E5 CLI 动作映射新开关且保留旧开关",
          openwith.pick_action(["--register-capabilities"]) == "reg_cap"
          and openwith.pick_action(["--unregister-capabilities"]) == "unreg_cap"
          and openwith.pick_action(["--capabilities-status"]) == "cap_status"
          and openwith.pick_action(["--open-default-settings"]) == "open_settings"
          and openwith.pick_action(["--register-openwith"]) == "register"
          and openwith.pick_action(["--openwith-status"]) == "status"
          and openwith.pick_action(["--nope"]) is None)

    # HKCU 临时子树真实往返（不触碰任何真实默认应用/系统键）
    tmp_base = "Software\\luhui_cap_test_%d" % os.getpid()
    dummy_dir = tempfile.mkdtemp(prefix="luhui-cap-exe-")
    CLEANUP_DIRS.append(dummy_dir)
    dummy_exe = os.path.join(dummy_dir, "LuHui播放器.exe")
    with open(dummy_exe, "wb") as fh:
        fh.write(b"MZ")
    try:
        openwith.register_capabilities(dummy_exe, base=tmp_base, notify=False)
        st = openwith.capabilities_status(dummy_exe, base=tmp_base)
        ok_reg = st["ok"] and st["exts"] == len(openwith.DEFAULT_CAP_EXTS)
        dropped = openwith.unregister_capabilities(dummy_exe, base=tmp_base, notify=False)
        st2 = openwith.capabilities_status(dummy_exe, base=tmp_base)
        check("E6 HKCU 临时子树注册→核验→撤销往返干净",
              ok_reg and dropped == 1 and not st2["ok"],
              f"st={st['ok']} dropped={dropped} after={st2['ok']}")
    finally:
        import winreg
        try:
            openwith._delete_tree(tmp_base)
        except Exception:
            pass

    called = []
    real_start = os.startfile
    os.startfile = lambda x: called.append(x)
    ok_open = openwith.open_default_apps_settings()
    os.startfile = lambda x: (_ for _ in ()).throw(OSError("no shell"))
    ok_fail = openwith.open_default_apps_settings()
    os.startfile = real_start
    check("E7 打开默认应用设置：正确 URI、失败返回 False 不外抛",
          ok_open is True and called == ["ms-settings:defaultapps"] and ok_fail is False)


def test_f_installer() -> None:
    iss = read("packaging/installer.iss")
    active = "\n".join(ln for ln in iss.splitlines() if not ln.lstrip().startswith(";"))
    check("F1 Inno 脚本：按用户安装/现代关联/绝不写 UserChoice/无 UninstallDelete 删数据",
          "PrivilegesRequired=lowest" in active
          and "DefaultDirName={localappdata}\\Programs\\LuHuiPlayer" in active
          and "ChangesAssociations=yes" in active
          and "UserChoice" not in active and "[UninstallDelete]" not in active)
    check("F2 标准 Inno 6 语法：无 StrSplit、单反斜杠注册表路径、[Files] 单条整树来源",
          "StrSplit" not in active and chr(92) * 2 not in active
          and active.split("[Files]")[1].split("[Icons]")[0].count("Source:") == 1)
    miss = [e for e in openwith.DEFAULT_CAP_EXTS
            if f'ValueName: "{e}"; ValueData: "LuHuiPlayer.Media"' not in iss
            or f'Classes\\{e}\\OpenWithProgids"; ValueType: string; ValueName: "LuHuiPlayer.Media"' not in iss]
    check("F3 安装器覆盖每个默认格式的 OpenWithProgids 与 FileAssociations",
          not miss, f"missing={miss[:5]}")
    ps1 = open(os.path.join(ROOT, "packaging/build_installer.ps1"), "rb").read()
    check("F4a 安装脚本必须 UTF-8 BOM（Windows 5.1 下无 BOM 中文按 ANSI 解析会直接语法崩）",
          ps1.startswith(b"\xef\xbb\xbf") and b"Non-commercial" in ps1 and b"ISCC" in ps1)
    isl = read("packaging/lang/ChineseSimplified.isl")
    raw_isl = open(os.path.join(ROOT, "packaging/lang/ChineseSimplified.isl"), "rb").read()
    check("F4 简中语言包随仓且 UTF-8 BOM，脚本含英文回退",
          raw_isl.startswith(b"\xef\xbb\xbf") and "简体中文" in isl
          and "packaging\\lang\\ChineseSimplified.isl" in iss and "compiler:Default.isl" in iss)


def test_g_build_verify() -> None:
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "bp2", os.path.join(ROOT, "packaging", "build_portable.py"))
    bp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bp)
    stage_root = tempfile.mkdtemp(prefix="luhui-stage-")
    CLEANUP_DIRS.append(stage_root)
    stage = os.path.join(stage_root, "LuHui播放器")
    os.makedirs(stage)
    for rel in bp.REQUIRED_REL:
        p = os.path.join(stage, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(b"payload:" + rel.encode("utf-8"))
    from pathlib import Path
    bp.write_manifests(Path(stage))
    errs = bp.verify_stage(Path(stage), check_hashes=True)
    ok_clean = (errs == [])
    # 确定性 ZIP：两次构建字节一致（趁夹具完整时先做）
    zp1 = Path(stage_root) / "a.zip"
    zp2 = Path(stage_root) / "b.zip"
    bp.make_deterministic_zip(Path(stage), zp1)
    time.sleep(0.05)
    bp.make_deterministic_zip(Path(stage), zp2)
    import zipfile
    with zipfile.ZipFile(zp1) as zf:
        names = zf.namelist()
    ok_zip = (hashlib.sha256(zp1.read_bytes()).hexdigest()
              == hashlib.sha256(zp2.read_bytes()).hexdigest()
              and all(n.startswith("LuHui播放器/") for n in names)
              and not any(".." in n for n in names) and len(names) > 5)
    # 篡改 / 缺许可 / 混入用户数据
    with open(os.path.join(stage, "SOURCE.txt"), "ab") as fh:
        fh.write(b"tamper")
    errs2 = bp.verify_stage(Path(stage), check_hashes=True)
    os.remove(os.path.join(stage, "licenses", "GPL-3.0.txt"))
    errs3 = bp.verify_stage(Path(stage), check_hashes=False)
    os.makedirs(os.path.join(stage, "data"), exist_ok=True)
    with open(os.path.join(stage, "data", "config.json"), "w", encoding="utf-8") as fh:
        fh.write("{}")
    errs4 = bp.verify_stage(Path(stage), check_hashes=False)
    check("G1 合成完整便携目录通过 verify_stage（SBOM 也受哈希保护）",
          ok_clean, f"errs={errs[:2]}")
    check("G2 篡改/缺许可/混入用户数据分别被抓",
          any("哈希不符" in e for e in errs2)
          and any("licenses/GPL-3.0.txt" in e for e in errs3)
          and any("data/" in e for e in errs4),
          f"e2={errs2[:1]} e3={errs3[:1]} e4={errs4[:1]}")
    check("G3 确定性 ZIP：两次字节一致、顶层带文件夹名、无路径穿越",
          ok_zip, f"entries={len(names)}")


def test_h_audit() -> None:
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "acl2", os.path.join(ROOT, "tools", "audit_commercial_licenses.py"))
    ac = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ac)
    c1 = ac.classify_ffmpeg_version_text("configuration: --enable-gpl --enable-version3 --enable-static")
    c2 = ac.classify_ffmpeg_version_text("configuration: --enable-libmp3lame --disable-gpl")
    check("H1 ffmpeg 版本输出分类：gpl+version3 → GPL-3.0-or-later；否则非阻塞",
          c1["gplv3"] is True and c1["closed_source_blocker"] is True
          and "GPL-3.0" in c1["family"]
          and c2["gplv3"] is False and c2["closed_source_blocker"] is False)

    def make_fixture(base: str, with_pyqt: bool = True, missing_license: str = "") -> str:
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "LICENSE"), "w", encoding="utf-8") as fh:
            fh.write("GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n")
        with open(os.path.join(base, "THIRD_PARTY_NOTICES.md"), "w", encoding="utf-8") as fh:
            fh.write("ffmpeg 实测配置含 --enable-gpl --enable-version3，不是 LGPL，整体 GPL-3.0\n")
        with open(os.path.join(base, "SOURCE.txt"), "w", encoding="utf-8") as fh:
            fh.write("source offer\n")
        with open(os.path.join(base, "SOURCE-STAMP.json"), "w", encoding="utf-8") as fh:
            json.dump({"git_commit": "a" * 40}, fh)
        os.makedirs(os.path.join(base, "licenses"), exist_ok=True)
        for n in ("GPL-3.0.txt", "LGPL-3.0.txt", "OFL-1.1.txt"):
            with open(os.path.join(base, "licenses", n), "w", encoding="utf-8") as fh:
                fh.write("x" * 600)
        if missing_license:
            os.remove(os.path.join(base, missing_license))
        if with_pyqt:
            di = os.path.join(base, "_internal", "PyQt5-5.15.10.dist-info")
            os.makedirs(di, exist_ok=True)
            with open(os.path.join(di, "METADATA"), "w", encoding="utf-8") as fh:
                fh.write("Name: PyQt5\nVersion: 5.15.10\nLicense: GPL-3.0\n")
        return base

    fx_root = tempfile.mkdtemp(prefix="luhui-audit-fx-")
    CLEANUP_DIRS.append(fx_root)
    good = make_fixture(os.path.join(fx_root, "good"))
    rep = ac.audit_package(good, run_binaries=False,
                           ffmpeg_version_text="ffmpeg version N --enable-gpl --enable-version3",
                           mpv_version_text="mpv v0.41.0\nFFmpeg version N")
    comps = {b["component"] for b in rep["closed_source_blockers"]}
    check("H2 完整 GPL 夹具：随包合规就绪、闭源阻塞项点名 PyQt5/mpv/ffmpeg",
          rep["gpl_distribution_ready"] and not rep["closed_source_ready"]
          and any("PyQt5" in c for c in comps) and any("mpv" in c for c in comps)
          and any("ffmpeg" in c for c in comps) and not rep["compliance_errors"],
          f"errs={rep['compliance_errors']} comps={comps}")
    rc_strict = ac.main([good, "--no-run-binaries", "--strict-closed-source"])
    check("H3 --strict-closed-source 对 GPL 夹具退出码 2（阻断闭源误发）",
          rc_strict == 2, f"rc={rc_strict}")
    bad = make_fixture(os.path.join(fx_root, "bad"), missing_license="licenses/LGPL-3.0.txt")
    rep_bad = ac.audit_package(bad, run_binaries=False)
    check("H4 缺许可全文夹具：compliance_errors 必红（即使报告模式退出码非 0）",
          (not rep_bad["gpl_distribution_ready"]) and any("LGPL-3.0.txt" in e for e in rep_bad["compliance_errors"])
          and ac.main([bad, "--no-run-binaries"]) == 1)
    clean = make_fixture(os.path.join(fx_root, "clean_mit"), with_pyqt=False)
    with open(os.path.join(clean, "LICENSE"), "w", encoding="utf-8") as fh:
        fh.write("MIT License\nPermission is hereby granted, free of charge, to any person...\n")
    os.remove(os.path.join(clean, "THIRD_PARTY_NOTICES.md"))
    with open(os.path.join(clean, "THIRD_PARTY_NOTICES.md"), "w", encoding="utf-8") as fh:
        fh.write("MIT components only\n")
    rep_clean = ac.audit_package(clean, run_binaries=False,
                                 ffmpeg_version_text="configuration: --enable-libmp3lame")
    rc_clean = ac.main([clean, "--no-run-binaries", "--strict-closed-source"])
    # 无 mpv 文本 → 不产生 mpv 阻塞；ffmpeg 文本非 GPL → 不阻塞
    check("H5 纯宽松许可夹具：strict 模式退出 0，缺 PyQt5 仅作警告不误判违法",
          rep_clean["compliance_errors"] == [] and rep_clean["closed_source_ready"] is True
          and rc_clean == 0 and any("PyQt5" in w for w in rep_clean["warnings"]),
          f"errs={rep_clean['compliance_errors']} comps={[b['component'] for b in rep_clean['closed_source_blockers']]} rc={rc_clean}")


def test_i_runtime_guards() -> None:
    cfg = cfgmod.Config(os.path.join(TMP_DATA, "player_cfg.json"))
    pl = playermod.MpvPlayer(cfg)
    d = tempfile.mkdtemp(prefix="luhui-m3u-")
    CLEANUP_DIRS.append(d)
    for n in ("a.mkv", "b.mp4", "c.mkv"):
        open(os.path.join(d, n), "wb").close()
    m3u = os.path.join(d, "list.m3u")
    with open(m3u, "w", encoding="utf-8") as fh:
        fh.write("#EXTM3U\n#EXTINF:1,A\na.mkv\n" + os.path.join(d, "b.mp4")
                 + "\nhttp://example.com/remote.mkv\nmissing.mkv\n")
    out = pl.expand(m3u)
    check("I1 .m3u 先于 is_media_file 展开（修死代码）：相对/绝对本地项命中，远程与缺失被跳过",
          [os.path.basename(x) for x in out] == ["a.mkv", "b.mp4"]
          and pl.last_expand_count == 2, f"out={out}")
    m3u8 = os.path.join(d, "bom.m3u8")
    with open(m3u8, "w", encoding="utf-8-sig") as fh:
        fh.write("c.mkv\n")
    out2 = pl.expand(m3u8)
    check("I2 .m3u8 同样展开且吃掉 UTF-8 BOM",
          [os.path.basename(x) for x in out2] == ["c.mkv"], f"out={out2}")
    pls = os.path.join(d, "list.pls")
    with open(pls, "w", encoding="utf-8") as fh:
        fh.write("[playlist]\nNumberOfEntries=3\nFile2=c.mkv\nTitle2=C\nFile1=a.mkv\n"
                 "File3=http://x/y.mkv\nLength1=10\n")
    out3 = pl.expand(pls)
    check("I3 .pls 按编号排序展开并跳过网络条目",
          [os.path.basename(x) for x in out3] == ["a.mkv", "c.mkv"]
          and pl.last_expand_count == 2, f"out={out3}")
    check("I4 .pls 不污染 is_media_file（音频/媒体扩展集合不变）",
          playermod.is_media_file(os.path.join(d, "x.pls")) is False
          and playermod.is_media_file(os.path.join(d, "a.mkv")) is True)

    # 单实例监听带 UserAccessOption
    key = "luhui-test-uopt-%d" % os.getpid()
    srv = appmain.listen(appmain.Handoff(), key=key)
    try:
        ok_uopt = srv is not None and bool(srv.socketOptions() & QLocalServer.UserAccessOption)
    finally:
        if srv is not None:
            srv.close()
    check("I5 单实例 QLocalServer 在 listen 前设 UserAccessOption（仅同用户可连）", ok_uopt)

    # 启动 60ms 几何补偿不得覆盖外部 setGeometry（test_win_geom W2/W3 回归）
    cfg2 = cfgmod.Config(os.path.join(TMP_DATA, "geom_cfg.json"))
    win = appmain_mainwindow()(cfg2, files=[])
    try:
        win.show()
        APP.processEvents()
        win.setGeometry(123, 111, 1000, 600)
        APP.processEvents()
        ok_geom = (win.geometry().getRect() == (123, 111, 1000, 600)
                   and not win._settle_timer.isActive() and win._start_rect is None)
        win._save_geometry()
        saved = cfg2["win_geom"]
        ok_saved = (saved.get("x"), saved.get("y"), saved.get("w"), saved.get("h")) == (123, 111, 1000, 600)
    finally:
        win.close()
    check("I6 启动补偿计时器在外部 setGeometry 后取消，不再 60ms 后把窗口拉回旧矩形",
          ok_geom and ok_saved, f"geom={win.geometry().getRect()} saved={saved}")


def test_j_settings_buttons() -> None:
    cfg = cfgmod.Config(os.path.join(TMP_DATA, "settings_cfg.json"))
    dlg = SettingsDialog(cfg)
    calls = []
    with mock.patch.object(openwith, "register_capabilities",
                           side_effect=lambda exe, **k: calls.append(("reg", exe))) as _m1, \
         mock.patch.object(openwith, "open_default_apps_settings",
                           side_effect=lambda: (calls.append(("open", None)) or True)), \
         mock.patch.object(openwith, "target_exe", side_effect=lambda: "C:/dummy/LuHui播放器.exe"):
        dlg.btn_reg_assoc.click()
        note1 = dlg.lbl_note.text()
        dlg.btn_open_default_apps.click()
        note2 = dlg.lbl_note.text()
    check("J1 设置页按钮调用 Capabilities 登记与打开系统默认应用设置",
          len(calls) == 2 and calls[0][0] == "reg" and calls[1][0] == "open"
          and "已登记" in note1 and "已打开" in note2, f"calls={calls} notes={note1!r}/{note2!r}")
    with mock.patch.object(openwith, "register_capabilities",
                           side_effect=PermissionError("拒绝访问")), \
         mock.patch.object(openwith, "open_default_apps_settings", side_effect=RuntimeError("boom")):
        try:
            dlg.btn_reg_assoc.click()
            note3 = dlg.lbl_note.text()
            dlg.btn_open_default_apps.click()
            note4 = dlg.lbl_note.text()
            ok_no_throw = True
        except BaseException as exc:      # noqa: BLE001
            ok_no_throw = False
            note3 = note4 = f"{type(exc).__name__}: {exc}"
    check("J2 槽内异常不外抛（note 如实显示失败原因）",
          ok_no_throw and "登记失败" in note3 and "拒绝访问" in note3 and "打开系统设置失败" in note4,
          f"n3={note3!r} n4={note4!r}")
    dlg.close()


def main() -> int:
    for fn in (test_a_versions, test_b_tweaks, test_c_shaders, test_d_subtitles,
               test_e_openwith, test_f_installer, test_g_build_verify, test_h_audit,
               test_i_runtime_guards, test_j_settings_buttons):
        try:
            fn()
        except BaseException as exc:      # noqa: BLE001
            import traceback
            traceback.print_exc()
            check(fn.__name__, False, f"{type(exc).__name__}: {exc}")
    for d in CLEANUP_DIRS:
        shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(TMP_DATA, ignore_errors=True)
    print(f"[FINAL] 2.0.0 商用离线回归：{TOTAL - len(FAILS)}/{TOTAL} 通过；红 {len(FAILS)} 条"
          + (f"：{FAILS}" if FAILS else ""), flush=True)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
