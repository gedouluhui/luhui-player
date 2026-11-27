# -*- coding: utf-8 -*-
"""坏配置不得把声音/画面推到极端或把非法枚举送进 mpv。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from app import config as cfgmod
from app.engine import tweaks


class ConfigValidationTests(unittest.TestCase):
    def test_invalid_values_fall_back_and_are_reported(self):
        with tempfile.TemporaryDirectory() as data:
            path = os.path.join(data, "config.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({
                    "eq_31": float("nan"),
                    "eq_preamp": float("inf"),
                    "brightness": float("nan"),
                    "tone_mapping": "bogus",
                    "mute": "false",
                    "resume": "maybe",
                    "volume": "loud",
                }, fh)
            cfg = cfgmod.Config(path)
            self.assertEqual(0.0, cfg["eq_31"])
            self.assertEqual(0.0, cfg["eq_preamp"])
            self.assertEqual(0.0, cfg["brightness"])
            self.assertEqual("auto", cfg["tone_mapping"])
            self.assertFalse(cfg["mute"])
            self.assertTrue(cfg["resume"])
            self.assertEqual(100, cfg["volume"])
            self.assertIn("eq_31", cfg.invalid)
            self.assertIn("tone_mapping", cfg.invalid)
            args = tweaks.startup_args(cfg)
            self.assertIn("--brightness=0.0", args)
            self.assertIn("--tone-mapping=auto", args)

    def test_valid_values_are_preserved(self):
        with tempfile.TemporaryDirectory() as data:
            path = os.path.join(data, "config.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({
                    "eq_31": 3.5,
                    "eq_preamp": -2.0,
                    "brightness": 7,
                    "tone_mapping": "hable",
                    "mute": True,
                    "resume": False,
                    "volume": 125,
                }, fh)
            cfg = cfgmod.Config(path)
            self.assertEqual(3.5, cfg["eq_31"])
            self.assertEqual(-2.0, cfg["eq_preamp"])
            self.assertEqual(7.0, cfg["brightness"])
            self.assertEqual("hable", cfg["tone_mapping"])
            self.assertTrue(cfg["mute"])
            self.assertFalse(cfg["resume"])
            self.assertEqual(125, cfg["volume"])
            self.assertEqual({}, cfg.invalid)


if __name__ == "__main__":
    unittest.main(verbosity=2)
