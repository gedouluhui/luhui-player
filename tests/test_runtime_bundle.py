# -*- coding: utf-8 -*-
"""从发布 ZIP 安全提取固定运行时文件，拒绝 Zip Slip 与缺件。"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location(
    "luhui_prepare_runtime", os.path.join(ROOT, "packaging", "prepare_runtime.py"))
prepare_runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare_runtime)


class RuntimeBundleTests(unittest.TestCase):
    def test_extract_only_required_runtime_files(self):
        with tempfile.TemporaryDirectory() as data:
            archive = os.path.join(data, "portable.zip")
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("LuHui播放器/_internal/runtime/mpv/mpv.exe", b"mpv")
                zf.writestr("LuHui播放器/_internal/runtime/mpv/mpv/fonts.conf", b"fonts")
                zf.writestr("LuHui播放器/_internal/runtime/ffmpeg/ffmpeg.exe", b"ffmpeg")
                zf.writestr("../../evil.txt", b"evil")
            root = os.path.join(data, "repo")
            prepare_runtime.extract_runtime(archive, root)
            self.assertEqual(b"mpv", Path(root, "runtime", "mpv", "mpv.exe").read_bytes())
            self.assertEqual(b"fonts", Path(root, "runtime", "mpv", "mpv", "fonts.conf").read_bytes())
            self.assertEqual(b"ffmpeg", Path(root, "runtime", "ffmpeg", "ffmpeg.exe").read_bytes())
            self.assertFalse(os.path.exists(os.path.join(data, "evil.txt")))

    def test_oversized_runtime_entry_is_rejected(self):
        with self.assertRaises(ValueError):
            prepare_runtime.check_size(SimpleNamespace(file_size=prepare_runtime.MAX_TOTAL_BYTES + 1), 0)

    def test_missing_required_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as data:
            archive = os.path.join(data, "bad.zip")
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("_internal/runtime/mpv/mpv.exe", b"mpv")
            with self.assertRaises(ValueError):
                prepare_runtime.extract_runtime(archive, os.path.join(data, "repo"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
