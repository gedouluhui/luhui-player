# -*- coding: utf-8 -*-
"""字幕正文搜索跳转与章节搜索的非模态工作台。"""
from __future__ import annotations

import threading

from PyQt5.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QPushButton, QVBoxLayout, QWidget)

from ..engine import gif, subtitles
from .dialog_shell import AppDialog
from .scrubber import fmt_time


class _SubtitleLoadSignals(QObject):
    done = pyqtSignal(int, object)


class SubtitleChapterDialog(AppDialog):
    def __init__(self, player, parent=None):
        super().__init__(parent)
        self.player = player
        self.cues: list[subtitles.Cue] = []
        self.chapters: list[dict] = []
        self.setWindowTitle("字幕与章节")
        self.setObjectName("SubtitleChapterDialog")
        self.resize(600, 640)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        title = QLabel("字幕与章节", self)
        title.setObjectName("DialogTitle")
        root.addWidget(title)
        hint = QLabel("搜索正文或章节名，点击结果直接跳转；当前句和当前章节会随播放更新。", self)
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        root.addWidget(self._section("字幕正文"))
        self.current_sub = QLabel("当前字幕：无", self)
        self.current_sub.setObjectName("Status")
        self.current_sub.setWordWrap(True)
        root.addWidget(self.current_sub)
        self.sub_search = QLineEdit(self)
        self.sub_search.setPlaceholderText("搜索字幕正文…")
        self.sub_search.setAccessibleName("搜索字幕正文")
        self.sub_search.textChanged.connect(self._filter_subtitles)
        root.addWidget(self.sub_search)
        self.sub_list = QListWidget(self)
        self.sub_list.setAccessibleName("字幕搜索结果")
        self.sub_list.itemActivated.connect(lambda _item: self._jump_subtitle())
        root.addWidget(self.sub_list, 1)

        shift = QHBoxLayout()
        self.btn_sub_minus = QPushButton("−0.1 秒", self)
        self.btn_sub_plus = QPushButton("+0.1 秒", self)
        self.btn_sub_reset = QPushButton("清零", self)
        self.delay_label = QLabel("延迟 0.0 秒", self)
        self.delay_label.setObjectName("Chip")
        for button in (self.btn_sub_minus, self.btn_sub_plus, self.btn_sub_reset):
            button.setFocusPolicy(Qt.StrongFocus)
            shift.addWidget(button)
        self.btn_sub_minus.clicked.connect(lambda: self._shift_sub(-0.1))
        self.btn_sub_plus.clicked.connect(lambda: self._shift_sub(0.1))
        self.btn_sub_reset.clicked.connect(lambda: self._shift_sub(0.0, reset=True))
        shift.addWidget(self.delay_label)
        shift.addStretch(1)
        root.addLayout(shift)

        root.addWidget(self._section("章节"))
        self.current_chapter = QLabel("当前章节：无", self)
        self.current_chapter.setObjectName("Status")
        root.addWidget(self.current_chapter)
        self.chapter_search = QLineEdit(self)
        self.chapter_search.setPlaceholderText("搜索章节…")
        self.chapter_search.setAccessibleName("搜索章节")
        self.chapter_search.textChanged.connect(self._filter_chapters)
        root.addWidget(self.chapter_search)
        self.chapter_list = QListWidget(self)
        self.chapter_list.setAccessibleName("章节搜索结果")
        self.chapter_list.itemActivated.connect(lambda _item: self._jump_chapter())
        root.addWidget(self.chapter_list, 1)

        self._load_gen = 0
        self._loading_path = ""
        self._load_sig = _SubtitleLoadSignals(self)
        self._load_sig.done.connect(self._on_subtitles_loaded)
        self.refresh_data()
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(lambda: self.update_position())

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    @staticmethod
    def _section(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionTitle")
        return label

    def refresh_data(self) -> None:
        tracks = self.player.prop("track-list", []) or []
        path = gif.sub_file_of(tracks)
        self.chapters = [dict(x) for x in (self.player.prop("chapter-list", []) or [])
                         if isinstance(x, dict)]
        self._filter_chapters()
        self.update_position()
        self._load_subtitles(path)

    def _load_subtitles(self, path: str) -> None:
        if path == self._loading_path:
            return
        self._load_gen += 1
        self._loading_path = path
        gen = self._load_gen
        self.cues = []
        self._filter_subtitles()
        if not path:
            return

        def work():
            cues = subtitles.parse_file(path)
            self._load_sig.done.emit(gen, cues)

        threading.Thread(target=work, name="subtitle-parse", daemon=True).start()

    def _on_subtitles_loaded(self, gen: int, cues: list) -> None:
        if gen != self._load_gen:
            return
        self._loading_path = ""
        self.cues = cues
        self._filter_subtitles()
        self.update_position()

    def _filter_subtitles(self) -> None:
        word = self.sub_search.text().strip().lower()
        self.sub_list.clear()
        for cue in self.cues:
            if word and word not in cue.text.lower():
                continue
            item = self.sub_list.addItem(f"{fmt_time(cue.start)}  {cue.text.replace(chr(10), ' / ')}")
            self.sub_list.item(self.sub_list.count() - 1).setData(Qt.UserRole, cue)

    def _filter_chapters(self) -> None:
        word = self.chapter_search.text().strip().lower()
        self.chapter_list.clear()
        for index, chapter in enumerate(self.chapters):
            title = str(chapter.get("title") or f"章节 {index + 1}")
            if word and word not in title.lower():
                continue
            item = self.chapter_list.addItem(f"{fmt_time(float(chapter.get('time', 0) or 0))}  {title}")
            self.chapter_list.item(self.chapter_list.count() - 1).setData(Qt.UserRole, index)

    def _jump_subtitle(self) -> None:
        cue = self.sub_list.currentItem().data(Qt.UserRole) if self.sub_list.currentItem() else None
        if isinstance(cue, subtitles.Cue):
            self.player.seek_abs(cue.start, exact=True)

    def _jump_chapter(self) -> None:
        item = self.chapter_list.currentItem()
        index = item.data(Qt.UserRole) if item else None
        if isinstance(index, int) and 0 <= index < len(self.chapters):
            self.player.seek_abs(float(self.chapters[index].get("time", 0) or 0), exact=True)

    def _shift_sub(self, delta: float, reset: bool = False) -> None:
        current = 0.0 if reset else float(self.player.prop("sub-delay", 0.0) or 0.0)
        want = 0.0 if reset else round(current + float(delta), 3)
        self.player.set_tweak("sub-delay", want, confirm=False)
        self.delay_label.setText(f"延迟 {want:+.1f} 秒" if want else "延迟 0.0 秒")

    def update_position(self, position: float | None = None) -> None:
        if position is None:
            try:
                position = float(self.player.prop("time-pos", 0.0) or 0.0)
            except (TypeError, ValueError):
                position = 0.0
        else:
            position = float(position)
        cue = subtitles.current_cue(self.cues, position)
        self.current_sub.setText("当前字幕：" + (cue.text if cue else "无"))
        if cue:
            for row in range(self.sub_list.count()):
                if self.sub_list.item(row).data(Qt.UserRole) == cue:
                    self.sub_list.setCurrentRow(row)
                    break
        try:
            chapter_index = int(self.player.prop("chapter", -1))
        except (TypeError, ValueError):
            chapter_index = -1
        if 0 <= chapter_index < len(self.chapters):
            chapter = self.chapters[chapter_index]
            title = str(chapter.get("title") or f"章节 {chapter_index + 1}")
            self.current_chapter.setText("当前章节：" + title)
            for row in range(self.chapter_list.count()):
                if self.chapter_list.item(row).data(Qt.UserRole) == chapter_index:
                    self.chapter_list.setCurrentRow(row)
                    break
        else:
            self.current_chapter.setText("当前章节：无")
