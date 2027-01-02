# -*- mode: python ; coding: utf-8 -*-
"""onedir 便携版：exe 旁边留 _internal/（运行时与只读资源），数据写在 exe 同级。

为什么是 onedir 而不是 onefile：onefile 每次启动都要把 250MB 内核解压到临时目录，
首播要多等数秒，杀软也会对每次自解压重新扫描。用户要的是"打开文件夹双击 exe"，
onedir 正好是这个形状，且升级时只需换掉 exe 与 _internal。

2.0.0：
  · GLSL shader 目录、GPL 许可文本、第三方许可全文与 SOURCE.txt 随包交付；
  · 排除外壳未 import 的 Qt 子模块（Qml/Quick/Pdf/WebSockets/VirtualKeyboard 等），
    不白背几十 MB DLL，也缩小杀软误报与许可面；
  · COLLECT 后把许可/源码说明同步放到 exe 同级根目录，开箱可见、符合 GPLv3 §4/§6。
"""
import json
import os
import shutil
import subprocess

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
NAME = "LuHui播放器"

# 外部二进制零盲信：开打之前先按仓库里的 checksums.sha256 核对 mpv/ffmpeg。
# 换内核版本时同步更新 packaging/runtime_checksums.sha256，否则这里会停下。
import sys as _sys
_sys.path.insert(0, os.path.join(ROOT, "packaging"))
from verify_runtime import verify as _verify_runtime  # noqa: E402

_verify_runtime(ROOT)

assets = os.path.join(ROOT, "packaging", "assets")
runtime = os.path.join(ROOT, "runtime")


def _git_head() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT,
            stderr=subprocess.DEVNULL, timeout=10).decode("ascii").strip()
    except Exception:
        return ""


# 构建来源戳（写进 gitignore 的 build/，不污染仓库；二进制包内 _internal/SOURCE-STAMP.json 可查精确 commit）
_stamp_dir = os.path.join(ROOT, "build", "source-stamp")
os.makedirs(_stamp_dir, exist_ok=True)
_stamp_path = os.path.join(_stamp_dir, "SOURCE-STAMP.json")
with open(_stamp_path, "w", encoding="utf-8", newline="\n") as _fh:
    json.dump({
        "product": "LuHuiPlayer",
        "version": "2.0.0",
        "git_commit": _git_head(),
        "mpv_source_commit": "5d85ba5fb314c34e9b959380265a462b87625c8c",
        "ffmpeg_source_commit": "2da55bf59a68801a8157ab141a487196ce3416a8",
    }, _fh, ensure_ascii=False, indent=2)

# (源, _MEIPASS 内的相对目录)。app/config.py 的 BUNDLE_DIR 与 theme._bundle_base()
# 都指向 _MEIPASS，所以这里的落点必须与它们拼出的路径一一对应。
DATA_MAP = [
    (os.path.join(assets, "ui"), "packaging/assets/ui"),
    (os.path.join(assets, "fonts"), "packaging/assets/fonts"),
    (os.path.join(assets, "shaders"), "packaging/assets/shaders"),
    (os.path.join(assets, "app.ico"), "packaging/assets"),
    (os.path.join(assets, "app-256.png"), "packaging/assets"),
    (os.path.join(runtime, "mpv", "mpv.exe"), "runtime/mpv"),
    (os.path.join(runtime, "mpv", "mpv", "fonts.conf"), "runtime/mpv/mpv"),
    (os.path.join(runtime, "ffmpeg", "ffmpeg.exe"), "runtime/ffmpeg"),
    (os.path.join(ROOT, "LICENSE"), "."),
    (os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), "."),
    (os.path.join(ROOT, "SOURCE.txt"), "."),
    (os.path.join(ROOT, "licenses"), "licenses"),
    (_stamp_path, "."),
]

for src, _dest in DATA_MAP:
    if not os.path.exists(src):
        raise SystemExit(f"缺少打包资源：{src}")

datas = DATA_MAP

a = Analysis(
    [os.path.join(ROOT, "packaging", "portable_entry.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "scipy",
        "pandas",
        "PIL",
        "IPython",
        "pytest",
        # 外壳纯 QWidget 自绘（已 AST/全文核对无 import），裁掉未用 Qt 模块减小体积与攻击面
        "PyQt5.QtQml",
        "PyQt5.QtQuick",
        "PyQt5.QtQmlModels",
        "PyQt5.QtPdf",
        "PyQt5.QtWebSockets",
        "PyQt5.QtVirtualKeyboard",
        "PyQt5.QtWebEngineWidgets",
        "PyQt5.QtMultimedia",
        "PyQt5.QtPrintSupport",
        "PyQt5.QtSql",
        "PyQt5.QtTest",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=os.path.join(assets, "app.ico"),
    manifest=os.path.join(ROOT, "packaging", "app.manifest"),
    version=os.path.join(ROOT, "packaging", "portable_version.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=NAME,
)

# 落到 exe 同级根目录（手动 pyinstaller 与 build_portable.py 都生效）：GPL 许可/声明/源码获取一眼可见
_dist_root = globals().get("DISTPATH", os.path.join(ROOT, "dist"))
_stage_root = os.path.join(_dist_root, NAME)
for _fname in ("LICENSE", "THIRD_PARTY_NOTICES.md", "SOURCE.txt"):
    shutil.copy2(os.path.join(ROOT, _fname), os.path.join(_stage_root, _fname))
shutil.copytree(os.path.join(ROOT, "licenses"),
                os.path.join(_stage_root, "licenses"), dirs_exist_ok=True)
shutil.copy2(_stamp_path, os.path.join(_stage_root, "SOURCE-STAMP.json"))
