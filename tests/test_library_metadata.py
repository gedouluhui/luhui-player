# -*- coding: utf-8 -*-
"""媒体库元数据探测与组合筛选。"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from PyQt5.QtWidgets import QApplication

from app import config as cfgmod
from app.engine import library
from app.engine.posters import PosterStore
from app.engine.thumbs import ThumbStore
from app.ui.library_panel import LibraryPanel


class LibraryMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_parse_media_info_from_ffmpeg_stderr(self):
        text = """Input #0, mov,mp4, from 'x.mp4':
  Duration: 00:10:01.25, start: 0.000000, bitrate: 5000 kb/s
  Stream #0:0(und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(progressive), 3840x2160 [SAR 1:1 DAR 16:9], 60 fps
  Stream #0:1(und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, 5.1, fltp
"""
        info = library.parse_media_info(text)
        self.assertEqual(601.25, info["dur"])
        self.assertEqual(3840, info["width"])
        self.assertEqual(2160, info["height"])
        self.assertEqual("h264", info["vcodec"])
        self.assertEqual("aac", info["acodec"])
        self.assertEqual(48000, info["sample_rate"])
        self.assertEqual("5.1", info["channels"])

    def test_probe_media_reads_real_sample(self):
        if not os.path.isfile(cfgmod.FFMPEG_EXE):
            self.skipTest("runtime ffmpeg is covered by ci_runtime_smoke.py")
        sample = os.path.join(HERE, "samples", "gelu-sample-1.mp4")
        info = library.probe_media(cfgmod.FFMPEG_EXE, sample)
        self.assertGreater(info["dur"], 0)
        self.assertGreater(info["width"], 0)
        self.assertGreater(info["height"], 0)
        self.assertTrue(info["vcodec"])

    def test_cache_keys_use_nanosecond_mtime(self):
        with tempfile.TemporaryDirectory() as data:
            path = os.path.join(data, "same-size.mp4")
            with open(path, "wb") as fh:
                fh.write(b"x" * 128)
            posters = PosterStore("no-ffmpeg.exe", os.path.join(data, "posters"))
            thumbs = ThumbStore("no-ffmpeg.exe", os.path.join(data, "thumbs"))
            stamp = 1_700_000_000_000_000_000
            os.utime(path, ns=(stamp, stamp))
            before = (posters.key_for(path), thumbs.key_for(path, 10.0))
            os.utime(path, ns=(stamp, stamp + 1_000_000))
            after = (posters.key_for(path), thumbs.key_for(path, 10.0))
            self.assertNotEqual(before[0], after[0])
            self.assertNotEqual(before[1], after[1])
            posters.deleteLater()
            thumbs.deleteLater()

    def test_old_index_without_metadata_is_reprobed(self):
        with tempfile.TemporaryDirectory() as data:
            sample = os.path.join(HERE, "samples", "gelu-sample-1.mp4")
            path = os.path.join(data, "clip.mp4")
            with open(sample, "rb") as src, open(path, "wb") as dst:
                dst.write(src.read())
            st = os.stat(path)
            old = {library._norm_path(path): {"size": st.st_size, "mtime": st.st_mtime,
                                               "dur": 10.0}}
            job = library.ScanJob("ffmpeg", [data], old)
            got = {}
            job.sig.done.connect(lambda items, index, detail: got.update(items=items, index=index))
            with patch.object(library, "probe_media", return_value={
                    "dur": 10.0, "width": 1280, "height": 720,
                    "vcodec": "h264", "acodec": "aac", "sample_rate": 48000,
                    "channels": "stereo"}) as probe:
                job.run()
            self.assertTrue(probe.called)
            self.assertEqual(1280, got["items"][0]["width"])
            self.assertEqual(2, got["index"][library._norm_path(path)]["meta_version"])

    def test_library_panel_filters_resolution_and_watch_state(self):
        with tempfile.TemporaryDirectory() as data:
            cfg = cfgmod.Config(path=os.path.join(data, "config.json"))
            lib = library.Library(cfgmod.FFMPEG_EXE, os.path.join(data, "library.json"), [])
            posters = PosterStore(os.path.join(data, "no-ffmpeg.exe"), os.path.join(data, "posters"))
            panel = LibraryPanel(lib, posters, cfg)
            items = [
                {"path": os.path.join(data, "uhd.mkv"), "name": "uhd.mkv", "size": 1000,
                 "mtime": 1.0, "dur": 100.0, "width": 3840, "height": 2160,
                 "vcodec": "hevc", "acodec": "aac", "ext": ".mkv"},
                {"path": os.path.join(data, "hd.mkv"), "name": "hd.mkv", "size": 1000,
                 "mtime": 1.0, "dur": 100.0, "width": 1920, "height": 1080,
                 "vcodec": "h264", "acodec": "aac", "ext": ".mkv"},
            ]
            cfg.remember_position(items[1]["path"], 50.0, 100.0)
            panel.set_items(items)
            self.assertEqual(2, len(panel._shown))
            panel.res_filter.setCurrentIndex(1)  # 4K
            self.assertEqual(["uhd.mkv"], [e["name"] for e in panel._shown])
            panel.res_filter.setCurrentIndex(0)
            panel.watch_filter.setCurrentIndex(1)  # 未看完
            self.assertEqual(["hd.mkv"], [e["name"] for e in panel._shown])
            panel.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
