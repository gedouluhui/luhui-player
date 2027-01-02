"""HKCU「打开方式」自登记：只写自己添的那几根键，绝不抢默认程序。

为什么要有这一层：`packaging/reg/注册到打开方式.reg` 一直是**要人手动导入**的模板，而便携版
里既没有它、程序也从不自己登记。结果是右键视频 →「打开方式」里根本没有这个播放器——用户
报的那句话，在注册表侧就是"整族键不存在"。模板依赖仓库绝对路径，文件夹一搬家就失效；
这里改成由**正在运行的这一份 exe** 自己登记自己，搬到哪儿、重新双击一次就修好。

四条边界，全部由 tests/test_openwith_register.py 逐条盯着：
1. 只碰 HKCU：ProgID、`Applications\\<exe>`、`App Paths\\<exe>`，以及每个媒体扩展名
   `OpenWithProgids` 里**我们自己那一条值**；
2. 不碰 `UserChoice`，也不写扩展名键的默认值——登记只让播放器出现在候选列表里，
   "默认用谁打开"是用户自己的决定（UserChoice 还有系统哈希保护）；
3. 撤销只摘自己添的：不整根删 `OpenWithProgids`，别人在同一键里的条目原样保留；
4. 写完调一次 `SHChangeNotify`，让「打开方式」对话框当场刷新，不用等资源管理器重启。
"""
from __future__ import annotations

import ctypes
import os
import sys
import winreg
from dataclasses import dataclass
from typing import Iterable

from . import config as cfgmod
from .engine.player import MEDIA_EXTS

BS = chr(92)
PROGID = "LuHuiPlayer.Media"
APP_TITLE = cfgmod.APP_TITLE
SOURCE_LAUNCH_NAME = "luhui-player.exe"
PORTABLE_NAME = "LuHui播放器.exe"
DESCRIPTION = "本地视频播放器（libmpv 内核）"
HKCU = winreg.HKEY_CURRENT_USER
SHCNE_ASSOCCHANGED = 0x08000000
SHCNF_IDLIST = 0x0000


@dataclass(frozen=True)
class Entry:
    key: str               # HKCU 下的相对键路径
    name: str | None       # None = 键的默认值
    value: str


def _base(base: str | None) -> str:
    return (base or "Software").strip(BS)


def _exts(exts: Iterable[str] | None) -> list[str]:
    out = list(MEDIA_EXTS if exts is None else exts)
    return sorted({e if e.startswith(".") else "." + e for e in out}, key=str.lower)


def plan(exe: str, exts: Iterable[str] | None = None, base: str | None = "Software",
         icon: str | None = None) -> list[Entry]:
    """登记计划的**纯函数**：不读也不写注册表，判据可以直接逐条对账。"""
    exe = os.path.abspath(exe)
    root = _base(base)
    name = os.path.basename(exe)
    progid_key = BS.join((root, "Classes", PROGID))
    app_key = BS.join((root, "Classes", "Applications", name))
    paths_key = BS.join((root, "Microsoft", "Windows", "CurrentVersion", "App Paths", name))
    if icon is None:
        ico = os.path.join(cfgmod.ASSETS_DIR, "app.ico")
        icon = f'"{ico if os.path.isfile(ico) else exe}",0'
    command = f'"{exe}" "%1"'
    rows = [
        Entry(progid_key, None, PROGID),
        Entry(progid_key, "FriendlyTypeName", APP_TITLE),
        Entry(progid_key, "ApplicationDescription", DESCRIPTION),
        Entry(progid_key + BS + "DefaultIcon", None, icon),
        Entry(progid_key + BS + "shell" + BS + "open" + BS + "command", None, command),
        Entry(app_key, "FriendlyAppName", APP_TITLE),
        Entry(app_key + BS + "DefaultIcon", None, icon),
        Entry(app_key + BS + "shell" + BS + "open" + BS + "command", None, command),
        Entry(paths_key, None, exe),
        Entry(paths_key, "Path", os.path.dirname(exe)),
    ]
    for ext in _exts(exts):
        rows.append(Entry(BS.join((root, "Classes", ext, "OpenWithProgids")), PROGID, ""))
    return rows


def register(exe: str, exts: Iterable[str] | None = None, base: str | None = "Software",
             notify: bool = True) -> list[Entry]:
    exe = os.path.abspath(exe)
    if not os.path.isfile(exe):
        raise FileNotFoundError(exe)
    rows = plan(exe, exts=exts, base=base)
    for e in rows:
        with winreg.CreateKeyEx(HKCU, e.key, 0, winreg.KEY_SET_VALUE) as h:
            winreg.SetValueEx(h, e.name or "", 0, winreg.REG_SZ, e.value)
    if notify:
        _notify_shell()
    return rows


