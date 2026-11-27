# -*- coding: utf-8 -*-
"""链接工作树的 .git 是文件，防泄漏扫描仍必须只扫 git 跟踪文件。"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location(
    "luhui_ci_leak_scan", os.path.join(ROOT, "tests", "ci_leak_scan.py"))
leak_scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(leak_scan)


class LeakScanWorktreeTests(unittest.TestCase):
    def test_git_file_selects_tracked_files(self):
        with tempfile.TemporaryDirectory() as data:
            with open(os.path.join(data, ".git"), "w", encoding="utf-8") as fh:
                fh.write("gitdir: somewhere")
            with open(os.path.join(data, "tracked.txt"), "w", encoding="utf-8") as fh:
                fh.write("tracked")
            with open(os.path.join(data, "ignored.log"), "w", encoding="utf-8") as fh:
                fh.write("ignored")
            with patch.object(leak_scan, "_git_files", return_value=["tracked.txt"]):
                self.assertEqual(["tracked.txt"], list(leak_scan._iter(data)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
