# -*- coding: utf-8 -*-
"""外挂字幕正文解析：SRT/VTT 时间轴与 ASS Dialogue。"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def _seconds(value: str) -> float | None:
    text = value.strip().replace(",", ".")
    try:
        parts = text.split(":")
        if len(parts) != 3:
            return None
        hours, minutes, seconds = int(parts[0]), int(parts[1]), float(parts[2])
    except (TypeError, ValueError):
        return None
    return hours * 3600 + minutes * 60 + seconds


def _read(path: str) -> str:
    for encoding in ("utf-8-sig", "gbk", "latin-1"):
        try:
            with open(path, "r", encoding=encoding) as fh:
                return fh.read()
        except (UnicodeDecodeError, OSError):
            continue
    return ""


def _parse_timed(text: str) -> list[Cue]:
    cues: list[Cue] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines or lines[0].startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            continue
        left, right = lines[timing_index].split("-->", 1)
        start, end = _seconds(left), _seconds(right.split()[0])
        if start is None or end is None or end <= start:
            continue
        body = "\n".join(lines[timing_index + 1:]).strip()
        if body:
            cues.append(Cue(start, end, body))
    return cues


def _parse_ass(text: str) -> list[Cue]:
    cues: list[Cue] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        if not line.lstrip().lower().startswith("dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        start, end = _seconds(parts[1]), _seconds(parts[2])
        if start is None or end is None or end <= start:
            continue
        body = re.sub(r"\{[^}]*\}", "", parts[9]).replace(r"\N", "\n").replace(r"\n", "\n")
        body = body.strip()
        if body:
            cues.append(Cue(start, end, body))
    return cues


def parse_file(path: str) -> list[Cue]:
    if not path or not os.path.isfile(path):
        return []
    text = _read(path)
    if not text:
        return []
    ext = os.path.splitext(path)[1].lower()
    cues = _parse_ass(text) if ext in (".ass", ".ssa") else _parse_timed(text)
    return sorted(cues, key=lambda cue: cue.start)


def current_cue(cues: list[Cue], position: float) -> Cue | None:
    for cue in cues:
        if cue.start <= position < cue.end:
            return cue
    return None
