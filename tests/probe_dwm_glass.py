"""Task 1 feasibility probe: Windows DWM Acrylic versus the real mpv child window.

Run on a Windows desktop session:
    python tests/probe_dwm_glass.py

The Qt window uses WA_DontShowOnScreen. It is never raised or activated; all pixels
come from PrintWindow(..., PW_RENDERFULLCONTENT). PASS/FAIL/ENV map to exit 0/1/3.
An unreadable capture is ENV, never evidence that the video stayed visible.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from dataclasses import dataclass
import math
import os
from pathlib import Path
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SAMPLE = HERE / "samples" / "gelu-sample-1.mp4"
PW_RENDERFULLCONTENT = 2
DIB_RGB_COLORS = 0
MAX_LUMA_DROP = 0.35
EVIDENCE_DIR = "<not-created>"
EXIT_CODE = 3


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


@dataclass
class Capture:
    image: object
    error: str
    rect: tuple[int, int, int, int]
    win_error: int


def say(message: str) -> None:
    print(message, flush=True)


def setup_isolated_data() -> Path:
    data = Path(tempfile.mkdtemp(prefix="luhui-dwm-glass-"))
    # Config prefers LUHUI_DATA, so both names must point at the same isolated tree.
    os.environ["GELU_DATA"] = str(data)
    os.environ["LUHUI_DATA"] = str(data)
    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.environ["QT_QPA_PLATFORM"] = "windows"
    # refresh_frame() must not enable Acrylic before the baseline capture.
    os.environ.pop("LUHUI_GLASS_PROBE", None)
    return data


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = wt.RECT()
    user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(rect))
    return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)


def print_window(hwnd: int) -> Capture:
    """Copy the HWND to a top-down DIB without changing visibility, focus or Z-order."""
    left, top, right, bottom = window_rect(hwnd)
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        return Capture(None, f"invalid window rect {width}x{height}", (left, top, right, bottom), 0)
    screen_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    old = gdi32.SelectObject(mem_dc, bitmap)
    try:
        ctypes.set_last_error(0)
        ok = bool(user32.PrintWindow(wt.HWND(hwnd), mem_dc, PW_RENDERFULLCONTENT))
        pw_error = ctypes.get_last_error()
        stride = ((width * 32 + 31) // 32) * 4
        pixels = (ctypes.c_ubyte * (stride * height))()
        info = BITMAPINFOHEADER()
        info.biSize = ctypes.sizeof(info)
        info.biWidth = width
        info.biHeight = -height       # top-down rows; DIB default is bottom-up
        info.biPlanes = 1
        info.biBitCount = 32
        info.biCompression = 0        # BI_RGB
        info.biSizeImage = stride * height
        copied = gdi32.GetDIBits(mem_dc, bitmap, 0, height, pixels, ctypes.byref(info), DIB_RGB_COLORS)
        if not ok or copied != height:
            why = f"PrintWindow={int(ok)} GetLastError={pw_error}; GetDIBits rows={copied}/{height}"
            return Capture(None, why, (left, top, right, bottom), pw_error)
        from PyQt5.QtGui import QImage
        image = QImage(bytes(pixels), width, height, stride, QImage.Format_RGB32).copy()
        return Capture(image, "", (left, top, right, bottom), pw_error)
    finally:
        gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)


def crop_window(image, child_rect: tuple[int, int, int, int],
                parent_rect: tuple[int, int, int, int]):
    left, top, right, bottom = child_rect
    pl, pt, _pr, _pb = parent_rect
    x, y = max(0, left - pl), max(0, top - pt)
    w, h = min(image.width() - x, right - left), min(image.height() - y, bottom - top)
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        return None
    return image.copy(x, y, w, h)


def luma_stats(image) -> dict[str, float]:
    """Population luminance standard deviation over every pixel in the video region."""
    import numpy as np
    if image is None or image.isNull() or image.width() < 4 or image.height() < 4:
        return {"std": 0.0, "mean": 0.0, "min": 0.0, "max": 0.0, "chroma": 0.0, "n": 0}
    image = image.convertToFormat(4)  # QImage.Format_RGB32, BGRX in memory on Windows
    pixels = image.constBits()
    pixels.setsize(image.byteCount())  # PyQt5 sip.voidptr otherwise has unknown buffer size
    pixels = np.frombuffer(pixels, dtype=np.uint8)
    pixels = pixels.reshape(image.height(), image.bytesPerLine() // 4, 4)[:, :image.width(), :]
    bgr = pixels[:, :, :3].astype(np.float32)
    luma = bgr[:, :, 2] * 0.2126 + bgr[:, :, 1] * 0.7152 + bgr[:, :, 0] * 0.0722
    chroma = pixels[:, :, :3].max(axis=2).astype(np.int16) - pixels[:, :, :3].min(axis=2)
    return {
        "std": float(luma.std()), "mean": float(luma.mean()),
        "min": float(luma.min()), "max": float(luma.max()),
        "chroma": float((chroma >= 40).mean()), "n": int(luma.size),
    }


def stats_line(label: str, stats: dict[str, float]) -> str:
    return (f"{label}: std={stats['std']:.4f} mean={stats['mean']:.3f} "
            f"min={stats['min']:.1f} max={stats['max']:.1f} "
            f"chroma={stats['chroma'] * 100:.2f}% pixels={stats['n']}")


def composition_enabled() -> tuple[bool | None, int]:
    enabled = wt.BOOL(0)
    hr = int(dwmapi.DwmIsCompositionEnabled(ctypes.byref(enabled)))
    return (bool(enabled.value) if hr == 0 else None), hr


def backdrop_type(hwnd: int) -> tuple[int | None, int]:
    value = wt.DWORD(0)
    hr = int(dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 38, ctypes.byref(value), ctypes.sizeof(value)))
    return (int(value.value) if hr == 0 else None), hr


def ruling(status: str, detail: str) -> int:
    global EXIT_CODE
    code = {"PASS": 0, "FAIL": 1, "ENV": 3}[status]
    EXIT_CODE = code
    say(f"[{status}] {detail}")
    if status == "PASS":
        say("Task 1: Ruling: DWM Acrylic retained as an optional enhancement behind a default-off "
            "setting pending visual approval; QPainter remains mandatory for pointer light and edge dispersion.")
    else:
        say("Task 1: Ruling: DWM Acrylic rejected — real mpv child visibility could not be proven — "
            "cost: glass uses a QPainter optical approximation rather than OS compositing.")
    say(f"[INFO] evidence directory: {EVIDENCE_DIR}")
    return code


def main() -> int:
    global EVIDENCE_DIR
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    if sys.platform != "win32":
        return ruling("ENV", f"Windows DWM probe requires win32, got {sys.platform}")
    if not SAMPLE.is_file():
        return ruling("ENV", f"bundled sample missing: {SAMPLE}")

    EVIDENCE_DIR = setup_isolated_data()
    sys.path.insert(0, str(ROOT))
    say(f"[INFO] GELU_DATA={os.environ['GELU_DATA']}")
    say(f"[INFO] LUHUI_DATA={os.environ['LUHUI_DATA']} (config precedence alias)")

    from app import config as cfgmod
    from app import win32
    from PyQt5.QtCore import QT_VERSION_STR, Qt
    from PyQt5.QtGui import QColor, QImage
    from PyQt5.QtWidgets import QApplication
    from app.ui import theme
    from app.ui.main_window import MainWindow

    missing = [name for name in ("set_system_backdrop", "system_backdrop_supported")
               if not callable(getattr(win32, name, None))]
    if missing:
        return ruling("FAIL", "required probe API missing: " + ", ".join(missing))
    for path in (cfgmod.MPV_EXE, cfgmod.FFMPEG_EXE):
        if not Path(path).is_file():
            return ruling("ENV", f"runtime binary missing: {path}")

    global user32, gdi32, dwmapi
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    user32.GetWindowRect.argtypes = [wt.HWND, ctypes.c_void_p]
    user32.GetWindowRect.restype = wt.BOOL
    user32.GetDC.argtypes = [wt.HWND]
    user32.GetDC.restype = wt.HDC
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
    user32.PrintWindow.restype = wt.BOOL
    user32.IsWindowVisible.argtypes = [wt.HWND]
    user32.IsWindowVisible.restype = wt.BOOL
    user32.GetForegroundWindow.restype = wt.HWND
    gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
    gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    gdi32.SelectObject.restype = wt.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    gdi32.DeleteObject.restype = wt.BOOL
    gdi32.DeleteDC.argtypes = [wt.HDC]
    gdi32.DeleteDC.restype = wt.BOOL
    gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
                                ctypes.c_void_p, wt.UINT]
    gdi32.GetDIBits.restype = ctypes.c_int
    dwmapi.DwmIsCompositionEnabled.argtypes = [ctypes.POINTER(wt.BOOL)]
    dwmapi.DwmIsCompositionEnabled.restype = ctypes.c_long
    dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

    version = sys.getwindowsversion()
    say(f"[INFO] Windows={version.major}.{version.minor} build={version.build} "
        f"win11={win32.is_win11()} Qt={QT_VERSION_STR}")
    composed, dwm_hr = composition_enabled()
    say(f"[INFO] DwmIsCompositionEnabled={composed} HRESULT={dwm_hr} (0x{dwm_hr & 0xffffffff:08X})")
    say(f"[INFO] system_backdrop_supported={win32.system_backdrop_supported()}")
    if not win32.system_backdrop_supported():
        return ruling("ENV", f"DWM Acrylic unavailable: win11={win32.is_win11()} "
                             f"composition={composed} HRESULT={dwm_hr}")

    # Positive control: equal halves of pure red/blue have hand-derived population
    # luminance std |0.2126*255 - 0.0722*255| / 2 = 17.901.
    control = QImage(16, 16, QImage.Format_RGB32)
    for y in range(16):
        for x in range(16):
            control.setPixelColor(x, y, QColor(255, 0, 0) if x < 8 else QColor(0, 0, 255))
    control_stats = luma_stats(control)
    say(f"[INFO] luminance positive control: std={control_stats['std']:.4f} "
        f"expected=17.9010 chroma={control_stats['chroma'] * 100:.2f}%")
    if abs(control_stats["std"] - 17.901) > 0.1 or control_stats["chroma"] < 0.99:
        return ruling("ENV", "luminance calculator failed its known-pixel positive control")

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    cfg = cfgmod.Config()
    cfg["resume"] = False
    cfg["mute"] = True
    cfg["volume"] = 0
    cfg["always_on_top"] = False
    cfg.save()
    theme.install(app, str(cfg["theme_accent"]))
    app.setStyleSheet(theme.qss())
    foreground_before = int(user32.GetForegroundWindow() or 0)
    win = MainWindow(cfg, files=[])
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.move(60, 60)
    win.resize(1180, 720)
    win.show()  # deliberately no raise_(), activateWindow(), SetForegroundWindow() or activation flag
    win.layout().activate()

    def pump() -> None:
        app.processEvents()

    try:
        for _ in range(5):
            pump()
        hwnd = int(win.winId())
        say(f"[INFO] player_hwnd={hwnd} QtVisible={win.isVisible()} "
            f"Win32Visible={bool(user32.IsWindowVisible(wt.HWND(hwnd)))} "
            f"DontShowOnScreen={bool(win.testAttribute(Qt.WA_DontShowOnScreen))}")
        win.add_paths([str(SAMPLE)])
        deadline = time.monotonic() + 25.0
        props: dict = {}
        while time.monotonic() < deadline:
            pump()
            props = {
                "video-params": win.player.get("video-params"),
                "time-pos": win.player.prop("time-pos"),
                "duration": win.player.prop("duration"),
                "vo": win.player.get("current-vo"),
            }
            video = props.get("video-params")
            pos = props.get("time-pos")
            if (win.player.running and isinstance(video, dict) and video.get("w", 0) > 0
                    and isinstance(pos, (int, float)) and math.isfinite(float(pos))):
                break
            time.sleep(0.02)
        else:
            return ruling("ENV", f"mpv did not report video-params and numeric time-pos: {props}; "
                                 f"running={win.player.running} chrome_error={win.chrome.last_error!r}")
        win.player.set_prop("loop-file", "inf")
        mpv_pid_before = win.player.mpv_pid
        say(f"[INFO] mpv_pid={mpv_pid_before} ready video-params={props['video-params']} "
            f"time-pos={props['time-pos']:.3f} duration={props['duration']} current-vo={props['vo']}")

        video_hwnd = int(win.video.hwnd)
        deadline = time.monotonic() + 5.0
        children: list[int] = []
        child = 0
        while time.monotonic() < deadline:
            children = win32.direct_children(video_hwnd)
            if children:
                # WA_DontShowOnScreen deliberately keeps the native tree invisible;
                # IsWindowVisible is therefore not a child-liveness test here.
                child = max(children, key=lambda h: (window_rect(h)[2] - window_rect(h)[0])
                            * (window_rect(h)[3] - window_rect(h)[1]))
                break
            pump()
            time.sleep(0.02)
        if not child:
            return ruling("ENV", f"real mpv child HWND did not appear under video_hwnd={video_hwnd}; "
                                 f"children={children}")
        say(f"[INFO] video_hwnd={video_hwnd} children={children} selected_mpv_child={child} "
            f"child_rect={window_rect(child)}")

        parent_before = print_window(hwnd)
        child_before = print_window(child)
        parent_rect = parent_before.rect
        child_rect = child_before.rect
        region_before = (crop_window(parent_before.image, child_rect, parent_rect)
                         if parent_before.image is not None else None)
        region_child_before = child_before.image
        before = luma_stats(region_before)
        child_before_stats = luma_stats(region_child_before)
        say(f"[INFO] baseline parent PrintWindow error={parent_before.error or 'none'} "
            f"GetLastError={parent_before.win_error} rect={parent_rect}")
        say(f"[INFO] baseline child PrintWindow error={child_before.error or 'none'} "
            f"GetLastError={child_before.win_error} rect={child_rect}")
        say(f"[INFO] {stats_line('baseline parent video region', before)}")
        say(f"[INFO] {stats_line('baseline direct mpv child', child_before_stats)}")
        if region_before is not None:
            region_before.save(str(EVIDENCE_DIR / "before-parent-video.png"))
        if child_before.image is not None:
            child_before.image.save(str(EVIDENCE_DIR / "before-mpv-child.png"))
        if parent_before.image is not None:
            parent_before.image.save(str(EVIDENCE_DIR / "before-player.png"))
        baseline_problem = ""
        if parent_before.error or child_before.error:
            baseline_problem = (f"baseline PrintWindow failed: parent={parent_before.error!r}; "
                                f"child={child_before.error!r}")
        elif before["std"] < 4.0 or before["chroma"] < 0.01:
            baseline_problem = ("baseline player capture contains no measurable real video frame; "
                                "PrintWindow cannot establish mpv child visibility in this hidden-window mode")
        if baseline_problem:
            say(f"[ENV] {baseline_problem}; continuing only to record Acrylic API/readback evidence")

        os.environ["LUHUI_GLASS_PROBE"] = "1"
        applied = win32.set_system_backdrop(hwnd, True)
        win.chrome.refresh_frame()  # exercise the exact opt-in Chrome.refresh_frame() consumer
        for _ in range(5):
            pump()
        type_after, type_hr = backdrop_type(hwnd)
        parent_after = print_window(hwnd)
        child_after = print_window(child)
        region_after = (crop_window(parent_after.image, child_after.rect, parent_after.rect)
                        if parent_after.image is not None else None)
        after = luma_stats(region_after)
        child_after_stats = luma_stats(child_after.image)
        alive = bool(win.player.running and win.player.mpv_pid == mpv_pid_before)
        foreground_after = int(user32.GetForegroundWindow() or 0)
        drop = (before["std"] - after["std"]) / before["std"] if before["std"] else 0.0
        say(f"[INFO] set_system_backdrop={applied} readback_type={type_after} "
            f"readback_HRESULT={type_hr} (0x{type_hr & 0xffffffff:08X})")
        say(f"[INFO] after parent PrintWindow error={parent_after.error or 'none'} "
            f"GetLastError={parent_after.win_error} rect={parent_after.rect}")
        say(f"[INFO] after child PrintWindow error={child_after.error or 'none'} "
            f"GetLastError={child_after.win_error} rect={child_after.rect}")
        say(f"[INFO] {stats_line('after parent video region', after)}")
        say(f"[INFO] {stats_line('after direct mpv child', child_after_stats)}")
        say(f"[INFO] luminance_std_drop={drop * 100:.3f}% threshold=35.000% mpv_alive={alive} "
            f"mpv_pid={mpv_pid_before}->{win.player.mpv_pid} "
            f"time_pos={win.player.prop('time-pos')} foreground_unchanged={foreground_before == foreground_after}")
        if region_after is not None:
            region_after.save(str(EVIDENCE_DIR / "after-parent-video.png"))
        if child_after.image is not None:
            child_after.image.save(str(EVIDENCE_DIR / "after-mpv-child.png"))
        if parent_after.image is not None:
            parent_after.image.save(str(EVIDENCE_DIR / "after-player.png"))
        if not applied:
            return ruling("FAIL", "DwmSetWindowAttribute(DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_ACRYLIC) failed")
        if not alive:
            return ruling("FAIL", f"real mpv exited during Acrylic probe: pid={win.player.mpv_pid}")
        if parent_after.error or child_after.error:
            return ruling("ENV", f"post-Acrylic PrintWindow failed: parent={parent_after.error!r}; "
                                 f"child={child_after.error!r}")
        if baseline_problem:
            return ruling("ENV", f"{baseline_problem}; after std={after['std']:.4f}, "
                                 f"direct child std={child_after_stats['std']:.4f}")
        if drop > MAX_LUMA_DROP:
            return ruling("FAIL", f"video-region luminance std dropped {drop * 100:.3f}% "
                                  f"({before['std']:.4f} -> {after['std']:.4f}), over 35%")
        return ruling("PASS", f"real mpv stayed alive; video-region luminance std drop={drop * 100:.3f}% "
                              f"({before['std']:.4f} -> {after['std']:.4f})")
    except Exception as exc:
        return ruling("ENV", f"probe could not measure real pixels: {type(exc).__name__}: {exc}")
    finally:
        os.environ.pop("LUHUI_GLASS_PROBE", None)
        try:
            if "win" in locals() and "app" in locals():
                # Destroy the hidden probe window with its backdrop still assigned;
                # only the process teardown is bypassed after explicit cleanup below.
                say("[INFO] cleanup: closing player")
                win.close()
                say("[INFO] cleanup: joining mpv watchdog")
                watchdog = getattr(win.player, "_watchdog", None)
                if watchdog is not None:
                    watchdog.join(timeout=3.0)
                say(f"[INFO] cleanup: watchdog_alive={watchdog.is_alive() if watchdog else None}")
                for _ in range(5):
                    app.processEvents()
                say("[INFO] cleanup: complete")
        except Exception as exc:
            say(f"[INFO] cleanup: {type(exc).__name__}: {exc}")
        # PyQt5 5.15.2 can access-violate when this hidden native/Acrylic window
        # frame is destroyed. mpv, IPC and the watchdog are closed above; leave
        # without running Python/Qt destructors so the promised 0/1/3 survives.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(EXIT_CODE)


if __name__ == "__main__":
    try:
        code = main()
    except Exception as exc:
        say(f"[ENV] unhandled probe setup failure: {type(exc).__name__}: {exc}")
        code = 3
    # MainWindow.closeEvent() has already synchronously quit mpv and closed IPC.
    # PyQt5 5.15.2 can access-violate during interpreter teardown of this hidden
    # native window tree; bypass only that teardown so the documented 0/1/3 survives.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
