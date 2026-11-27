# -*- coding: utf-8 -*-
"""播放会话快照：完整队列、当前条目、位置与基础播放状态。"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from typing import Any

VERSION = 1


def _finite(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def capture(player) -> dict[str, Any] | None:
    playlist = player.prop("playlist", []) or []
    files: list[str] = []
    for entry in playlist:
        if isinstance(entry, dict):
            path = entry.get("filename")
        else:
            path = entry
        if isinstance(path, str) and path:
            files.append(path)
    if not files:
        return None
    try:
        index = int(player.prop("playlist-pos", -1))
    except (TypeError, ValueError):
        index = -1
    if index < 0 or index >= len(files):
        index = 0
    return {
        "version": VERSION,
        "files": files,
        "index": index,
        "position": max(0.0, _finite(player.prop("time-pos", 0.0))),
        "duration": max(0.0, _finite(player.prop("duration", 0.0))),
        "paused": bool(player.prop("pause", True)),
        "speed": _finite(player.prop("speed", 1.0), 1.0),
        "volume": int(_finite(player.prop("volume", 100), 100.0)),
        "mute": bool(player.prop("mute", False)),
        "saved_at": time.time(),
    }


def save(path: str, snapshot: dict[str, Any] | None) -> bool:
    if not snapshot:
        return False
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(snapshot, fh, ensure_ascii=False, separators=(",", ":"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def load(path: str) -> dict[str, Any] | None:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or raw.get("version") != VERSION:
        return None
    files = raw.get("files")
    if not isinstance(files, list) or not files:
        return None
    indexed = [(i, p) for i, p in enumerate(files) if isinstance(p, str) and p]
    try:
        wanted = int(raw.get("index", 0))
    except (TypeError, ValueError):
        wanted = 0
    selected = next((p for i, p in indexed if i == wanted), None)
    files = [p for _, p in indexed if os.path.exists(p)]
    if not files:
        return None
    index = files.index(selected) if selected in files else 0
    return {
        "version": VERSION,
        "files": files,
        "index": index,
        "position": max(0.0, _finite(raw.get("position", 0.0))),
        "duration": max(0.0, _finite(raw.get("duration", 0.0))),
        "paused": raw.get("paused") is True,
        "speed": min(4.0, max(0.25, _finite(raw.get("speed", 1.0), 1.0))),
        "volume": int(min(300, max(0, _finite(raw.get("volume", 100), 100.0)))),
        "mute": raw.get("mute") is True,
        "saved_at": _finite(raw.get("saved_at", 0.0)),
    }


class SessionWriter:
    """单线程合并写入：UI 只提交最新快照，fsync 不占 GUI 线程。"""

    def __init__(self, path: str):
        self.path = path
        self._cond = threading.Condition()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._latest: dict[str, Any] | None = None
        self._submitted = 0
        self._written = 0
        self._last_ok = True
        self._thread: threading.Thread | None = None

    def submit(self, snapshot: dict[str, Any] | None) -> int:
        if not snapshot:
            with self._cond:
                return self._submitted
        with self._cond:
            self._latest = snapshot
            self._submitted += 1
            gen = self._submitted
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="session-writer", daemon=True)
                self._thread.start()
        self._wake.set()
        return gen

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait()
            self._wake.clear()
            with self._cond:
                snapshot, gen = self._latest, self._submitted
                self._latest = None
            if snapshot is None:
                continue
            ok = save(self.path, snapshot)
            with self._cond:
                self._written = gen
                self._last_ok = bool(ok)
                self._cond.notify_all()

    def flush(self, snapshot: dict[str, Any] | None = None,
              timeout: float = 2.5) -> bool:
        gen = self.submit(snapshot)
        deadline = time.monotonic() + max(0.0, timeout)
        with self._cond:
            while self._written < gen and time.monotonic() < deadline:
                self._cond.wait(max(0.0, deadline - time.monotonic()))
            return self._written >= gen and self._last_ok

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)


def restore(player, snapshot: dict[str, Any] | None) -> bool:
    if not snapshot:
        return False
    raw_files = [p for p in snapshot.get("files", []) if isinstance(p, str) and p]
    if not raw_files:
        return False
    try:
        wanted = int(snapshot.get("index", 0))
    except (TypeError, ValueError):
        wanted = 0
    selected = raw_files[wanted] if 0 <= wanted < len(raw_files) else None
    files = [p for p in raw_files if os.path.exists(p)]
    if not files:
        return False
    index = files.index(selected) if selected in files else 0
    position = max(0.0, _finite(snapshot.get("position", 0.0))) if selected in files else 0.0
    result = player.open_files(
        files,
        append=False,
        play_index=index,
        remember=False,
        start_pos=position,
        resume=False,
    )
    if not result.get("count"):
        return False
    player.set_prop("speed", min(4.0, max(0.25, _finite(snapshot.get("speed", 1.0), 1.0))))
    player.set_prop("volume", int(min(300, max(0, _finite(snapshot.get("volume", 100), 100.0)))))
    player.set_prop("mute", snapshot.get("mute") is True)
    player.set_prop("pause", snapshot.get("paused") is True)
    return True
