# -*- coding: utf-8 -*-
"""字幕正文解析与当前句定位。"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest

from PyQt5.QtWidgets import QApplication

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from app.engine import subtitles


class DummySignal:
    def connect(self, callback):
        pass


class FakePlayer:
    def __init__(self, sub_path):
        self.sig_file_loaded = DummySignal()
        self.sig_recent_changed = DummySignal()
        self.sig_tracks = DummySignal()
        self.sig_chapters = DummySignal()
        self.props = {
            "track-list": [{"type": "sub", "selected": True, "external": True,
                            "external-filename": sub_path}],
            "chapter-list": [{"time": 0.0, "title": "Opening"},
                             {"time": 20.0, "title": "Second chapter"}],
            "chapter": 0,
            "time-pos": 2.0,
            "sub-delay": 0.2,
        }
        self.seeks = []
        self.tweaks = []

    def prop(self, name, default=None):
        return self.props.get(name, default)

    def seek_abs(self, position, exact=False):
        self.seeks.append(position)

    def set_tweak(self, key, value, persist=True, confirm=True):
        self.tweaks.append((key, value))
        return value, True


class SubtitleParserTests(unittest.TestCase):
    def test_parse_srt_and_find_current_cue(self):
        with tempfile.TemporaryDirectory() as data:
            path = os.path.join(data, "zh.srt")
            with open(path, "w", encoding="utf-8-sig") as fh:
                fh.write("1\n00:00:01,000 --> 00:00:03,500\nHello world\n第二行\n\n"
                         "2\n00:00:04,000 --> 00:00:06,000\nNext cue\n")
            cues = subtitles.parse_file(path)
            self.assertEqual(2, len(cues))
            self.assertEqual(1.0, cues[0].start)
            self.assertEqual(3.5, cues[0].end)
            self.assertEqual("Hello world\n第二行", cues[0].text)
            self.assertEqual(cues[1], subtitles.current_cue(cues, 5.0))
            self.assertIsNone(subtitles.current_cue(cues, 3.7))

    def test_parse_ass_dialogue(self):
        with tempfile.TemporaryDirectory() as data:
            path = os.path.join(data, "zh.ass")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                         "Dialogue: 0,0:00:02.00,0:00:04.50,Default,,0,0,0,,{\\an8}Hello ASS\n")
            cues = subtitles.parse_file(path)
            self.assertEqual(1, len(cues))
            self.assertEqual(2.0, cues[0].start)
            self.assertEqual(4.5, cues[0].end)
            self.assertEqual("Hello ASS", cues[0].text)

    def test_dialog_searches_subtitles_and_chapters(self):
        try:
            from app.ui.subtitle_chapter_dialog import SubtitleChapterDialog
        except ImportError as exc:
            self.fail(f"SubtitleChapterDialog is missing: {exc}")
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as data:
            sub_path = os.path.join(data, "zh.srt")
            with open(sub_path, "w", encoding="utf-8") as fh:
                fh.write("1\n00:00:01,000 --> 00:00:03,500\nHello world\n\n"
                         "2\n00:00:04,000 --> 00:00:06,000\nNext cue\n")
            player = FakePlayer(sub_path)
            dialog = SubtitleChapterDialog(player)
            deadline = time.monotonic() + 1.0
            while dialog.sub_list.count() != 2 and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)
            self.assertEqual(2, dialog.sub_list.count())
            dialog.sub_search.setText("Next")
            self.assertEqual(1, dialog.sub_list.count())
            dialog.sub_list.setCurrentRow(0)
            dialog._jump_subtitle()
            self.assertEqual([4.0], player.seeks)
            dialog.chapter_search.setText("Second")
            self.assertEqual(1, dialog.chapter_list.count())
            dialog.chapter_list.setCurrentRow(0)
            dialog._jump_chapter()
            self.assertEqual([4.0, 20.0], player.seeks)
            dialog._shift_sub(0.1)
            self.assertEqual(("sub-delay", 0.3), player.tweaks[-1])
            dialog.update_position(2.0)
            self.assertIn("Hello world", dialog.current_sub.text())
            self.assertIn("Opening", dialog.current_chapter.text())
            dialog.deleteLater()
            app.processEvents()

    def test_main_window_opens_subtitle_chapter_workbench(self):
        from app import config as cfgmod
        from app.ui import main_window as mw
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as data:
            cfg = cfgmod.Config(path=os.path.join(data, "config.json"))
            win = mw.MainWindow(cfg, files=[])
            win.player = FakePlayer("")
            win.dispatch("subtitle_chapter")
            self.assertIsNotNone(getattr(win, "sub_chapter_dlg", None))
            win.sub_chapter_dlg.close()
            win.sub_chapter_dlg.deleteLater()
            win.deleteLater()
            app.processEvents()

    def test_missing_or_bad_file_returns_empty(self):
        self.assertEqual([], subtitles.parse_file(os.path.join(tempfile.gettempdir(), "no-such-sub.srt")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
