# -*- coding: utf-8 -*-
"""真实 mpv 无窗口 IPC 冒烟：加载样片、读时长、seek、关闭并确认进程收口。"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

from app.engine.ipc import IpcError, MpvIpc
from app.engine import library
from app import config as cfgmod


def main() -> int:
    mpv = cfgmod.MPV_EXE
    sample = os.path.join(HERE, "samples", "gelu-sample-1.mp4")
    if (not os.path.isfile(mpv) or not os.path.isfile(cfgmod.FFMPEG_EXE)
            or not os.path.isfile(sample)):
        print("[ENV] 真实运行时冒烟缺 mpv/ffmpeg 或样片")
        return 2
    pipe = r"\\.\pipe\luhui-ci-smoke-%d-%s" % (os.getpid(), uuid.uuid4().hex)
    proc = None
    ipc = None
    results = []
    with tempfile.TemporaryDirectory(prefix="luhui-mpv-smoke-") as data:
        log_path = os.path.join(data, "mpv.log")
        try:
            proc = subprocess.Popen(
                [mpv, "--no-config", "--idle", "--vo=null", "--ao=null",
                 f"--input-ipc-server={pipe}", f"--log-file={log_path}", "--msg-level=all=error"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                cwd=os.path.dirname(mpv),
            )
            ipc = MpvIpc(pipe)
            if not ipc.connect(timeout=8.0, proc=proc):
                results.append(("IPC 连接", False, "管道未出现"))
            else:
                loaded = threading.Event()
                ipc.on("file-loaded", lambda _msg: loaded.set())
                ipc.request(["loadfile", os.path.abspath(sample), "replace"], timeout=5.0)
                results.append(("file-loaded 回执", loaded.wait(10.0), "10s 内未载入"))
                time.sleep(0.35)
                duration = float(ipc.request(["get_property", "duration"], timeout=2.0) or 0.0)
                results.append(("真实时长", duration > 0.0, f"duration={duration}"))
                ipc.request(["seek", 1.0, "absolute+exact"], timeout=2.0)
                time.sleep(0.35)
                position = float(ipc.request(["get_property", "time-pos"], timeout=2.0) or 0.0)
                results.append(("真实 seek", position >= 0.9, f"time-pos={position}"))
                info = library.probe_media(cfgmod.FFMPEG_EXE, sample)
                results.append(("媒体元数据", info.get("width", 0) > 0 and bool(info.get("vcodec")),
                                f"{info.get('width')}x{info.get('height')} {info.get('vcodec')}"))
        except (OSError, IpcError, TypeError, ValueError) as exc:
            results.append(("真实 mpv 冒烟", False, f"{type(exc).__name__}: {exc}"))
        finally:
            if ipc is not None:
                try:
                    ipc.request(["quit"], timeout=1.0)
                except Exception:
                    pass
                ipc.close()
            if proc is not None and proc.poll() is None:
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3.0)
            results.append(("进程收口", proc is None or proc.poll() is not None,
                            f"rc={proc.returncode if proc else 'n/a'}"))
    bad = [name for name, ok, _ in results if not ok]
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" —— {detail}" if detail else ""))
    print(f"[FINAL] 真实 mpv 冒烟：{len(results) - len(bad)}/{len(results)} 通过")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