def unregister(exe: str, exts: Iterable[str] | None = None, base: str | None = "Software",
               notify: bool = True) -> int:
    """只撤自己添的：三根键整棵删；扩展名里只 DeleteValue 我们自己那一条。"""
    exe = os.path.abspath(exe)
    root = _base(base)
    name = os.path.basename(exe)
    for rel in (BS.join((root, "Classes", PROGID)),
                BS.join((root, "Classes", "Applications", name)),
                BS.join((root, "Microsoft", "Windows", "CurrentVersion", "App Paths", name))):
        _delete_tree(rel)
    dropped = 0
    for ext in _exts(exts):
        key = BS.join((root, "Classes", ext, "OpenWithProgids"))
        try:
            with winreg.OpenKey(HKCU, key, 0, winreg.KEY_SET_VALUE) as h:
                winreg.DeleteValue(h, PROGID)
                dropped += 1
        except FileNotFoundError:
            continue
        except OSError:
            continue
    if notify:
        _notify_shell()
    return dropped


def status(exe: str | None = None, exts: Iterable[str] | None = None,
           base: str | None = "Software") -> dict:
    """只读体检：三根键在不在、命令指向谁、每种格式登记了没。"""
    exe = os.path.abspath(exe or target_exe())
    root = _base(base)
    name = os.path.basename(exe)
    progid_key = BS.join((root, "Classes", PROGID))
    app_key = BS.join((root, "Classes", "Applications", name))
    paths_key = BS.join((root, "Microsoft", "Windows", "CurrentVersion", "App Paths", name))
    command = _value(progid_key + BS + "shell" + BS + "open" + BS + "command")
    registered = 0
    missing = []
    for ext in _exts(exts):
        names = _value_names(BS.join((root, "Classes", ext, "OpenWithProgids")))
        if PROGID in names:
            registered += 1
        else:
            missing.append(ext)
    return {
        "exe": exe,
        "progid": _key_exists(progid_key),
        "app": _key_exists(app_key),
        "apppaths": _key_exists(paths_key),
        "command": command,
        "command_ok": (_norm(_cmd_exe(command)) == _norm(exe)
                       and "%1" in command and os.path.isfile(exe)),
        "registered": registered,
        "missing": missing,
    }


def target_exe() -> str:
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return choose_target(frozen=cfgmod.FROZEN, sys_exe=sys.executable,
                         launcher=os.path.join(here, SOURCE_LAUNCH_NAME))


def choose_target(frozen: bool, sys_exe: str, launcher: str) -> str:
    """打包版登记自己；源码版登记仓库里那个无黑窗启动器。

    源码版找不到启动器时**必须报错**：退回 `python.exe` 会把「打开方式」写成一条
    "用 Python 打开视频"的坏命令——点了不会播，反而更难排查。
    """
    if frozen:
        return os.path.abspath(sys_exe)
    path = os.path.abspath(launcher)
    if os.path.isfile(path):
        return path
    raise FileNotFoundError(
        f"源码版启动器不在：{path}；先跑 `python packaging/make_launchers.py` 生成它")


# Windows 10/11「设置 → 应用 → 默认应用」面板专用 Capabilities 键（不碰 UserChoice）。
# 只列视频与本地播放列表扩展名，不把 .mp3/.flac 音频格式塞进视频播放器，避免用户把默认音乐也改成它。
CAP_REG_NAME = "LuHuiPlayer"
DEFAULT_CAP_EXTS: tuple[str, ...] = (
    ".3gp", ".asf", ".avi", ".divx", ".f4v", ".flv", ".m2ts", ".m3u", ".m3u8", ".m4v",
    ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".mts", ".mxf", ".ogv", ".pls", ".rm",
    ".rmvb", ".ts", ".vob", ".webm", ".wmv",
)


def _cap_rel(base: str | None, name: str) -> str:
    return BS.join((_base(base), "Classes", "Applications", name, "Capabilities"))


