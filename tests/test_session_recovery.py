# -*- coding: utf-8 -*-
"""崩溃恢复必须保留完整队列、当前索引和真实播放位置。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from app import config as cfgmod
from app.engine.player import MpvPlayer


class FakeIpc:
    def __init__(self):
        self.sent = []

    def fire(self, command):
        self.sent.append(list(command))

    def close(self):
        pass


class ExitedProc:
    def wait(self):
        return 1

    def poll(self):
        return 1


class LiveProc(ExitedProc):
    def poll(self):
        return None


class SessionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = cfgmod.Config(path=os.path.join(self.tmp.name, "config.json"))
        self.player = MpvPlayer(self.cfg)
        self.ipc = FakeIpc()
        self.player._ipc = self.ipc
        self.files = []
        for name in ("ep1.mkv", "ep2.mkv", "ep3.mkv"):
            path = os.path.join(self.tmp.name, name)
            with open(path, "wb"):
                pass
            self.files.append(path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_capture_session_uses_kernel_queue_index_and_position(self):
        self.player._props.update({
            "playlist": [{"filename": p} for p in self.files],
            "playlist-pos": 1,
            "time-pos": 42.25,
            "duration": 1800.0,
            "pause": False,
            "speed": 1.5,
            "volume": 73,
            "mute": False,
        })
        try:
            session = self.player.capture_session()
        except AttributeError as exc:
            self.fail(f"capture_session is missing: {exc}")
        self.assertEqual(self.files, session["files"])
        self.assertEqual(1, session["index"])
        self.assertEqual(42.25, session["position"])
        self.assertEqual(1800.0, session["duration"])
        self.assertFalse(session["paused"])
        self.assertEqual(1.5, session["speed"])
        self.assertEqual(73, session["volume"])

    def test_session_roundtrip_and_corrupt_file(self):
        self.player._props.update({
            "playlist": [{"filename": p} for p in self.files],
            "playlist-pos": 2,
            "time-pos": 12.5,
            "duration": 600.0,
            "pause": True,
            "speed": 1.0,
            "volume": 100,
            "mute": False,
        })
        try:
            self.assertTrue(self.player.save_session())
            loaded = self.player.load_session()
        except AttributeError as exc:
            self.fail(f"session persistence is missing: {exc}")
        self.assertEqual(2, loaded["index"])
        self.assertEqual(12.5, loaded["position"])
        with open(self.player.session_path, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        self.assertIsNone(self.player.load_session())

    def test_load_session_drops_missing_files_and_repairs_index(self):
        snapshot = {
            "version": 1,
            "files": [self.files[0], os.path.join(self.tmp.name, "missing.mkv"), self.files[2]],
            "index": 1,
            "position": 10.0,
        }
        with open(self.player.session_path, "w", encoding="utf-8") as fh:
            json.dump(snapshot, fh)
        loaded = self.player.load_session()
        self.assertEqual([self.files[0], self.files[2]], loaded["files"])
        self.assertEqual(0, loaded["index"])

    def test_restore_session_reopens_full_queue_at_same_episode(self):
        session = {
            "version": 1,
            "files": self.files,
            "index": 1,
            "position": 42.5,
            "duration": 1800.0,
            "paused": False,
            "speed": 1.25,
            "volume": 80,
            "mute": False,
            "saved_at": time.time(),
        }
        try:
            self.player.restore_session(session)
        except AttributeError as exc:
            self.fail(f"restore_session is missing: {exc}")
        loads = [c for c in self.ipc.sent if c and c[0] == "loadfile"]
        self.assertEqual(3, len(loads))
        self.assertEqual(["loadfile", self.files[0], "replace"], loads[0])
        self.assertEqual(["loadfile", self.files[1], "append", -1, "start=42.500"], loads[1])
        self.assertEqual(["loadfile", self.files[2], "append"], loads[2])
        self.assertIn(["set_property", "playlist-pos", 1], self.ipc.sent)
        self.assertIn(["set_property", "speed", 1.25], self.ipc.sent)

    def test_restore_session_remaps_index_after_missing_file(self):
        session = {
            "version": 1,
            "files": [self.files[0], os.path.join(self.tmp.name, "missing.mkv"), self.files[2]],
            "index": 1,
            "position": 9.0,
        }
        self.player.restore_session(session)
        loads = [c for c in self.ipc.sent if c and c[0] == "loadfile"]
        self.assertEqual(2, len(loads))
        self.assertNotIn("missing.mkv", str(loads))
        self.assertIn(["set_property", "playlist-pos", 0], self.ipc.sent)

    def test_async_session_save_does_not_block_caller(self):
        self.player._props.update({
            "playlist": [{"filename": p} for p in self.files],
            "playlist-pos": 0,
            "time-pos": 12.0,
            "duration": 100.0,
            "pause": False,
            "speed": 1.0,
            "volume": 100,
            "mute": False,
        })
        from app.engine import session
        real_save = session.save

        def slow_save(path, snapshot):
            time.sleep(0.15)
            return real_save(path, snapshot)

        with patch.object(session, "save", side_effect=slow_save):
            started = time.monotonic()
            self.player.save_session_async()
            self.assertLess(time.monotonic() - started, 0.05)
            deadline = time.monotonic() + 1.0
            while not os.path.exists(self.player.session_path) and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertTrue(os.path.exists(self.player.session_path))
            self.assertTrue(self.player.flush_session(timeout=1.0))
        self.player.close_session_writer()

    def test_flush_reports_save_failure(self):
        self.player._props.update({
            "playlist": [{"filename": self.files[0]}],
            "playlist-pos": 0,
            "time-pos": 2.0,
            "duration": 10.0,
        })
        from app.engine import session
        with patch.object(session, "save", return_value=False):
            self.assertFalse(self.player.flush_session(timeout=1.0))
        self.player.close_session_writer()

    def test_watchdog_restores_captured_queue_not_last_opened_batch(self):
        self.player._props.update({
            "playlist": [{"filename": p} for p in self.files],
            "playlist-pos": 2,
            "time-pos": 73.5,
            "duration": 1800.0,
            "pause": False,
            "speed": 1.0,
            "volume": 100,
            "mute": False,
        })
        self.player._proc = ExitedProc()
        self.player._quitting = False
        self.player._hwnd = 0
        self.player._restart_count = 0
        self.player._proc_started = time.monotonic()
        def begin(hwnd, wait=10.0):
            self.player._start_gen += 1
            self.player._proc = LiveProc()
            self.player._ipc = FakeIpc()
            return True

        self.player.begin_start = begin
        self.player.poll_start = lambda: "ok"
        restored = []
        done = threading.Event()

        def restore(snapshot):
            restored.append(snapshot)
            done.set()
            return True

        self.player.restore_session = restore
        self.player._start_watchdog(self.player._start_gen, self.player._proc, self.player._ipc)
        self.assertTrue(done.wait(1.0), "watchdog did not restore a session")
        self.assertEqual(self.files, restored[0]["files"])
        self.assertEqual(2, restored[0]["index"])
        self.assertEqual(73.5, restored[0]["position"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
