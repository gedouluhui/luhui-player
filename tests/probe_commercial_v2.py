# -*- coding: utf-8 -*-
"""LuHui播放器 2.0.0 真内核 / 真 GPU / 真 ffmpeg 探针（**全程静音 + 窗口开到屏幕外，不打扰用户**）。

验证四件只有真跑才作数的事：
  P1 真 mpv v0.41：tweaks 全表（含 BT.2390/BT.2446a/ST2094-40/ST2094-10、desaturate/darken/clip、
     target-colorspace-hint、audio-exclusive、audio-spdif）逐项 set_tweak(confirm=True) 全通过；
  P2 GLSL 双边引导细节增强：真 `vo=gpu` 离屏窗口热切换 detail/crisp/off，mpv 日志 shaderc 0 error，
     截图逐像素比对证明「开着真的改像素、清晰档比自然档更强」；
  P3 4K10bit HEVC 播放 + detail shader：推进率 ≥0.85 且无显著丢帧；
  P4 GIF 工坊烧内嵌文本字幕：真 MKV（两条内嵌字幕）经 GifStore.start_embedded 出 GIF，
     首帧与无字幕/另一条字幕轨逐像素不同（证明确实烧进画面且选对轨），无临时字幕残留；
     mpv track-list 的 ff-index 与 ffmpeg -map 0:<index> 对应关系实测闭环。

用法：python tests/probe_commercial_v2.py
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="luhui-probe-v2-")
os.environ["LUHUI_DATA"] = TMP
os.environ["GELU_DATA"] = TMP
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_OPENGL", "software")
os.environ["LUHUI_MPV_VERBOSE"] = "all=v"

FAILS: list[str] = []
TOTAL = 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global TOTAL
    TOTAL += 1
    print(("[PASS] " if ok else "[FAIL] ") + name + (f" ｜ {detail}" if detail else ""), flush=True)
    if not ok:
        FAILS.append(name)
    return bool(ok)


from PyQt5.QtCore import QEventLoop  # noqa: E402
from PyQt5.QtGui import QImage  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

QCoreApplication = QApplication  # 统一事件循环；QImage PNG 插件与 poolkit 在 QApplication 下行为最完整
QApp = QApplication.instance() or QApplication([])

from app import config as cfgmod  # noqa: E402
from app.engine import gif as gifmod  # noqa: E402
from app.engine import player as playermod  # noqa: E402
from app.engine import shaders, tweaks  # noqa: E402

MPV = cfgmod.MPV_EXE
FF = cfgmod.FFMPEG_EXE
SAMPLE = os.path.join(ROOT, "tests", "samples", "gelu-sample-1.mp4")
SAMPLE_UHD = os.path.join(ROOT, "tests", "samples", "uhd", "hevc-4k10.mp4")
OFFSCREEN_GEOM = ["--geometry=-3600-3600", "--no-border"]


def qimage_rgb(path: str) -> tuple[int, int, bytes] | None:
    img = QImage(path)
    if img.isNull():
        return None
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h = img.width(), img.height()
    data = bytes(img.constBits().asstring(img.byteCount()))
    return w, h, data


def image_stats(a_path: str, b_path: str) -> tuple[float, float] | None:
    """返回 (平均绝对差, 非零像素比例)，RGB24 比较（步进 12 字节≈每像素采 1 通道，够稳又快）。"""
    ia, ib = qimage_rgb(a_path), qimage_rgb(b_path)
    if not ia or not ib or ia[0] != ib[0] or ia[1] != ib[1]:
        return None
    a, b = ia[2], ib[2]
    step = 12
    n = 0
    s = 0
    nz = 0
    for i in range(0, min(len(a), len(b)), step):
        d = abs(a[i] - b[i])
        s += d
        if d > 2:
            nz += 1
        n += 1
    return (s / max(1, n), nz / max(1, n))


def spawn_mpv(extra: list[str], pipe: str, log_path: str, media: str = "") -> subprocess.Popen:
    args = [MPV, "--no-config", "--force-window=yes", "--idle=yes", "--keep-open=yes",
            "--no-border", "--ao=null", "--mute=yes", "--vo=gpu",
            *OFFSCREEN_GEOM, *extra,
            "--input-ipc-server=" + pipe, "--log-file=" + log_path, "--msg-level=all=v",
            "--terminal=no"]
    if media:
        args.append(media)
    return subprocess.Popen(args, cwd=os.path.dirname(MPV), stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


class Ipc:
    def __init__(self, pipe: str):
        k32 = ctypes.windll.kernel32
        self.k32 = k32
        k32.CreateFileW.restype = wt.HANDLE
        k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD,
                                    wt.DWORD, wt.HANDLE]
        k32.CloseHandle.argtypes = [wt.HANDLE]
        self.h = None
        for _ in range(120):
            h = k32.CreateFileW(pipe, 0xC0000000, 0, None, 3, 0, None)
            if h and int(h) not in (-1, ctypes.c_void_p(-1).value):
                self.h = h
                break
            time.sleep(0.05)
        self.buf = b""
        self.rid = 0

    def send(self, args: list, timeout: float = 6.0) -> dict:
        if not self.h:
            return {"error": "no pipe"}
        self.rid += 1
        rid = self.rid
        req = (json.dumps({"request_id": rid, "command": args}) + "\n").encode()
        n = wt.DWORD(0)
        self.k32.WriteFile(self.h, req, len(req), ctypes.byref(n), None)
        deadline = time.time() + timeout
        while time.time() < deadline:
            for line in self.buf.decode("utf-8", "ignore").split("\n")[:-1]:
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                if o.get("request_id") == rid:
                    self.buf = self.buf.split(b"\n", 1)[1] if b"\n" in self.buf else b""
                    return o
            got = wt.DWORD(0)
            b = ctypes.create_string_buffer(262144)
            if not self.k32.ReadFile(self.h, b, 262144, ctypes.byref(got), None):
                break
            self.buf += b.raw[:got.value]
        return {"error": "timeout"}

    def get(self, prop: str, default=None):
        r = self.send(["get_property", prop])
        return r.get("data", default) if r.get("error") == "success" else default

    def close(self):
        if self.h:
            try:
                self.send(["quit"], timeout=1.0)
            except Exception:
                pass
            try:
                self.k32.CloseHandle(self.h)
            except Exception:
                pass
            self.h = None


def stop_proc(proc: subprocess.Popen) -> None:
    try:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


_PLAYER_SEQ = 0


def mk_player(cfg):
    """每次给独立的 IPC 管道名与 mpv 日志：同一进程里连开多个探针时，旧 mpv 退场稍慢
    会与新 mpv 抢同名管道/互相覆盖 mpv.log（2.0.0 探针首版实测踩到，P2/P3 互相串台）。"""
    global _PLAYER_SEQ
    _PLAYER_SEQ += 1
    p = playermod.MpvPlayer(cfg)
    p.pipe_path = r"\\.\pipe\luhui-v2-%d-%d" % (os.getpid(), _PLAYER_SEQ)
    p.log_path = os.path.join(TMP, "mpv-%d.log" % _PLAYER_SEQ)
    return p


def stop_player(p):
    try:
        p.stop()
    except Exception:
        pass
    time.sleep(0.5)


def probe_p1_tweaks() -> None:
    cfg = cfgmod.Config(os.path.join(TMP, "p1.json"))
    cfg["mute"] = True
    orig_build = playermod.MpvPlayer.build_args
    playermod.MpvPlayer.build_args = lambda self, hwnd: orig_build(self, hwnd) + ["--ao=null", "--mute=yes", *OFFSCREEN_GEOM]
    p = mk_player(cfg)
    try:
        started = p.start(hwnd=0)
        if not check("P1 mpv 启动（静音 ao=null + 屏幕外几何）", bool(started), f"start={started}"):
            return
        p.open_files([SAMPLE])
        t0 = time.time()
        while time.time() - t0 < 12 and not (p.prop("duration") or 0) > 0:
            time.sleep(0.05)
        bad: list[str] = []
        n_opt = 0
        for item in tweaks.CHOICES:
            for v, _text in item.options:
                n_opt += 1
                actual, ok = p.set_tweak(item.prop, v, confirm=True)
                if not ok:
                    bad.append(f"{item.prop}={v!r}→{actual!r}")
        for item in tweaks.FLAGS:
            for v in (True, False):
                actual, ok = p.set_tweak(item.prop, v, confirm=True)
                if not ok or bool(actual) is not bool(v):
                    bad.append(f"{item.prop}={v}→{actual!r}")
        must = [
            ("tone-mapping", "bt.2390"), ("tone-mapping", "bt.2446a"),
            ("tone-mapping", "st2094-40"), ("tone-mapping", "st2094-10"),
            ("gamut-mapping-mode", "desaturate"), ("gamut-mapping-mode", "darken"),
            ("gamut-mapping-mode", "clip"), ("target-colorspace-hint", "yes"),
            ("target-colorspace-hint", "no"), ("target-colorspace-hint", "auto"),
            ("audio-spdif", ""), ("audio-spdif", "ac3,eac3"),
            ("audio-spdif", "ac3,eac3,dts"), ("audio-spdif", "ac3,eac3,dts,dts-hd,truehd"),
            ("audio-exclusive", True), ("audio-exclusive", False),
        ]
        tested_set = {(item.prop, v) for item in tweaks.CHOICES for v, _ in item.options}
        tested_set |= {(item.prop, b) for item in tweaks.FLAGS for b in (True, False)}
        untested = [f"{k}={v!r}" for k, v in must if (k, v) not in tested_set]
        check("P1a 真内核逐档 set/get：全部枚举与布尔可调项零拒绝（含新增 HDR/直通/独占/源码直通）",
              not bad and n_opt >= 45,
              f"枚举档位={n_opt} 布尔={len(tweaks.FLAGS)} 被拒={bad[:5]}")
        check("P1b 新增的 16 个关键档位全部真实测到（不存在只写表没进 UI 的漏项）",
              not untested, f"未覆盖={untested}")
        # 恢复默认，避免留脏值
        for item in tweaks.CHOICES:
            p.set_tweak(item.prop, item.default, confirm=False)
        for item in tweaks.FLAGS:
            p.set_tweak(item.prop, item.default, confirm=False)
    finally:
        playermod.MpvPlayer.build_args = orig_build
        stop_player(p)


def probe_p2_shaders() -> None:
    cfg = cfgmod.Config(os.path.join(TMP, "p2.json"))
    cfg["mute"] = True
    orig_build = playermod.MpvPlayer.build_args
    playermod.MpvPlayer.build_args = lambda self, hwnd: orig_build(self, hwnd) + ["--ao=null", "--mute=yes", *OFFSCREEN_GEOM]
    p = mk_player(cfg)
    shots: dict[str, str] = {}
    try:
        if not check("P2 mpv + vo=gpu 离屏窗口启动", bool(p.start(hwnd=0))):
            return
        p.open_files([SAMPLE])
        t0 = time.time()
        while time.time() - t0 < 12 and not (p.prop("duration") or 0) > 0:
            time.sleep(0.05)
        p._req(["set_property", "pause", True], timeout=3.0)
        p._req(["seek", 1.2, "absolute+exact"], timeout=3.0)
        time.sleep(0.8)

        def shot(name: str) -> str:
            path = os.path.join(TMP, name + ".png")
            p._req(["screenshot-to-file", path, "video"], timeout=6.0)
            for _ in range(60):
                if os.path.isfile(path) and os.path.getsize(path) > 1000:
                    break
                time.sleep(0.05)
            shots[name] = path
            return path

        shot("off")
        applied = {}
        for pid in ("detail", "crisp"):
            msg, ok = p.apply_shader_preset(pid, persist=True)
            applied[pid] = ok
            time.sleep(0.7)
            actual = p.get("glsl-shaders", None)
            if not isinstance(actual, list) or len(actual) != 1:
                applied[pid] = False
            shot(pid)
        msg_off, ok_off = p.apply_shader_preset("off", persist=True)
        time.sleep(0.5)
        shot("off2")
        d_detail = image_stats(shots["detail"], shots["off"])
        d_crisp = image_stats(shots["crisp"], shots["off"])
        d_off2 = image_stats(shots["off2"], shots["off"])
        st = {
            "detail": p.get("glsl-shaders", None),
        }
        check("P2a 内核确认 detail/crisp 热切换成功、off 清空且读回一致",
              applied.get("detail") and applied.get("crisp") and ok_off
              and "生效" in msg and "生效" in msg_off,
              f"detail={applied.get('detail')} crisp={applied.get('crisp')} off={ok_off} last_list={p.get('glsl-shaders')!r}")
        if d_detail and d_crisp and d_off2:
            # 真实实拍样片上双边引导增强按设计克制、无光晕：要求像素确有变化（>0.1% 采样点 >2 级）、
            # crisp 强于 detail、且关闭后重拍与原始逐像素一致（0 漂移证明差异来自 shader 本身）。
            check("P2b 开着真实改像素：detail 改画面、crisp 强于 detail、关闭后重拍零漂移",
                  d_detail[1] > 0.001 and d_detail[0] > 0.02
                  and d_crisp[0] > d_detail[0] and d_crisp[1] >= d_detail[1] * 0.9
                  and d_off2[0] < 0.002,
                  f"detail(mean={d_detail[0]:.3f},nz={d_detail[1]:.3f}) "
                  f"crisp(mean={d_crisp[0]:.3f},nz={d_crisp[1]:.3f}) off重拍(mean={d_off2[0]:.4f})")
        else:
            check("P2b 截图对比可用", False, f"shots={list(shots)}")
        log = ""
        try:
            log = open(p.log_path, encoding="utf-8", errors="replace").read()
        except OSError:
            pass
        # 注意成功行本身含 "(0 errors, 0 warnings)" —— 不能按 "error" 子串一刀切
        err_lines = [ln for ln in log.splitlines()
                     if any(k in ln.lower() for k in ("shader", "glsl", "shaderc"))
                     and any(k in ln.lower() for k in ("status 'failure'", "error:", "failed",
                                                       "compile error", "error compiling"))]
        ok_compile = "shaderc compile status 'success' (0 errors, 0 warnings)" in log
        check("P2c mpv 日志：shaderc 编译 0 错误，无任何 shader/GLSL 失败行",
              ok_compile and not err_lines, f"shaderc_ok={ok_compile} errs={err_lines[:2]}")
    finally:
        playermod.MpvPlayer.build_args = orig_build
        stop_player(p)


def probe_p3_uhd() -> None:
    if not os.path.isfile(SAMPLE_UHD):
        check("P3 4K10bit 样片存在", False, SAMPLE_UHD)
        return
    cfg = cfgmod.Config(os.path.join(TMP, "p3.json"))
    cfg["mute"] = True
    cfg["shader_preset"] = "detail"
    orig_build = playermod.MpvPlayer.build_args
    playermod.MpvPlayer.build_args = lambda self, hwnd: orig_build(self, hwnd) + ["--ao=null", "--mute=yes", *OFFSCREEN_GEOM]
    p = mk_player(cfg)
    try:
        if not check("P3 mpv 启动（4K + detail shader 启动参数）", bool(p.start(hwnd=0))):
            return
        args = p._ipc and True
        p.open_files([SAMPLE_UHD])
        t0 = time.time()
        while time.time() - t0 < 15 and not (p.prop("duration") or 0) > 0:
            time.sleep(0.05)
        p._req(["set_property", "pause", False], timeout=3.0)
        time.sleep(0.8)
        t_pos0 = float(p.get("time-pos", 0) or 0)
        w0 = time.time()
        drop0 = int(p.get("drop-frame-count", 0) or 0) + int(p.get("decoder-frame-drop-count", 0) or 0)
        time.sleep(4.0)
        t_pos1 = float(p.get("time-pos", 0) or 0)
        w1 = time.time()
        drop1 = int(p.get("drop-frame-count", 0) or 0) + int(p.get("decoder-frame-drop-count", 0) or 0)
        hw = str(p.get("hwdec-current", "") or "")
        glsl = p.get("glsl-shaders", None)
        rate = (t_pos1 - t_pos0) / max(1e-3, w1 - w0)
        check("P3 4K10bit HEVC + detail GLSL：推进率≥0.85 且丢帧增量≤2，硬解生效且 shader 在列",
              rate >= 0.85 and (drop1 - drop0) <= 2 and "detail.glsl" in " ".join(glsl or [])
              and hw.lower() not in ("", "no"),
              f"rate={rate:.3f} drops={drop1 - drop0} hwdec={hw} shaders={glsl}")
    finally:
        playermod.MpvPlayer.build_args = orig_build
        stop_player(p)


def _mk_embedded_sub_mkv(work: str) -> str:
    s1 = os.path.join(work, "en.srt")
    s2 = os.path.join(work, "zh.srt")
    with open(s1, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("1\n00:00:00,000 --> 00:00:06,000\nEN_MARKER_ALPHA\n")
    with open(s2, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("1\n00:00:00,000 --> 00:00:06,000\nZH_MARKER_BETA 内嵌字幕\n")
    mkv = os.path.join(work, "sub_embed.mkv")
    subprocess.run([
        FF, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=480x270:r=24:d=6",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-i", s1, "-i", s2,
        "-map", "0:v", "-map", "1:a", "-map", "2:s", "-map", "3:s",
        "-metadata:s:s:0", "language=eng", "-metadata:s:s:1", "language=chi",
        "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-c:s", "srt", mkv,
    ], check=True, capture_output=True)
    return mkv


def probe_p4_embedded_gif() -> None:
    work = os.path.join(TMP, "p4")
    os.makedirs(work, exist_ok=True)
    try:
        mkv = _mk_embedded_sub_mkv(work)
    except Exception as exc:
        check("P4 合成带内嵌双字幕 MKV", False, f"{type(exc).__name__}: {exc}")
        return
    # 1) mpv track-list 的 ff-index 与实际流一致（sid=1 → 首字幕轨，sid=2 → 第二字幕轨）
    pipe = r"\\.\pipe\luhui-p4-" + str(os.getpid())
    logp = os.path.join(work, "mpv.log")
    proc = spawn_mpv(["--sid=2", "--pause=yes"], pipe, logp, media=mkv)
    ipc = Ipc(pipe)
    try:
        time.sleep(1.6)
        tracks = ipc.get("track-list", []) or []
        subs = [t for t in tracks if isinstance(t, dict) and t.get("type") == "sub"]
        info = gifmod.embedded_sub_info(tracks)
        check("P4a 真 mpv track-list：选中第二条内嵌轨时 embedded_sub_info 映射为 0:3（ff-index 语义闭环）",
              len(subs) == 2 and info is not None and info["map"] == "0:3"
              and "chi" in info["label"].lower(),
              f"subs={[(t.get('id'), t.get('ff-index'), t.get('selected'), t.get('lang')) for t in subs]} info={info}")
    finally:
        ipc.close()
        stop_proc(proc)

    # 2) 真 GifStore.start_embedded：烧 0:2（EN）、烧 0:3（ZH）、不烧字幕
    out_dir = os.path.join(work, "gifs")
    os.makedirs(out_dir, exist_ok=True)
    store = gifmod.GifStore(FF)
    results: dict[str, tuple[bool, str, str]] = {}

    def run_job(tag: str, starter) -> None:
        done: list[tuple[bool, str, str]] = []

        def on_done(_jid, ok, detail, path):
            done.append((ok, detail, path))

        store.sig_done.connect(on_done)
        try:
            jid, err = starter()
            if err:
                results[tag] = (False, err, "")
                return
            deadline = time.time() + 90
            while time.time() < deadline and not done:
                QApp.processEvents(QEventLoop.AllEvents, 50)
                time.sleep(0.03)
            results[tag] = done[0] if done else (False, "timeout", "")
        finally:
            try:
                store.sig_done.disconnect(on_done)
            except Exception:
                pass

    run_job("nosub", lambda: store.start(mkv, 0.5, 2.0, out_dir, width=320, fps=10, sub_file=""))
    run_job("en", lambda: store.start_embedded(mkv, 0.5, 2.0, out_dir, width=320, fps=10, sub_map="0:2"))
    run_job("zh", lambda: store.start_embedded(mkv, 0.5, 2.0, out_dir, width=320, fps=10, sub_map="0:3"))
    store.wait(2000)
    QApp.processEvents()
    all_ok = all(v[0] for v in results.values())
    check("P4b 三趟真导出（无字幕 / 烧 EN 0:2 / 烧 ZH 0:3）全部成功",
          all_ok, f"results={ {k: (v[0], v[1][:60], os.path.basename(v[2])) for k, v in results.items()} }")
    leftovers = [f for f in os.listdir(out_dir) if f.startswith(".luhui_sub_") or f.endswith(".log")]
    check("P4c 导出后独占临时字幕与日志零残留", not leftovers, f"leftovers={leftovers}")
    if all_ok:
        # 取 GIF 首帧转 PNG 比较像素（QImage 能直接读 GIF 第一帧）
        def first_png(tag: str) -> str:
            src = results[tag][2]
            img = QImage(src)
            dst = os.path.join(work, tag + "_f0.png")
            img.save(dst, "PNG")
            return dst
        try:
            f0 = {k: first_png(k) for k in ("nosub", "en", "zh")}
            d_en = image_stats(f0["en"], f0["nosub"])
            d_zh = image_stats(f0["zh"], f0["nosub"])
            d_en_zh = image_stats(f0["en"], f0["zh"])
            check("P4d 首帧逐像素：EN/ZH 两条内嵌字幕都真烧进画面，且两轨画面彼此不同（选轨准确）",
                  bool(d_en and d_zh and d_en_zh)
                  and d_en[0] > 0.8 and d_zh[0] > 0.8 and d_en_zh[0] > 0.8,
                  f"en-vs-none(mean={d_en[0] if d_en else -1:.2f}) "
                  f"zh-vs-none(mean={d_zh[0] if d_zh else -1:.2f}) "
                  f"en-vs-zh(mean={d_en_zh[0] if d_en_zh else -1:.2f})")
        except Exception as exc:
            check("P4d 首帧像素比对", False, f"{type(exc).__name__}: {exc}")


def main() -> int:
    for fn in (probe_p1_tweaks, probe_p2_shaders, probe_p3_uhd, probe_p4_embedded_gif):
        try:
            fn()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            check(fn.__name__, False, f"{type(exc).__name__}: {exc}")
    shutil.rmtree(TMP, ignore_errors=True)
    print(f"[FINAL] 2.0.0 真内核探针：{TOTAL - len(FAILS)}/{TOTAL} 通过；红 {len(FAILS)} 条"
          + (f"：{FAILS}" if FAILS else ""), flush=True)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
