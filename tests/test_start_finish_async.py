# -*- coding: utf-8 -*-
"""慢内核握手不得阻塞 GUI 轮询：收尾订阅必须异步推进。"""
from __future__ import annotations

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


class FakeProc:
    def poll(self):
        return None

    def terminate(self):
        pass

    def kill(self):
        pass

    def wait(self, timeout=None):
        return 0


class SlowIpc:
    def __init__(self):
        self.observed = 0
        self.last_open_error = 0

    def try_connect(self, proc=None):
        return True

    def on(self, event, callback):
        pass

    def observe(self, name, callback):
        self.observed += 1
        time.sleep(0.08)

    def get(self, name, default=None):
        time.sleep(0.08)
        return "fake-mpv"

    def request(self, command, timeout=3.0):
        time.sleep(0.08)
        return "fake-mpv"

    def close(self):
        pass


class BlockingIpc(SlowIpc):
    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def observe(self, name, callback):
        self.entered.set()
        self.release.wait(1.0)
        self.observed += 1


class TrackingIpc(SlowIpc):
    def __init__(self):
        super().__init__()
        self.close_calls = 0

    def close(self):
        self.close_calls += 1


class ControlledProc(FakeProc):
    def __init__(self):
        super().__init__()
        self.exit = threading.Event()

    def wait(self, timeout=None):
        self.exit.wait(timeout)
        return 1


class StartFinishAsyncTests(unittest.TestCase):
    def test_failed_start_invalidates_in_flight_finish(self):
        with tempfile.TemporaryDirectory() as data:
            cfg = cfgmod.Config(path=os.path.join(data, "config.json"))
            player = MpvPlayer(cfg)
            ipc = BlockingIpc()
            player._starting = True
            player._ipc = ipc
            player._proc = FakeProc()
            player._wire_events = lambda: None
            player._start_watchdog = lambda *args: None
            player._scan_log_for_fatal = lambda: None
            try:
                with patch("app.engine.player._OBSERVED", ["pause"]):
                    self.assertEqual("pending", player.poll_start())
                    self.assertTrue(ipc.entered.wait(1.0))
                    player._start_failed("injected failure")
                    ipc.release.set()
                    time.sleep(0.05)
                    self.assertFalse(player._started)
                    self.assertIsNone(player._proc)
            finally:
                ipc.release.set()
                player._quitting = True

    def test_old_watchdog_does_not_touch_new_transaction(self):
        with tempfile.TemporaryDirectory() as data:
            cfg = cfgmod.Config(path=os.path.join(data, "config.json"))
            player = MpvPlayer(cfg)
            old_proc = ControlledProc()
            new_proc = FakeProc()
            new_ipc = TrackingIpc()
            player._proc = old_proc
            player._ipc = TrackingIpc()
            player._start_gen = 1
            player._quitting = False
            player._hwnd = 0
            player._restart_count = 0
            player._proc_started = time.monotonic()
            player._start_watchdog(1, old_proc)
            player._start_gen = 2
            player._proc = new_proc
            player._ipc = new_ipc
            old_proc.exit.set()
            deadline = time.monotonic() + 1.0
            while player._watchdog.is_alive() and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertFalse(player._watchdog.is_alive())
            self.assertEqual(0, new_ipc.close_calls)
            self.assertIs(player._proc, new_proc)
            player._quitting = True
            player.close_session_writer()

    def test_watchdog_is_installed_before_version_read(self):
        with tempfile.TemporaryDirectory() as data:
            cfg = cfgmod.Config(path=os.path.join(data, "config.json"))
            player = MpvPlayer(cfg)
            ipc = SlowIpc()
            proc = ControlledProc()
            player._ipc = ipc
            player._proc = proc
            player._start_gen = 7
            player._restart_count = 2
            player._quitting = False
            player._wire_events = lambda: None
            player._scan_log_for_fatal = lambda: None
            entered = threading.Event()
            release = threading.Event()

            def slow_get(name, default=None, timeout=3.0):
                entered.set()
                release.wait(1.0)
                return "fake"

            ipc.request = slow_get
            with patch("app.engine.player._OBSERVED", []):
                worker = threading.Thread(target=player._finish_start, args=(7,))
                worker.start()
                self.assertTrue(entered.wait(1.0))
                self.assertIsNotNone(player._watchdog)
                self.assertTrue(player._watchdog.is_alive())
                release.set()
                proc.exit.set()
                worker.join(1.0)
                player._watchdog.join(1.0)
            player._quitting = True
            player.close_session_writer()

    def test_begin_start_refuses_after_quit(self):
        with tempfile.TemporaryDirectory() as data:
            cfg = cfgmod.Config(path=os.path.join(data, "config.json"))
            player = MpvPlayer(cfg)
            player._quitting = True
            with patch.object(cfgmod, "MPV_EXE", __file__), \
                 patch("app.engine.player.subprocess.Popen") as popen:
                self.assertFalse(player.begin_start(0))
                popen.assert_not_called()
            player.close_session_writer()

    def test_sync_start_timeout_does_not_clear_new_transaction(self):
        with tempfile.TemporaryDirectory() as data:
            cfg = cfgmod.Config(path=os.path.join(data, "config.json"))
            player = MpvPlayer(cfg)
            new_proc = FakeProc()
            new_ipc = TrackingIpc()

            def begin(hwnd, wait=10.0):
                player._start_gen = 5
                player._starting = True
                player._start_deadline = time.monotonic() + 0.03
                return True

            def poll():
                player._start_gen = 6
                player._proc = new_proc
                player._ipc = new_ipc
                return "pending"

            player.begin_start = begin
            player.poll_start = poll
            self.assertFalse(player.start(0, wait=0.03))
            self.assertIs(player._proc, new_proc)
            self.assertIs(player._ipc, new_ipc)
            self.assertEqual(0, new_ipc.close_calls)
            player._quitting = True
            player.close_session_writer()

    def test_slow_observe_does_not_block_poll_start(self):
        with tempfile.TemporaryDirectory() as data:
            cfg = cfgmod.Config(path=os.path.join(data, "config.json"))
            player = MpvPlayer(cfg)
            ipc = SlowIpc()
            player._starting = True
            player._ipc = ipc
            player._proc = FakeProc()
            player._wire_events = lambda: None
            player._start_watchdog = lambda *args: None
            player._scan_log_for_fatal = lambda: None
            player.sig_log.connect(lambda text: print(f"[engine-log] {text}"))
            try:
                with patch("app.engine.player._OBSERVED", ["pause", "time-pos"]):
                    started = time.monotonic()
                    state = player.poll_start()
                    elapsed = time.monotonic() - started
                    self.assertEqual("pending", state)
                    self.assertLess(elapsed, 0.05, f"poll_start blocked for {elapsed:.3f}s")

                    deadline = time.monotonic() + 1.0
                    while not player._started and time.monotonic() < deadline:
                        time.sleep(0.005)
                    self.assertTrue(player._started, "background finish never completed")
                    self.assertEqual(2, ipc.observed)
            finally:
                player._quitting = True


if __name__ == "__main__":
    unittest.main(verbosity=2)
