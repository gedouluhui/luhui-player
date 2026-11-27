# -*- coding: utf-8 -*-
"""HDR/10-bit 滤镜链不得强制降成 8-bit，解码失败必须上报到界面。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from app import config as cfgmod
from app.engine import transform
from app.engine.player import MpvPlayer


class FakeIpc:
    def __init__(self):
        self.sent = []

    def fire(self, command):
        self.sent.append(list(command))


class HdrPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = cfgmod.Config(path=os.path.join(self.tmp.name, "config.json"))
        self.cfg["mirror_h"] = True

    def tearDown(self):
        self.tmp.cleanup()

    def test_ten_bit_chain_keeps_ten_bit_format(self):
        chain = transform.build_chain(self.cfg, ten_bit=True)
        self.assertTrue(chain.startswith("format=yuv420p10,"), chain)
        self.assertIn("hflip", chain)
        self.assertNotIn("format=yuv420p,", chain)

    def test_eight_bit_chain_keeps_existing_compatibility_path(self):
        chain = transform.build_chain(self.cfg, ten_bit=False)
        self.assertTrue(chain.startswith("format=yuv420p,"), chain)

    def test_pixel_format_detection(self):
        self.assertTrue(transform.is_ten_bit({"hw-pixelformat": "p010"}))
        self.assertTrue(transform.is_ten_bit({"pixelformat": "yuv420p10le"}))
        self.assertTrue(transform.is_ten_bit({"hw-pixelformat": "rgb30"}))
        self.assertFalse(transform.is_ten_bit({"hw-pixelformat": "nv12"}))
        self.assertFalse(transform.is_ten_bit({"pixelformat": "yuv420p"}))
        self.assertIsNone(transform.is_ten_bit({}))

    def test_video_params_switch_reapplies_ten_bit_chain(self):
        player = MpvPlayer(self.cfg)
        ipc = FakeIpc()
        player._ipc = ipc
        player._apply("video-out-params", {"hw-pixelformat": "p010"})
        self.assertTrue(any(c[:4] == ["change-list", "vf", "set", "format=yuv420p10,hflip"]
                            for c in ipc.sent), ipc.sent)

    def test_unknown_video_params_do_not_force_eight_bit_chain(self):
        player = MpvPlayer(self.cfg)
        ipc = FakeIpc()
        player._ipc = ipc
        player._apply("video-out-params", {})
        self.assertEqual([], ipc.sent)

    def test_decode_error_emits_user_visible_signal(self):
        player = MpvPlayer(self.cfg)
        errors = []
        try:
            player.sig_playback_error.connect(errors.append)
        except AttributeError as exc:
            self.fail(f"sig_playback_error is missing: {exc}")
        player._on_end_file({"reason": "error", "file": "broken.mkv"})
        self.assertEqual(["broken.mkv"], errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
