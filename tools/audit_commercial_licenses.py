#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LuHui播放器 商业发行合规与许可证审计（实测便携包/安装目录，不靠印象）。

两层结论分开报，绝不混淆：
1. `compliance_errors`（**当前 GPLv3 路线**都必须满足的交付义务）：
   缺 LICENSE / 许可全文 / THIRD_PARTY_NOTICES.md / SOURCE.txt / SOURCE-STAMP.json；
   声明或打包与实际内核编译参数不符（如把实测 GPLv3 的 ffmpeg 写成 LGPL）；
   包内混入用户 `data/config.json` 或私钥证书。→ **任何模式下退出码 1**。
2. `closed_source_blockers`（仅「闭源授权卖软件」路线需要清零）：
   项目自身 GPL-3.0、PyQt5 GPL-3.0、mpv/FFmpeg GPL 构建、其它 GPL-only 包。
   → 报告模式仍退出 0（允许 GPL 下收费销售）；加 `--strict-closed-source` 时退出 2。

用法：
  python tools/audit_commercial_licenses.py "dist/LuHui播放器"
  python tools/audit_commercial_licenses.py "dist/LuHui播放器" --json out.json --md out.md
  python tools/audit_commercial_licenses.py "dist/LuHui播放器" --strict-closed-source
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


def classify_ffmpeg_version_text(text: str) -> dict[str, Any]:
    """从 `ffmpeg -version` 原样输出判定许可证族。返回 {gplv3, gpl, lgpl_only, flags}。"""
    low = (text or "").lower()
    has_gpl = "--enable-gpl" in low
    has_v3 = "--enable-version3" in low
    gplv3 = bool(has_gpl and has_v3)
    return {
        "gpl": has_gpl,
        "version3": has_v3,
        "family": ("GPL-3.0-or-later" if gplv3 else ("GPL-2.0+" if has_gpl else "LGPL/GPL（需核对配置）")),
        "gplv3": gplv3,
        "closed_source_blocker": bool(has_gpl),
    }


def classify_license_text(expr: str) -> str:
    """粗略许可证族归类（GPL-3.0 / GPL-2.0 / LGPL / permissive / other）。"""
    t = (expr or "").lower()
    if "lgpl" in t:
        return "lgpl"
    if "gpl" in t and "lgpl" not in t:
        if "3" in t:
            return "gpl3"
        if "2" in t and "3" not in t:
            return "gpl2"
        return "gpl-unspecified"
    if any(k in t for k in ("mit", "bsd", "apache", "psf", "isc", "zlib")):
        return "permissive"
    return "other"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _dist_licenses(root: Path) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for info in root.rglob("*.dist-info"):
        if not info.is_dir():
            continue
        name, ver = info.name[:-10].split("-", 1) if "-" in info.name[:-10] else (info.name[:-10], "")
        meta = _read(info / "METADATA")
        lic = ""
        expr = ""
        classifiers: list[str] = []
        for line in meta.splitlines():
            if line.startswith("License-Expression:"):
                expr = line.split(":", 1)[1].strip()
            elif line.startswith("License:"):
                val = line.split(":", 1)[1].strip()
                # 优先短标识，跳过 SciPy 那种上百字符的整段许可证正文
                if val and len(val) < 80 and not lic:
                    lic = val
            elif line.startswith("Classifier: License ::"):
                classifiers.append(line.split("Classifier:", 1)[1].strip())
        best = expr or lic or " ; ".join(classifiers[:2])
        if best:
            out.append({"package": name, "version": ver, "license": best[:120],
                        "family": classify_license_text(best)})
    return sorted(out, key=lambda d: d["package"].lower())


def _run_version(exe: Path) -> str:
    try:
        r = subprocess.run([str(exe), "-version"], capture_output=True, text=True,
                           timeout=15, errors="replace")
        return (r.stdout or "") + "\n" + (r.stderr or "")
    except Exception as exc:
        return f"__RUN_FAILED__ {type(exc).__name__}: {exc}"


