# -*- coding: utf-8 -*-
"""最近播放、队列撤销、键盘排序与从头播放工作流。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QListWidgetItem

from app import config as cfgmod
from app.engine.player import MpvPlayer
from app.ui import main_window as mw
from app.ui.playlist_panel import _PlaylistList


class FakeIpc:
    def fire(self, command):
        pass


class FakeEngine:
    def __init__(self):
        self.session = {"files": ["a.mp4", "b.mp4"], "index": 1, "position": 12.0}
        self.cleared = False
        self.restored = []

    def capture_session(self):
        return dict(self.session)

    def clear_playlist(self):
        self.cleared = True

    def restore_session(self, snapshot):
        self.restored.append(snapshot)
        return True


class QueueWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = cfgmod.Config(path=os.path.join(self.tmp.name, "config.json"))
        self.files = []
        for name in ("a.mkv", "b.mkv", "c.mkv"):
            path = os.path.join(self.tmp.name, name)
            with open(path, "wb"):
                pass
            self.files.append(path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_recent_updates_only_after_real_file_loaded(self):
        player = MpvPlayer(self.cfg)
        player._ipc = FakeIpc()
        player.open_files(self.files, remember=True)
        self.assertEqual([], self.cfg["recent"])
        player._props["path"] = self.files[1]
        player._on_file_loaded()
        self.assertEqual([self.files[1]], self.cfg["recent"])

    def test_clear_position_removes_resume_entry(self):
        self.cfg.remember_position(self.files[0], 20.0, 100.0)
        self.assertGreater(self.cfg.recall_position(self.files[0]), 0)
        try:
            self.cfg.clear_position(self.files[0])
        except AttributeError as exc:
            self.fail(f"clear_position is missing: {exc}")
        self.assertEqual(0.0, self.cfg.recall_position(self.files[0]))

    def test_clear_queue_can_be_undone(self):
        win = mw.MainWindow(self.cfg, files=[])
        win.player = FakeEngine()
        win._queue_undo = None
        win._osd = lambda text: None
        win._clear_playlist()
        self.assertTrue(win.player.cleared)
        self.assertIsNotNone(win._queue_undo)
        win.dispatch("undo_queue")
        self.assertEqual([win.player.session], win.player.restored)
        self.assertIsNone(win._queue_undo)

    def test_alt_arrow_reorders_playlist(self):
        view = _PlaylistList()
        for i in range(4):
            view.addItem(QListWidgetItem(f"item-{i}"))
        view.setCurrentRow(2)
        moves = []
        view.sig_move_rows.connect(lambda rows, slot: moves.append((rows, slot)))
        QTest.keyClick(view, Qt.Key_Up, Qt.AltModifier)
        self.assertEqual([([2], 1)], moves)
        view.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
