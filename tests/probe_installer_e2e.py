# -*- coding: utf-8 -*-
"""Inno Setup 安装器真机 E2E：安装 → 文件/注册表核验 → 用户数据保留 → 卸载 → 清理与回滚。

安全设计（在你的日常机器上跑也不会破坏现状）：
  · 只装到临时目录（/DIR=<temp>），不碰 `%LOCALAPPDATA%\\Programs\\LuHuiPlayer` 正式位；
  · 安装前 `reg export` 备份本播放器既有的 3 个 HKCU 键，记录 25 个扩展名 OpenWithProgids
    里 `LuHuiPlayer.Media` 值的既有存在性；**无论成功失败 finally 都原样恢复**；
  · 记录 `.mkv/.mp4/.m3u` 的 `UserChoice`（ProgId+Hash）并在安装/卸载前后逐字节核对不变；
  · 卸载前在安装目录放 `data/`、`截图/` 与导出文件哨兵，卸载后验证它们**一个不少**。

用法：python tests/probe_installer_e2e.py [--setup dist/LuHuiPlayer-Setup-2.0.0.exe]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import winreg

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

FAILS: list[str] = []
TOTAL = 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global TOTAL
    TOTAL += 1
    print(("[PASS] " if ok else "[FAIL] ") + name + (f" ｜ {detail}" if detail else ""), flush=True)
    if not ok:
        FAILS.append(name)
    return bool(ok)


def reg_exists(path: str) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path):
            return True
    except OSError:
        return False


def reg_get(path: str, name: str = ""):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)
    except OSError:
        return None


def reg_enum_values(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as h:
            i = 0
            while True:
                try:
                    n, v, _t = winreg.EnumValue(h, i)
                    out[n] = v
                    i += 1
                except OSError:
                    break
    except OSError:
        pass
    return out


def userchoice_snapshot(exts=(".mkv", ".mp4", ".m3u")) -> dict[str, tuple | None]:
    snap = {}
    for e in exts:
        snap[e] = reg_get(
            rf"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{e}\UserChoice", "ProgId")
    return snap


def snapshot_tree(path: str) -> dict | None:
    """纯 winreg 递归快照（不调用 reg.exe：本机安全策略禁止起 reg.exe）。
    返回 {"values": {name: (data, type)}, "subkeys": {name: 子快照}}；键不存在返回 None。"""
    try:
        h = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
    except OSError:
        return None
    with h:
        vals: dict[str, tuple] = {}
        i = 0
        while True:
            try:
                n, v, t = winreg.EnumValue(h, i)
                vals[n] = (v, t)
                i += 1
            except OSError:
                break
        subs: dict[str, dict] = {}
        j = 0
        while True:
            try:
                sub = winreg.EnumKey(h, j)
                j += 1
            except OSError:
                break
            snap = snapshot_tree(path + "\\" + sub)
            if snap is not None:
                subs[sub] = snap
        return {"values": vals, "subkeys": subs}


def write_tree(path: str, snap: dict) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as h:
        for name, (v, t) in snap["values"].items():
            winreg.SetValueEx(h, name, 0, t, v)
    for sub, child in snap["subkeys"].items():
        write_tree(path + "\\" + sub, child)


def restore_tree(path: str, snap: dict | None) -> None:
    """把某个 HKCU 键恢复成快照（None=测试前不存在→删整棵）。"""
    from app import openwith
    openwith._delete_tree(path)
    if snap is not None:
        write_tree(path, snap)


def run(cmd: list[str], timeout: int = 600) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout,
                           text=True, encoding="utf-8", errors="replace")
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "<timeout>"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--setup", default=os.path.join(ROOT, "dist", "LuHuiPlayer-Setup-2.0.0.exe"))
    args = ap.parse_args()
    setup = os.path.abspath(args.setup)
    if not check("安装器存在", os.path.isfile(setup), setup):
        return 1

    from app import openwith
    from app.engine import player as playermod
    cap = "LuHuiPlayer"
    progid = openwith.PROGID
    exe_name = "LuHui播放器.exe"
    k_progid = f"Software\\Classes\\{progid}"
    k_app = f"Software\\Classes\\Applications\\{exe_name}"
    k_paths = f"Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{exe_name}"
    k_regapps = "Software\\RegisteredApplications"
    exts = list(openwith.DEFAULT_CAP_EXTS)

    tmp_root = tempfile.mkdtemp(prefix="luhui-installer-e2e-")
    backup_dir = os.path.join(tmp_root, "regbackup")
    os.makedirs(backup_dir, exist_ok=True)
    install_dir = os.path.join(tmp_root, "Install Dir 测试")
    os.makedirs(install_dir, exist_ok=True)

    # ---- 备份既有状态（纯 winreg 快照，不调 reg.exe）----
    backups: dict[str, dict | None] = {
        k_progid: snapshot_tree(k_progid),
        k_app: snapshot_tree(k_app),
        k_paths: snapshot_tree(k_paths),
        k_regapps: snapshot_tree(k_regapps),
    }
    pre_ow = {e: (progid in reg_enum_values(f"Software\\Classes\\{e}\\OpenWithProgids"))
              for e in exts}
    pre_uc = userchoice_snapshot()

    try:
        # ---- 1) 静默安装到临时目录 ----
        rc, out = run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                       "/CURRENTUSER", "/NOICONS", f"/DIR={install_dir}"], timeout=600)
        check("E1 静默安装退出码 0", rc == 0, f"rc={rc} tail={out[-160:]!r}")
        if rc != 0:
            return 1
        # 安装器异步拉起解压/复制有时比进程退出稍晚，等关键文件稳定
        exe = os.path.join(install_dir, exe_name)
        deadline = time.time() + 30
        while time.time() < deadline and not os.path.isfile(exe):
            time.sleep(0.3)
        time.sleep(0.8)

        # ---- 2) 文件核验 ----
        need = [exe_name, "LICENSE", "THIRD_PARTY_NOTICES.md", "SOURCE.txt", "SOURCE-STAMP.json",
                "SBOM.json", "SHA256SUMS.txt", "unins000.exe",
                os.path.join("_internal", "runtime", "mpv", "mpv.exe"),
                os.path.join("_internal", "runtime", "mpv", "mpv", "fonts.conf"),
                os.path.join("_internal", "runtime", "ffmpeg", "ffmpeg.exe"),
                os.path.join("_internal", "packaging", "assets", "shaders", "detail.glsl"),
                os.path.join("_internal", "packaging", "assets", "shaders", "crisp.glsl"),
                os.path.join("licenses", "GPL-3.0.txt"),
                os.path.join("licenses", "LGPL-3.0.txt"),
                os.path.join("licenses", "OFL-1.1.txt")]
        miss = [n for n in need if not os.path.isfile(os.path.join(install_dir, n))]
        check("E2 安装目录关键文件齐全（内核/shader/许可全文/源码说明/清单/卸载器）", not miss,
              f"缺={miss[:5]}")

        # ---- 3) 注册表 Capabilities / 默认应用登记 ----
        cap_key = k_app + "\\Capabilities"
        fa = reg_enum_values(cap_key + "\\FileAssociations")
        cmd = reg_get(f"{k_app}\\shell\\open\\command", "")
        regval = reg_get(k_regapps, cap)
        ow_ok = all(progid in reg_enum_values(f"Software\\Classes\\{e}\\OpenWithProgids") for e in exts)
        check("E3 安装后 HKCU 现代登记正确（Capabilities/RegisteredApplications/ProgID/OpenWith/AppPaths）",
              reg_get(cap_key, "ApplicationName") == ("LuHui播放器", 1)
              and regval is not None and regval[0].endswith(f"Applications\\{exe_name}\\Capabilities")
              and len(fa) == len(exts) and all(fa.get(e) == progid for e in exts)
              and ow_ok
              and reg_get(k_progid + "\\shell\\open\\command", "")[0].find("%1") > 0
              and os.path.normcase(reg_get(k_progid + "\\shell\\open\\command", "")[0].split('"')[1])
              == os.path.normcase(exe)
              and cmd is not None and install_dir.lower() in cmd[0].lower()
              and reg_get(k_paths, "") is not None,
              f"fa={len(fa)}/{len(exts)} ow_ok={ow_ok} regapp={regval} cmd={cmd}")
        check("E4 安装不触碰任何默认程序（UserChoice 的 ProgId 逐项不变）",
              userchoice_snapshot() == pre_uc,
              f"before={pre_uc} after={userchoice_snapshot()}")

        # ---- 4) 已安装副本可真正启动（离屏冒烟脚本）----
        smoke = os.path.join(HERE, "probe_portable_smoke.py")
        env_clean = dict(os.environ)
        env_clean.pop("LUHUI_DATA", None)
        env_clean.pop("GELU_DATA", None)
        p_smoke = subprocess.run([sys.executable, smoke, install_dir], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace",
                                 env=env_clean, timeout=180)
        smoke_ok = p_smoke.returncode == 0 and "[FAIL]" not in p_smoke.stdout
        check("E5 已安装副本离屏冒烟通过（真启动 exe、资源齐全、无 crash.log）",
              smoke_ok, f"rc={p_smoke.returncode} tail={p_smoke.stdout[-160:]!r}")

        # ---- 5) 放哨兵用户数据 ----
        os.makedirs(os.path.join(install_dir, "data"), exist_ok=True)
        os.makedirs(os.path.join(install_dir, "截图"), exist_ok=True)
        sentinels = {
            os.path.join("data", "config.json"): b'{"sentinel":true,"note":"user settings"}',
            os.path.join("data", "watch-state.json"): b'{"ep1": 123.5}',
            os.path.join("截图", "keep.png"): b"\x89PNG\r\n\x1a\nSENTINEL",
            "my_export.gif": b"GIF89a-SENTINEL",
        }
        for rel, data in sentinels.items():
            with open(os.path.join(install_dir, rel), "wb") as fh:
                fh.write(data)

        # ---- 6) 静默卸载 ----
        unins = os.path.join(install_dir, "unins000.exe")
        rc2, out2 = run([unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=300)
        time.sleep(1.5)
        check("E6 静默卸载退出码 0", rc2 == 0, f"rc={rc2} tail={out2[-160:]!r}")

        # ---- 7) 卸载结果核验 ----
        still_files = [n for n in (exe_name, "unins000.exe", "SOURCE.txt", "licenses",
                                   os.path.join("_internal", "runtime", "mpv", "mpv.exe"))
                       if os.path.exists(os.path.join(install_dir, n))]
        check("E7 卸载清理程序文件（exe/卸载器/许可/_internal 主文件已移除）", not still_files,
              f"still={still_files}")
        kept = {rel: (os.path.isfile(os.path.join(install_dir, rel))
                      and open(os.path.join(install_dir, rel), "rb").read() == data)
                for rel, data in sentinels.items()}
        check("E8 卸载保留用户数据与成片（data/、截图/、导出 GIF 字节原样）", all(kept.values()),
              f"kept={kept}")
        caps_after = reg_exists(cap_key)
        regapp_after = reg_get(k_regapps, cap)
        prog_after = reg_exists(k_progid)
        app_after = reg_exists(k_app)
        paths_after = reg_exists(k_paths)
        ow_left = [e for e in exts if progid in reg_enum_values(
            f"Software\\Classes\\{e}\\OpenWithProgids")]
        check("E9 卸载清理全部注册项（Capabilities/RegisteredApplications/ProgID/Applications/AppPaths/OpenWith）",
              not caps_after and regapp_after is None and not prog_after and not app_after
              and not paths_after and not ow_left,
              f"caps={caps_after} regapp={regapp_after} prog={prog_after} app={app_after} "
              f"paths={paths_after} ow_left={ow_left[:3]}")
        check("E10 卸载同样不触碰默认程序（UserChoice 逐项不变）",
              userchoice_snapshot() == pre_uc,
              f"before={pre_uc} after={userchoice_snapshot()}")
    finally:
        # ---- 8) 把机器恢复到测试前状态（纯 winreg）----
        try:
            for key, snap in backups.items():
                restore_tree(key, snap)
            for e in exts:
                key = f"Software\\Classes\\{e}\\OpenWithProgids"
                if pre_ow[e]:
                    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0,
                                            winreg.KEY_SET_VALUE) as h:
                        winreg.SetValueEx(h, progid, 0, winreg.REG_SZ, "")
                else:
                    try:
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0,
                                            winreg.KEY_SET_VALUE) as h:
                            winreg.DeleteValue(h, progid)
                    except OSError:
                        pass
        except Exception as exc:
            print(f"[WARN] 恢复测试前注册表状态时出错：{type(exc).__name__}: {exc}", flush=True)
        restored = True
        for key, snap in backups.items():
            now = snapshot_tree(key)
            if (snap is None) != (now is None):
                restored = False
                break
            if snap is not None and (snap["values"] != now["values"]
                                     or set(snap["subkeys"]) != set(now["subkeys"])):
                restored = False
                break
        ow_after = {e: (progid in reg_enum_values(f"Software\\Classes\\{e}\\OpenWithProgids"))
                    for e in exts}
        restored = restored and ow_after == pre_ow and userchoice_snapshot() == pre_uc
        check("E11 测试后本机注册状态已恢复到测试前（含既有旧版打开方式登记）", restored,
              f"ow_same={ow_after == pre_ow} uc_same={userchoice_snapshot() == pre_uc} "
              f"keys={ {k.split(chr(92))[-1]: snapshot_tree(k) is not None for k in backups} }")
        shutil.rmtree(tmp_root, ignore_errors=True)

    print(f"[FINAL] 安装器真机 E2E：{TOTAL - len(FAILS)}/{TOTAL} 通过；红 {len(FAILS)} 条"
          + (f"：{FAILS}" if FAILS else ""), flush=True)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