def audit_package(root: str | os.PathLike[str],
                  run_binaries: bool = True,
                  ffmpeg_version_text: str | None = None,
                  mpv_version_text: str | None = None) -> dict[str, Any]:
    root_p = Path(root)
    compliance_errors: list[str] = []
    warnings: list[str] = []
    blockers: list[dict[str, str]] = []

    # 1) 必备合规文件（同时兼容文件在根目录或 _internal 的情况）
    def find_rel(rel: str) -> Path | None:
        for cand in (root_p / rel, root_p / "_internal" / rel):
            if cand.is_file():
                return cand
        return None

    for rel in ("LICENSE", "THIRD_PARTY_NOTICES.md", "SOURCE.txt",
                "licenses/GPL-3.0.txt", "licenses/LGPL-3.0.txt"):
        if find_rel(rel) is None:
            compliance_errors.append(f"缺少许可证/源码说明文件：{rel}")
    stamp_p = find_rel("SOURCE-STAMP.json")
    if stamp_p is None:
        compliance_errors.append("缺少精确构建 commit 文件：SOURCE-STAMP.json")
        stamp = {}
    else:
        try:
            stamp = json.loads(stamp_p.read_text(encoding="utf-8"))
        except Exception as exc:
            stamp = {}
            compliance_errors.append(f"SOURCE-STAMP.json 无法解析：{exc}")
        if stamp is not None and not str(stamp.get("git_commit") or "").strip():
            compliance_errors.append("SOURCE-STAMP.json 中 git_commit 为空，无法追溯对应源码")

    # 字体 OFL 全文
    ofl_ok = False
    for cand in (root_p / "licenses" / "OFL-1.1.txt",
                 root_p / "packaging/assets/fonts/OFL.txt",
                 root_p / "_internal/packaging/assets/fonts/OFL.txt"):
        if cand.is_file() and cand.stat().st_size > 500:
            ofl_ok = True
    if not ofl_ok:
        compliance_errors.append("缺少随包 Noto 字体的 SIL OFL 1.1 许可全文")

    # 2) 隐私/密钥混入检查
    for bad_rel in ("data/config.json", "data/watch-state.json", "data/library.db"):
        if (root_p / bad_rel).is_file():
            compliance_errors.append(f"发行包混入用户数据文件：{bad_rel}")
    for p in root_p.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".pfx", ".p12", ".jks"):
            compliance_errors.append(f"发行包混入证书/密钥文件：{p.relative_to(root_p)}")

    # 3) mpv / ffmpeg 实测许可
    bin_root_candidates = [root_p / "runtime", root_p / "_internal" / "runtime"]
    mpv_exe = None
    ff_exe = None
    for br in bin_root_candidates:
        if mpv_exe is None and (br / "mpv/mpv.exe").is_file():
            mpv_exe = br / "mpv/mpv.exe"
        if ff_exe is None and (br / "ffmpeg/ffmpeg.exe").is_file():
            ff_exe = br / "ffmpeg/ffmpeg.exe"

    ffmpeg_text = ffmpeg_version_text
    if ffmpeg_text is None and run_binaries and ff_exe is not None:
        ffmpeg_text = _run_version(ff_exe)
    ff_info: dict[str, Any] = {"present": ff_exe is not None or ffmpeg_text is not None,
                               "family": "未检测到二进制（纯源码目录或测试夹具）"}
    if ffmpeg_text is not None:
        c = classify_ffmpeg_version_text(ffmpeg_text)
        ff_info.update(c)
        if ffmpeg_text.startswith("__RUN_FAILED__"):
            compliance_errors.append(f"ffmpeg -version 执行失败：{ffmpeg_text[:120]}")
        # 若 THIRD_PARTY_NOTICES 仍把 ffmpeg 写成纯 LGPL 而实测 GPL，直接判不符
        tpn = _read(find_rel("THIRD_PARTY_NOTICES.md") or Path("/nonexistent"))
        if c["gplv3"] and tpn and "不是 LGPL" not in tpn and "GPL-3.0" not in tpn:
            compliance_errors.append("THIRD_PARTY_NOTICES.md 未如实标明 ffmpeg GPLv3 构建")
        if c["closed_source_blocker"]:
            blockers.append({"component": "ffmpeg 二进制", "reason": f"实测编译参数判定 {c['family']}"})
    elif ff_exe is not None and not run_binaries:
        ff_info["family"] = "存在 ffmpeg.exe（本次未运行版本探针）"

    mpv_text = mpv_version_text
    if mpv_text is None and run_binaries and mpv_exe is not None:
        mpv_text = _run_version(mpv_exe)
    mpv_info: dict[str, Any] = {"present": mpv_exe is not None or mpv_text is not None,
                                "version_line": (mpv_text or "").splitlines()[0] if mpv_text else ""}
    if mpv_text and not mpv_text.startswith("__RUN_FAILED__"):
        # mpv.exe 静态链接了带 --enable-version3 的 FFmpeg（--version 顶部会打印 FFmpeg version N-...）
        if "ffmpeg version" in mpv_text.lower() or "libavcodec" in mpv_text.lower():
            mpv_info["gpl3_linked"] = True
            blockers.append({"component": "mpv 内核", "reason": "随包 mpv 链接 GPLv3 FFmpeg（实测为 GPL 构建）"})
        else:
            blockers.append({"component": "mpv 内核", "reason": "GPL-2.0+（闭源分发须自研或授权）"})
    elif mpv_exe is not None and run_binaries:
        compliance_errors.append("mpv.exe --version 运行失败")

    # 4) Python 包许可（PyQt5 dist-info 或 site-packages 实测）
    pkgs = _dist_licenses(root_p)
    seen_pyqt = False
    for d in pkgs:
        if d["package"].lower() == "pyqt5":
            seen_pyqt = True
            blockers.append({"component": "PyQt5", "reason": f"实测许可证 {d['license']}（GPL-3.0）"})
        elif d["family"] in ("gpl3", "gpl2", "gpl-unspecified") and not d["package"].startswith(("cvc5",)):
            blockers.append({"component": d["package"], "reason": f"{d['license']}（{d['version']}）"})
    if not seen_pyqt:
        # PyInstaller 可能把 PyQt5 dist-info 放在 _internal/PyQt5-*.dist-info（rglob 已含）或精简了 dist-info；
        # 若包内确有 PyQt5 Qt5 DLL/pyd，也如实记 PyQt5 GPL-3.0 阻塞（宁可提示核查也不漏报）
        pyqt_core = list(root_p.rglob("PyQt5.QtCore*.pyd")) or list(root_p.rglob("Qt5Core*.dll"))
        pyqt_dir = any(p.is_dir() for p in root_p.rglob("PyQt5"))
        if pyqt_dir or pyqt_core:
            blockers.append({"component": "PyQt5（随 PyInstaller 打入，dist-info 可能已精简）",
                             "reason": "Riverbank GPL-3.0 发行版"})
        else:
            warnings.append("包内未发现 PyQt5 运行文件（若这是 LuHui播放器 完整便携包则说明打包不完整）")

    lic_text = _read(find_rel("LICENSE") or Path("/nonexistent"))
    if "GNU GENERAL PUBLIC LICENSE" in lic_text and "Version 3" in lic_text:
        blockers.insert(0, {"component": "项目自有代码",
                            "reason": "随包 LICENSE 为 GPL-3.0（闭源路线需版权人改许可）"})
    # 去重
    uniq: list[dict[str, str]] = []
    seen_c = set()
    for b in blockers:
        if b["component"] not in seen_c:
            uniq.append(b)
            seen_c.add(b["component"])

    return {
        "root": str(root_p),
        "gpl_distribution_ready": not compliance_errors,
        "closed_source_ready": not uniq and not compliance_errors,
        "compliance_errors": compliance_errors,
        "warnings": warnings,
        "closed_source_blockers": uniq,
        "ffmpeg": ff_info,
        "mpv": mpv_info,
        "python_packages": pkgs,
        "corresponding_commit": (stamp or {}).get("git_commit", ""),
    }