def plan_capabilities(exe: str, exts: Iterable[str] | None = None,
                      base: str | None = "Software") -> list[Entry]:
    """默认应用 Capabilities 纯函数计划：复用 plan() 的 ProgID/Applications/App Paths/OpenWithProgids，
    再补 Capabilities 值、FileAssociations 与 RegisteredApplications 条目。绝不写 UserChoice。"""
    exe = os.path.abspath(exe)
    # OpenWithProgids 也只针对视频/播放列表默认表（不把音频格式带进视频播放器候选）
    rows = plan(exe, exts=exts if exts is not None else DEFAULT_CAP_EXTS, base=base)
    root = _base(base)
    name = os.path.basename(exe)
    cap_full_rel = BS.join((root, "Classes", "Applications", name, "Capabilities"))
    cap_rel = cap_full_rel
    use_exts = _exts(exts if exts is not None else DEFAULT_CAP_EXTS)
    extra = [
        Entry(cap_full_rel, "ApplicationName", APP_TITLE),
        Entry(cap_full_rel, "ApplicationDescription", DESCRIPTION),
        Entry(BS.join((root, "RegisteredApplications")), CAP_REG_NAME, cap_rel),
    ]
    rows.extend(extra)
    for ext in use_exts:
        rows.append(Entry(BS.join((cap_full_rel, "FileAssociations")), ext, PROGID))
    return rows


def register_capabilities(exe: str, exts: Iterable[str] | None = None,
                          base: str | None = "Software", notify: bool = True) -> list[Entry]:
    exe = os.path.abspath(exe)
    if not os.path.isfile(exe):
        raise FileNotFoundError(exe)
    rows = plan_capabilities(exe, exts=exts, base=base)
    for e in rows:
        with winreg.CreateKeyEx(HKCU, e.key, 0, winreg.KEY_SET_VALUE) as h:
            winreg.SetValueEx(h, e.name or "", 0, winreg.REG_SZ, e.value)
    if notify:
        _notify_shell()
    return rows


def unregister_capabilities(exe: str, base: str | None = "Software", notify: bool = True) -> int:
    """只撤 Capabilities 子键与 RegisteredApplications 里我们自己的值名，不动别人的候选与 UserChoice。"""
    exe = os.path.abspath(exe)
    root = _base(base)
    name = os.path.basename(exe)
    _delete_tree(_cap_rel(root, name))
    dropped = 0
    try:
        with winreg.OpenKey(HKCU, BS.join((root, "RegisteredApplications")), 0,
                            winreg.KEY_SET_VALUE) as h:
            winreg.DeleteValue(h, CAP_REG_NAME)
            dropped += 1
    except OSError:
        pass
    if notify:
        _notify_shell()
    return dropped


def capabilities_status(exe: str | None = None, base: str | None = "Software") -> dict:
    exe = os.path.abspath(exe or target_exe())
    root = _base(base)
    name = os.path.basename(exe)
    cap_full_rel = BS.join((root, "Classes", "Applications", name, "Capabilities"))
    reg_val = _value(BS.join((root, "RegisteredApplications")), CAP_REG_NAME)
    want_rel = BS.join((root, "Classes", "Applications", name, "Capabilities"))
    missing = [ext for ext in DEFAULT_CAP_EXTS
               if _value(BS.join((cap_full_rel, "FileAssociations")), ext) != PROGID]
    ok = bool(reg_val and _norm_reg(rel=reg_val) == _norm_reg(want_rel) and not missing)
    return {"ok": ok, "exe": exe, "reg_value": reg_val, "exts": len(DEFAULT_CAP_EXTS),
            "missing": missing}


def _norm_reg(rel: str) -> str:
    return str(rel or "").strip(BS).lower()


def open_default_apps_settings() -> bool:
    """打开 Windows「设置 → 默认应用」让用户自己勾选（唯一系统允许改默认应用的官方入口）。"""
    try:
        os.startfile("ms-settings:defaultapps")  # type: ignore[attr-defined]
        return True
    except BaseException:
        return False


def pick_action(argv: Iterable[str]) -> str | None:
    table = {
        "--register-openwith": "register",
        "--unregister-openwith": "unregister",
        "--openwith-status": "status",
        "--register-capabilities": "reg_cap",
        "--unregister-capabilities": "unreg_cap",
        "--capabilities-status": "cap_status",
        "--open-default-settings": "open_settings",
    }
    for arg in argv or ():
        if arg in table:
            return table[arg]
    return None


