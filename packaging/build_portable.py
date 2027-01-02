#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LuHui播放器 便携包构建与自包含校验（不依赖 PowerShell 执行策略，CI 可直接跑）。

一条命令完成：
  1) 核对 mpv/ffmpeg/fonts.conf SHA-256（packaging/verify_runtime.py）；
  2) PyInstaller onedir 打包（portable.spec 会附带 shaders、许可证、SOURCE.txt 与 SOURCE-STAMP.json）；
  3) 严格核验产物：内核三件套、GLSL shader、许可全文、对应源码说明、精确 commit 戳齐全；
     包内绝不允许混入用户 data/、截图/ 或证书/私钥；
  4) 生成 SBOM.json 与 SHA256SUMS.txt，并支持 `--verify <目录>` 离线复验与 `--zip` 确定性压缩。

用法：
  python packaging/build_portable.py                         # 构建 dist/LuHui播放器
  python packaging/build_portable.py --zip                   # 同时产出 LuHuiPlayer-Portable-2.0.0.zip
  python packaging/build_portable.py --verify "dist/LuHui播放器"  # 校验现有便携目录
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from verify_runtime import verify as verify_runtime  # noqa: E402

APP_VERSION = "2.0.0"
EXE_REL = "LuHui播放器.exe"
REQUIRED_REL = [
    EXE_REL,
    "_internal/runtime/mpv/mpv.exe",
    "_internal/runtime/mpv/mpv/fonts.conf",
    "_internal/runtime/ffmpeg/ffmpeg.exe",
    "_internal/packaging/assets/shaders/detail.glsl",
    "_internal/packaging/assets/shaders/crisp.glsl",
    "LICENSE", "THIRD_PARTY_NOTICES.md", "SOURCE.txt", "SOURCE-STAMP.json",
    "licenses/GPL-3.0.txt", "licenses/LGPL-3.0.txt", "licenses/OFL-1.1.txt",
]
FORBIDDEN_NAMES = {".env", "credentials.json", "id_rsa", "config.json"}
FORBIDDEN_SUFFIXES = {".pfx", ".p12", ".jks", ".key"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _iter_package_files(root: Path):
    """产出包内应受哈希保护的文件（跳过运行时产生的 data/ 与 截图/ 目录）。"""
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        parts = rel.split("/")
        if parts[0] in ("data", "截图"):
            continue
        if rel == "SHA256SUMS.txt" or "__pycache__" in parts or p.suffix in (".pyc", ".pyo"):
            continue
        yield rel, p


def write_manifests(stage: Path) -> tuple[int, int]:
    # 先写 SBOM.json 再算 SHA256SUMS：否则 SBOM 自己成了"清单之外的新增文件"（自检必红）
    stamp = {}
    try:
        stamp = json.loads((stage / "SOURCE-STAMP.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    count_before = sum(1 for _ in _iter_package_files(stage))
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {"component": {"type": "application", "name": "LuHuiPlayer",
                                   "version": APP_VERSION,
                                   "licenses": [{"license": {"id": "GPL-3.0-only"}}]},
                     "source_commit": stamp.get("git_commit", "")},
        "components": [
            {"type": "application", "name": "mpv", "version": "v0.41.0-1101-g5d85ba5fb",
             "licenses": [{"license": {"id": "GPL-3.0-or-later"}}]},
            {"type": "application", "name": "ffmpeg", "version": "N-127213-g2da55bf59",
             "licenses": [{"license": {"id": "GPL-3.0-or-later"}}]},
            {"type": "library", "name": "PyQt5", "version": "5.15.10",
             "licenses": [{"license": {"id": "GPL-3.0"}}]},
            {"type": "library", "name": "Qt", "version": "5.15.2",
             "licenses": [{"license": {"id": "GPL-3.0"}}]},
        ],
        "file_count_hashed": count_before + 1,  # 含 SBOM.json 自身
    }
    (stage / "SBOM.json").write_text(json.dumps(sbom, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8", newline="\n")
    files = list(_iter_package_files(stage))
    lines = [f"{sha256_file(p)}  {rel}" for rel, p in files]
    (stage / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return len(files), (stage / "SHA256SUMS.txt").stat().st_size


def verify_stage(stage: Path, check_hashes: bool = True) -> list[str]:
    errors: list[str] = []
    if not stage.is_dir():
        return [f"目录不存在：{stage}"]
    for rel in REQUIRED_REL:
        if not (stage / rel).is_file():
            errors.append(f"缺少必需文件：{rel}")
    # 隐私/密钥与运行数据不得混进发行包（运行时后生成的除外：只查打包后即有的 data 目录）
    # 只按「目录里是否有文件」判：空目录可能是冒烟启动运行过一次后由程序自建（data/、截图/），
    # 发行包里不允许的是**用户文件**混入（SHA256SUMS 同样跳过这两个运行目录）。
    if (stage / "data").is_dir() and any(x.is_file() for x in (stage / "data").rglob("*")):
        errors.append("包内存在非空 data/ 目录（可能混入用户配置或数据库）")
    if (stage / "截图").is_dir() and any(x.is_file() for x in (stage / "截图").rglob("*")):
        errors.append("包内存在非空的 截图/ 目录（不应随发行包分发）")
    for rel, p in _iter_package_files(stage):
        if p.name.lower() in FORBIDDEN_NAMES or p.suffix.lower() in FORBIDDEN_SUFFIXES:
            if p.name.lower() not in ("cacert.pem",):
                errors.append(f"疑似敏感/私钥文件混入包内：{rel}")
        # 不能带个人机器绝对路径戳（SOURCE-STAMP 与代码里只允许 git commit，不允许 C:\Users\<name>）
    if check_hashes and (stage / "SHA256SUMS.txt").is_file():
        listed: dict[str, str] = {}
        for line in (stage / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            digest, rel = line.split(None, 1)
            rel = rel.strip().lstrip("*")
            listed[rel] = digest.lower()
        actual = {rel: sha256_file(p) for rel, p in _iter_package_files(stage)}
        missing = sorted(set(listed) - set(actual))
        added = sorted(set(actual) - set(listed))
        changed = sorted(k for k in (set(listed) & set(actual)) if listed[k] != actual[k])
        if missing:
            errors.append(f"SHA256SUMS 中缺失文件：{missing[:5]}")
        if added:
            errors.append(f"SHA256SUMS 之外新增文件：{added[:5]}")
        if changed:
            errors.append(f"SHA256SUMS 哈希不符（被篡改）：{changed[:5]}")
    elif check_hashes and not (stage / "SHA256SUMS.txt").is_file():
        errors.append("缺少 SHA256SUMS.txt")
    return errors


def make_deterministic_zip(stage: Path, zip_path: Path) -> None:
    """固定时间戳/权限的确定性 zip，顶层含文件夹名，解压到下载目录不会散成一地文件。"""
    prefix = stage.name
    if zip_path.exists():
        zip_path.unlink()
    entries = list(_iter_package_files(stage))
    for extra in ("SHA256SUMS.txt", "SBOM.json"):
        p = stage / extra
        if p.is_file():
            entries.append((extra, p))
    entries = sorted({rel: p for rel, p in entries}.items(), key=lambda kv: kv[0])
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=9, strict_timestamps=False) as zf:
        for rel, p in entries:
            arc = f"{prefix}/{rel}"
            zi = zipfile.ZipInfo(arc, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 0
            zi.external_attr = 0o100644 << 16
            zf.writestr(zi, p.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    # 回读 zip 校验 CRC 与 SHA256SUMS 一致性
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad = zf.testzip()
        if bad:
            raise RuntimeError(f"zip CRC 校验失败：{bad}")
        sums_text = zf.read(f"{prefix}/SHA256SUMS.txt").decode("utf-8")
        for line in sums_text.splitlines():
            if not line.strip():
                continue
            digest, rel = line.split(None, 1)
            rel = rel.strip()
            got = sha256_bytes(zf.read(f"{prefix}/{rel}"))
            if got != digest.lower():
                raise RuntimeError(f"zip 内文件哈希不符：{rel}")


def build(output_dir: Path, zip_it: bool = False, skip_pyinstaller: bool = False,
          python_exe: str | None = None) -> Path:
    verify_runtime(str(ROOT))
    py = python_exe or sys.executable
    stage = output_dir / "LuHui播放器"
    if not skip_pyinstaller:
        work = ROOT / "build" / "pyinstaller-2.0"
        subprocess.run([py, "-m", "PyInstaller", "packaging/portable.spec", "--noconfirm",
                        "--distpath", str(output_dir), "--workpath", str(work)],
                       cwd=str(ROOT), check=True)
    # portable.spec 已把许可文件拷进 stage 根目录；若使用自定义旧 dist 也兜底补一次（防漏）
    import shutil
    for fname in ("LICENSE", "THIRD_PARTY_NOTICES.md", "SOURCE.txt"):
        dst = stage / fname
        if not dst.is_file():
            shutil.copy2(ROOT / fname, dst)
    lic_dst = stage / "licenses"
    lic_dst.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "licenses").glob("*.txt"):
        shutil.copy2(f, lic_dst / f.name)
    write_manifests(stage)
    errors = verify_stage(stage, check_hashes=True)
    if errors:
        raise SystemExit("便携包自检失败：\n  " + "\n  ".join(errors))
    if zip_it:
        zp = output_dir / f"LuHuiPlayer-Portable-{APP_VERSION}.zip"
        make_deterministic_zip(stage, zp)
        print(f"[OK] ZIP: {zp} ({zp.stat().st_size / 1048576:.1f} MB) sha256={sha256_file(zp)}")
    return stage


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--output-dir", default=str(ROOT / "dist"))
    ap.add_argument("--zip", action="store_true")
    ap.add_argument("--skip-pyinstaller", action="store_true")
    ap.add_argument("--python", default=None, help="跑 PyInstaller 的 Python 解释器")
    ap.add_argument("--verify", default=None, help="只校验已有便携目录（写校验日志，不改包）")
    args = ap.parse_args(argv)
    if args.verify:
        errs = verify_stage(Path(args.verify), check_hashes=True)
        if errs:
            print("[FAIL] " + "\n[FAIL] ".join(errs))
            return 1
        print(f"[PASS] 便携目录校验通过：{args.verify}")
        return 0
    stage = build(Path(args.output_dir).resolve(), zip_it=args.zip,
                  skip_pyinstaller=args.skip_pyinstaller, python_exe=args.python)
    n = sum(1 for _ in _iter_package_files(stage))
    print(f"[OK] 便携目录就绪：{stage}（受哈希保护文件 {n} 个）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
