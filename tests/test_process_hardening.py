# -*- coding: utf-8 -*-
"""启动事务与 GIF spawn 取消竞态：失败可回滚，取消必须真杀进程。"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from app import config as cfgmod
from app.engine import gif, player, poolkit


class FakeProc:
    pid = 1234

    def __init__(self):
        self.terminated = False
        self.killed = False
        self.stdout = io.BytesIO(b"")

    def poll(self):
        return None

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0


class DummyIpc:
    def __init__(self, path):
        self.path = path

    def close(self):
        pass


class ProcessHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = cfgmod.Config(path=os.path.join(self.tmp.name, "config.json"))
        self.player = player.MpvPlayer(self.cfg)

    def tearDown(self):
        self.player._quitting = True
        self.tmp.cleanup()

    def test_log_dir_failure_does_not_escape_qt_slot(self):
        blocker = os.path.join(self.tmp.name, "blocker")
        with open(blocker, "w", encoding="utf-8") as fh:
            fh.write("not a directory")
        with patch.object(cfgmod, "MPV_EXE", __file__), \
             patch.object(cfgmod, "LOG_DIR", os.path.join(blocker, "logs")), \
             patch("app.engine.player.subprocess.Popen") as popen:
            try:
                ok = self.player.begin_start(0)
            except Exception as exc:
                self.fail(f"begin_start leaked OSError into Qt slot: {exc}")
            self.assertFalse(ok)
            popen.assert_not_called()

    def test_job_binding_failure_is_visible(self):
        proc = FakeProc()
        logs = []
        self.player.sig_log.connect(logs.append)
        with patch.object(cfgmod, "MPV_EXE", __file__), \
             patch("app.engine.player.subprocess.Popen", return_value=proc), \
             patch("app.engine.player.MpvIpc", DummyIpc), \
             patch("app.engine.player.win32.assign_to_kill_job", return_value=False):
            self.assertTrue(self.player.begin_start(0))
        self.assertTrue(any("Job" in text or "进程树" in text for text in logs), logs)

    def test_ipc_constructor_failure_kills_spawned_process(self):
        proc = FakeProc()
        with patch.object(cfgmod, "MPV_EXE", __file__), \
             patch("app.engine.player.subprocess.Popen", return_value=proc), \
             patch("app.engine.player.MpvIpc", side_effect=RuntimeError("ipc boom")):
            try:
                ok = self.player.begin_start(0)
            except Exception as exc:
                self.fail(f"begin_start leaked constructor failure: {exc}")
            self.assertFalse(ok)
        self.assertTrue(proc.terminated or proc.killed)

    def test_gif_cancel_during_spawn_kills_returned_process(self):
        params = {"exe": "ffmpeg", "video": "input.mp4", "start": 0.0,
                  "dur": 1.0, "width": 320, "fps": 10,
                  "out": os.path.join(self.tmp.name, "clip.gif")}
        job = gif.GifJob(1, params)
        proc = FakeProc()

        def spawn(job_arg, cmd, **kwargs):
            job.cancel()
            return proc

        with patch.object(poolkit, "spawn", side_effect=spawn):
            job.run()
        self.assertTrue(proc.killed, "cancel arrived before proc publication but process survived")


if __name__ == "__main__":
    unittest.main(verbosity=2)