def cli(argv: Iterable[str]) -> int | None:
    """app.main 的最前置开关；不归它管就回 None，让正常播放流程继续。"""
    action = pick_action(argv)
    if action is None:
        return None
    try:
        if action == "open_settings":
            ok_s = open_default_apps_settings()
            _say("[OK] 已打开 Windows「默认应用」设置页，请在列表里搜 LuHui播放器 后勾选。" if ok_s
                 else "[FAIL] 没能打开系统设置页，请手动进 设置 → 应用 → 默认应用。")
            return 0 if ok_s else 1
        exe = target_exe()
        if action == "reg_cap":
            rows = register_capabilities(exe)
            _say(f"[OK] 已注册 Windows 默认应用候选（Capabilities）：{exe}")
            _say(f"     覆盖 {len(DEFAULT_CAP_EXTS)} 种视频/列表格式；没有触碰默认程序。")
            _say("     撤销：--unregister-capabilities；去系统设置勾选：--open-default-settings")
        elif action == "unreg_cap":
            n = unregister_capabilities(exe)
            _say(f"[OK] 已撤销 Capabilities 默认应用候选登记（清理 {n} 处值，UserChoice 未动）。")
        elif action == "cap_status":
            st = capabilities_status(exe)
            _say(f"Capabilities RegisteredApplications: {st['reg_value'] or '（未注册）'}")
            _say(f"格式 {st['exts']} 种；未就位 {len(st['missing'])} 种: {st['missing'][:8]}")
            return 0 if st["ok"] else 1
        elif action == "register":
            rows = register(exe)
            n = sum(1 for e in rows if e.name == PROGID)
            _say(f"[OK] 已登记到「打开方式」：{exe}")
            _say(f"     {n} 种媒体格式；右键视频 → 打开方式 里会看到 {APP_TITLE}。")
            _say("     没有改动默认打开方式；要撤回请运行 --unregister-openwith。")
        elif action == "unregister":
            n = unregister(exe)
            _say(f"[OK] 已撤销「打开方式」登记：{exe}（摘掉 {n} 种格式里的候选值）")
            _say("     默认打开方式从未被改动，所以这里也不需要恢复。")
        else:
            st = status(exe=exe)
            _say(f"exe: {st['exe']}")
            _say(f"ProgID/Applications/App Paths: {st['progid']}/{st['app']}/{st['apppaths']}")
            _say(f"open 命令: {st['command'] or '（不存在）'}")
            _say(f"登记格式: {st['registered']}；未登记: {len(st['missing'])}")
            return 0 if (st["progid"] and st["command_ok"] and not st["missing"]) else 1
        return 0
    except BaseException as exc:              # noqa: BLE001 - 这一层只负责把原因说出来
        _say(f"[FAIL] 打开方式登记没有完成：{type(exc).__name__}: {exc}")
        return 1


def _say(text: str) -> None:
    """GUI 版（pythonw / 打包 exe）没有控制台，print 到 None 会抛异常；这里安静降级。"""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            try:
                print(text, file=stream, flush=True)
                return
            except (OSError, ValueError):
                continue


def _notify_shell() -> None:
    try:
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except BaseException:                     # noqa: BLE001 - 刷新失败不影响登记结果
        pass


def _value(rel: str, name: str = "") -> str:
    try:
        with winreg.OpenKey(HKCU, rel) as h:
            got, _typ = winreg.QueryValueEx(h, name)
            return str(got)
    except OSError:
        return ""


def _value_names(rel: str) -> list[str]:
    try:
        with winreg.OpenKey(HKCU, rel) as h:
            out = []
            i = 0
            while True:
                try:
                    out.append(winreg.EnumValue(h, i)[0])
                except OSError:
                    return out
                i += 1
    except OSError:
        return []


def _key_exists(rel: str) -> bool:
    try:
        with winreg.OpenKey(HKCU, rel):
            return True
    except OSError:
        return False


def _delete_tree(rel: str) -> None:
    try:
        with winreg.OpenKey(HKCU, rel, 0, winreg.KEY_ALL_ACCESS) as h:
            subs = []
            i = 0
            while True:
                try:
                    subs.append(winreg.EnumKey(h, i))
                except OSError:
                    break
                i += 1
        for sub in subs:
            _delete_tree(rel + BS + sub)
        winreg.DeleteKey(HKCU, rel)
    except OSError:
        return


def _cmd_exe(command: str) -> str:
    s = (command or "").strip()
    if s.startswith('"'):
        end = s.find('"', 1)
        return (s[1:end] if end > 0 else s[1:]).strip()
    return s.split(" ")[0].strip()


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)).rstrip(BS)


if __name__ == "__main__":
    raise SystemExit(cli(sys.argv[1:]))
