# -*- coding: utf-8 -*-
"""从便携版 ZIP 中只提取仓库固定清单要求的 mpv/ffmpeg 文件。"""
from __future__ import annotations

import argparse
import os
import zipfile

TARGETS = {
    "runtime/mpv/mpv.exe": "_internal/runtime/mpv/mpv.exe",
    "runtime/mpv/mpv/fonts.conf": "_internal/runtime/mpv/mpv/fonts.conf",
    "runtime/ffmpeg/ffmpeg.exe": "_internal/runtime/ffmpeg/ffmpeg.exe",
}
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MAX_FILE_BYTES = 256 * 1024 * 1024


def check_size(info, already: int) -> int:
    size = int(getattr(info, "file_size", 0) or 0)
    if size > MAX_FILE_BYTES or already + size > MAX_TOTAL_BYTES:
        raise ValueError("运行时 ZIP 条目超过安全大小上限")
    return already + size


def extract_runtime(archive: str, root: str) -> list[str]:
    root = os.path.abspath(root)
    found: dict[str, bytes] = {}
    total = 0
    with zipfile.ZipFile(archive, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            for rel, suffix in TARGETS.items():
                if rel in found:
                    continue
                if name.endswith(suffix):
                    total = check_size(info, total)
                    found[rel] = zf.read(info)
                    break
    missing = [rel for rel in TARGETS if rel not in found]
    if missing:
        raise ValueError("发布 ZIP 缺少运行时文件：" + "、".join(missing))
    written: list[str] = []
    for rel, payload in found.items():
        dest = os.path.abspath(os.path.join(root, rel))
        expected = os.path.abspath(os.path.join(root, rel.replace("/", os.sep)))
        if dest != expected or os.path.commonpath([root, dest]) != os.path.abspath(root):
            raise ValueError(f"非法目标路径：{rel}")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(payload)
        written.append(dest)
    return written


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive")
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    args = parser.parse_args()
    for path in extract_runtime(args.archive, args.root):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
