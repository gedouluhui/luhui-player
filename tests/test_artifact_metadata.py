# -*- coding: utf-8 -*-
"""发布产物元数据：SBOM 与 SHA-256 校验文件。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location(
    "luhui_artifact_metadata", os.path.join(ROOT, "packaging", "artifact_metadata.py"))
artifact_metadata = importlib.util.module_from_spec(spec)
spec.loader.exec_module(artifact_metadata)


class ArtifactMetadataTests(unittest.TestCase):
    def test_sbom_records_pinned_dependencies_and_runtime_hashes(self):
        with tempfile.TemporaryDirectory() as data:
            root = os.path.join(data, "repo")
            dist = os.path.join(data, "dist")
            os.makedirs(root)
            os.makedirs(dist)
            os.makedirs(os.path.join(root, "packaging"))
            with open(os.path.join(root, "requirements.txt"), "w", encoding="utf-8") as fh:
                fh.write("PyQt5==5.15.10\nPyInstaller==6.22.3\n")
            digest = hashlib.sha256(b"runtime").hexdigest()
            with open(os.path.join(root, "packaging", "runtime_checksums.sha256"), "w", encoding="utf-8") as fh:
                fh.write(f"{digest}  runtime/mpv/mpv.exe\n")
            out = artifact_metadata.write_sbom(root, dist, "1.1.0.0")
            with open(out, encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual("CycloneDX", payload["bomFormat"])
            names = {c["name"]: c for c in payload["components"]}
            self.assertEqual("5.15.10", names["PyQt5"]["version"])
            self.assertEqual(digest, names["mpv.exe"]["hashes"][0]["content"])

    def test_checksums_cover_artifact_files(self):
        with tempfile.TemporaryDirectory() as data:
            with open(os.path.join(data, "a.txt"), "wb") as fh:
                fh.write(b"abc")
            out = artifact_metadata.write_checksums(data)
            with open(out, encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn(hashlib.sha256(b"abc").hexdigest(), text)
            self.assertIn("a.txt", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