def to_markdown(rep: dict[str, Any]) -> str:
    lines = [
        "# LuHui播放器 商业许可与合规审计",
        "",
        f"- 审计目录：`{rep['root']}`",
        f"- 对应源码 commit：`{rep.get('corresponding_commit') or '（无）'}`",
        f"- GPLv3 开源路线（可收费销售）随包合规就绪：**{'是' if rep['gpl_distribution_ready'] else '否'}**",
        f"- 闭源授权路线可直接放行：**{'是' if rep['closed_source_ready'] else '否'}**",
        "",
        "## GPLv3 随包交付义务检查（缺失即不合规）",
    ]
    if rep["compliance_errors"]:
        lines += [f"- [FAIL] {e}" for e in rep["compliance_errors"]]
    else:
        lines.append("- [PASS] 许可全文、THIRD_PARTY_NOTICES、SOURCE.txt、SOURCE-STAMP、字体 OFL、隐私与密钥检查全部通过")
    lines += ["", "## 闭源路线阻塞项（仅闭源售卖需要处理）"]
    lines += [f"- **{b['component']}**：{b['reason']}" for b in rep["closed_source_blockers"]]
    lines += ["", "## 内核实测摘要", "",
              f"- FFmpeg：`{rep['ffmpeg'].get('family')}`", "",
              "本报告是工程自动核对结果，不替代执业律师的正式法律意见。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root")
    ap.add_argument("--json", dest="json_out")
    ap.add_argument("--md", dest="md_out")
    ap.add_argument("--strict-closed-source", action="store_true")
    ap.add_argument("--no-run-binaries", action="store_true")
    args = ap.parse_args(argv)
    rep = audit_package(args.root, run_binaries=not args.no_run_binaries)
    text_md = to_markdown(rep)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        Path(args.md_out).write_text(text_md, encoding="utf-8")
    print(text_md)
    if rep["compliance_errors"]:
        return 1
    if args.strict_closed_source and rep["closed_source_blockers"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
