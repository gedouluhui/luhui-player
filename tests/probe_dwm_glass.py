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
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SAMPLE = HERE / "samples" / "gelu-sample-1.mp4"
PW_RENDERFULLCONTENT = 2
DIB_RGB_COLORS = 0
MAX_LUMA_DROP = 0.35
EVIDENCE_DIR = "<not-created>"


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
    if not user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(rect)):
        error = ctypes.get_last_error()
        raise OSError(f"GetWindowRect failed GetLastError={error}")
    return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)


def print_window(hwnd: int) -> Capture:
    """Copy the HWND to a top-down DIB without changing visibility, focus or Z-order."""
    try:
        left, top, right, bottom = window_rect(hwnd)
    except Exception as exc:
        return Capture(None, str(exc), (0, 0, 0, 0), ctypes.get_last_error())
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        return Capture(None, f"invalid window rect {width}x{height}", (left, top, right, bottom), 0)
    screen_dc = user32.GetDC(None)
    if not screen_dc:
        return Capture(None, f"GetDC failed GetLastError={ctypes.get_last_error()}",
                       (left, top, right, bottom), ctypes.get_last_error())
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    if not mem_dc:
        user32.ReleaseDC(None, screen_dc)
        return Capture(None, f"CreateCompatibleDC failed GetLastError={ctypes.get_last_error()}",
                       (left, top, right, bottom), ctypes.get_last_error())
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    if not bitmap:
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)
        return Capture(None, f"CreateCompatibleBitmap failed GetLastError={ctypes.get_last_error()}",
                       (left, top, right, bottom), ctypes.get_last_error())
    old = gdi32.SelectObject(mem_dc, bitmap)
    if not old or old == ctypes.c_void_p(-1).value:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)
        return Capture(None, f"SelectObject failed GetLastError={ctypes.get_last_error()}",
                       (left, top, right, bottom), ctypes.get_last_error())
    result: Capture | None = None
    cleanup_errors: list[str] = []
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
            result = Capture(None, why, (left, top, right, bottom), pw_error)
        else:
            from PyQt5.QtGui import QImage
            image = QImage(bytes(pixels), width, height, stride, QImage.Format_RGB32).copy()
            result = Capture(image, "", (left, top, right, bottom), pw_error)
    except Exception as exc:
        result = Capture(None, f"{type(exc).__name__}: {exc}", (left, top, right, bottom),
                         ctypes.get_last_error())
    finally:
        if not gdi32.SelectObject(mem_dc, old):
            cleanup_errors.append(f"SelectObject restore GetLastError={ctypes.get_last_error()}")
        if not gdi32.DeleteObject(bitmap):
            cleanup_errors.append(f"DeleteObject GetLastError={ctypes.get_last_error()}")
        if not gdi32.DeleteDC(mem_dc):
            cleanup_errors.append(f"DeleteDC GetLastError={ctypes.get_last_error()}")
        if not user32.ReleaseDC(None, screen_dc):
            cleanup_errors.append(f"ReleaseDC GetLastError={ctypes.get_last_error()}")
    assert result is not None
    if cleanup_errors:
        result.error = "; ".join(filter(None, (result.error, "GDI cleanup failed: " + "; ".join(cleanup_errors))))
    return result


def crop_window(image, child_rect: tuple[int, int, int, int],
                parent_rect: tuple[int, int, int, int]):
    if image is None or image.isNull():
        return None
    left, top, right, bottom = child_rect
    pl, pt, pr, pb = parent_rect
    # Native child geometry can extend slightly beyond the Qt frame. Crop the real
    # intersection, but reject empty/out-of-image or statistically unmeasurable regions.
    left, top = max(left, pl), max(top, pt)
    right, bottom = min(right, pr, pl + image.width()), min(bottom, pb, pt + image.height())
    x, y, w, h = left - pl, top - pt, right - left, bottom - top
    if w < 4 or h < 4:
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
    code = {"PASS": 0, "FAIL": 1, "ENV": 3}[status]
    say(f"[{status}] {detail}")
    if status == "PASS":
        say("Task 1: Ruling: DWM Acrylic retained as an optional enhancement behind a default-off "
            "setting pending visual approval; QPainter remains mandatory for pointer light and edge dispersion.")
    else:
        say("Task 1: Ruling: DWM Acrylic rejected — real mpv child visibility could not be proven — "
            "cost: glass uses a QPainter optical approximation rather than OS compositing.")
    say(f"[INFO] evidence directory: {EVIDENCE_DIR}")
    return code


DWMSBT_TRANSIENTWINDOW = 4
DWMWA_SYSTEMBACKDROP_TYPE = 38
SYNCHRONIZE = 0x00100000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
STILL_ACTIVE = 259


@dataclass
class Observation:
    """Measurable inputs to the verdict; missing evidence is explicit, never zero-filled."""
    baseline_problem: str = ""
    baseline_capture_ok: bool = True
    before_std: float = 0.0
    applied: bool = False
    readback_type: int | None = None
    readback_hr: int = -1
    native_alive: bool = False
    foreground_unchanged: bool = True
    after_capture_ok: bool = True
    after_n: int = 0
    after_std: float = 0.0
    mpv_exited: bool = False


def classify(observation: Observation) -> tuple[str, str]:
    """FAIL is reserved for a measured visibility/process regression after a valid baseline."""
    o = observation
    if not o.foreground_unchanged:
        return "ENV", "foreground HWND changed; no-foreground gate violated"
    if o.baseline_problem:
        return "ENV", o.baseline_problem
    if not o.baseline_capture_ok:
        return "ENV", "baseline capture or video-region crop is unmeasurable"
    if o.before_std < 4.0:
        return "ENV", "baseline luminance std is below the measurable threshold"
    if not o.native_alive and not o.mpv_exited:
        return "ENV", "native mpv process state could not be confirmed"
    if not o.applied:
        return "ENV", "DwmSetWindowAttribute failed or was not applied"
    if o.readback_hr != 0 or o.readback_type != DWMSBT_TRANSIENTWINDOW:
        return "ENV", (f"DWM readback does not prove Desktop Acrylic: "
                       f"type={o.readback_type} HRESULT={o.readback_hr} "
                       f"expected={DWMSBT_TRANSIENTWINDOW}")
    if not o.after_capture_ok or o.after_n <= 0:
        return "ENV", "post-Acrylic capture, video-region crop or pixel statistics are unmeasurable"
    if o.mpv_exited:
        return "FAIL", "real mpv exited during the probe"
    drop = (o.before_std - o.after_std) / o.before_std
    if drop > MAX_LUMA_DROP:
        return "FAIL", (f"video-region luminance std dropped {drop * 100:.3f}% "
                        f"({o.before_std:.4f} -> {o.after_std:.4f}), over 35%")
    return "PASS", (f"real mpv stayed alive; Desktop Acrylic readback={o.readback_type}; "
                    f"video-region luminance std drop={drop * 100:.3f}% "
                    f"({o.before_std:.4f} -> {o.after_std:.4f})")


def self_check(win32_module) -> None:
    """Exercise verdict, DWM, crop and GDI failure boundaries without creating a window."""
    # Replace only the external DWM call: the production wrapper must pass official
    # Desktop Acrylic=4, not the old Mica=3 mislabeled as Acrylic.
    real_set = win32_module.dwmapi.DwmSetWindowAttribute
    real_supported = win32_module.system_backdrop_supported
    dwm_calls: list[tuple[int, int, int, int]] = []

    def fake_set(hwnd, attribute, pointer, size):
        kind = ctypes.cast(pointer, ctypes.POINTER(wt.DWORD))[0]
        handle_value = hwnd.value if hasattr(hwnd, "value") else hwnd
        dwm_calls.append((int(handle_value), int(attribute), int(kind), int(size)))
        return 0

    win32_module.dwmapi.DwmSetWindowAttribute = fake_set
    win32_module.system_backdrop_supported = lambda: True
    try:
        if not win32_module.set_system_backdrop(123) or not win32_module.set_system_backdrop(123, False):
            raise AssertionError("DWM wrapper self-check returned False")
        if dwm_calls != [(123, 38, 4, 4), (123, 38, 1, 4)]:
            raise AssertionError(f"DWM wrapper self-check passed wrong values: {dwm_calls}")
    finally:
        win32_module.dwmapi.DwmSetWindowAttribute = real_set
        win32_module.system_backdrop_supported = real_supported

    cases = [
        (Observation(baseline_problem="black baseline", applied=True, readback_type=4,
                     readback_hr=0, native_alive=True, before_std=10, after_n=16, after_std=10), "ENV"),
        (Observation(baseline_capture_ok=False, applied=True, readback_type=4,
                     readback_hr=0, native_alive=True, before_std=10, after_n=16, after_std=10), "ENV"),
        (Observation(applied=True, readback_type=4, readback_hr=0, native_alive=True,
                     before_std=10, after_n=16, after_std=10, after_capture_ok=False), "ENV"),
        (Observation(applied=True, readback_type=4, readback_hr=0, native_alive=True,
                     before_std=10, after_n=0, after_std=0), "ENV"),
        (Observation(applied=True, readback_type=3, readback_hr=0, native_alive=True,
                     before_std=10, after_n=16, after_std=10), "ENV"),
        (Observation(applied=True, readback_type=4, readback_hr=1, native_alive=True,
                     before_std=10, after_n=16, after_std=10), "ENV"),
        (Observation(applied=True, readback_type=4, readback_hr=0, native_alive=True,
                     before_std=10, after_n=16, after_std=10, foreground_unchanged=False), "ENV"),
        (Observation(applied=True, readback_type=4, readback_hr=0, native_alive=False,
                     before_std=10, after_n=16, after_std=10), "ENV"),
        (Observation(applied=True, readback_type=4, readback_hr=0, native_alive=True,
                     before_std=10, after_n=16, after_std=10, after_capture_ok=False, mpv_exited=True), "ENV"),
        (Observation(applied=True, readback_type=4, readback_hr=0, native_alive=False,
                     before_std=10, after_n=16, after_std=10, mpv_exited=True), "FAIL"),
        (Observation(applied=True, readback_type=4, readback_hr=0, native_alive=True,
                     before_std=10, after_n=16, after_std=6), "FAIL"),
        (Observation(applied=True, readback_type=4, readback_hr=0, native_alive=True,
                     before_std=10, after_n=16, after_std=7), "PASS"),
    ]
    for observation, expected in cases:
        actual, detail = classify(observation)
        if actual != expected:
            raise AssertionError(f"verdict self-check: expected {expected}, got {actual}: {detail}")

    from PyQt5.QtGui import QImage
    image = QImage(20, 20, QImage.Format_RGB32)
    partial = crop_window(image, (-5, -5, 15, 15), (0, 0, 20, 20))
    if partial is None or (partial.width(), partial.height()) != (15, 15):
        raise AssertionError("crop self-check did not crop the real parent/child intersection")
    if crop_window(image, (30, 30, 40, 40), (0, 0, 20, 20)) is not None:
        raise AssertionError("crop self-check accepted an empty/out-of-image region")
    for width, height in ((3, 3), (4, 3), (3, 4)):
        if crop_window(image, (0, 0, width, height), (0, 0, 20, 20)) is not None:
            raise AssertionError(f"crop self-check accepted unmeasurable {width}x{height} region")
    minimum = crop_window(image, (0, 0, 4, 4), (0, 0, 20, 20))
    if minimum is None or (minimum.width(), minimum.height()) != (4, 4):
        raise AssertionError("crop self-check rejected the minimum measurable 4x4 region")

    # Fail each acquisition in turn. Every resource acquired before the failure must be released.
    global user32, gdi32
    real_user32, real_gdi32 = user32, gdi32
    try:
        for failure in ("screen_dc", "mem_dc", "bitmap", "select", "print", "bits"):
            events: list[str] = []

            def get_rect(_hwnd, rect):
                value = wt.RECT(0, 0, 8, 8)
                ctypes.memmove(rect, ctypes.byref(value), ctypes.sizeof(value))
                return 1

            def get_dc(_hwnd):
                if failure == "screen_dc":
                    return 0
                events.append("acquire_screen_dc")
                return 101

            def create_dc(_dc):
                if failure == "mem_dc":
                    return 0
                events.append("acquire_mem_dc")
                return 102

            def create_bitmap(_dc, _w, _h):
                if failure == "bitmap":
                    return 0
                events.append("acquire_bitmap")
                return 103

            def select(_dc, _bitmap):
                if failure == "select":
                    return 0
                events.append("acquire_selection")
                return 104

            def delete_object(_obj):
                events.append("delete_bitmap")
                return 1

            def delete_dc(_dc):
                events.append("delete_dc")
                return 1

            def release_dc(_hwnd, _dc):
                events.append("release_screen_dc")
                return 1

            user32 = SimpleNamespace(GetWindowRect=get_rect, GetDC=get_dc, ReleaseDC=release_dc,
                                     PrintWindow=lambda *_args: 0 if failure == "print" else 1)
            gdi32 = SimpleNamespace(CreateCompatibleDC=create_dc, CreateCompatibleBitmap=create_bitmap,
                                    SelectObject=select, DeleteObject=delete_object, DeleteDC=delete_dc,
                                    GetDIBits=lambda *_args: 0 if failure == "bits" else 8)
            capture = print_window(1)
            if capture.error:
                expected_events = {
                    "screen_dc": [],
                    "mem_dc": ["release_screen_dc"],
                    "bitmap": ["delete_dc", "release_screen_dc"],
                    "select": ["delete_bitmap", "delete_dc", "release_screen_dc"],
                    "print": ["delete_bitmap", "delete_dc", "release_screen_dc"],
                    "bits": ["delete_bitmap", "delete_dc", "release_screen_dc"],
                }[failure]
                cleanup_events = [event for event in events if not event.startswith("acquire_")]
                if cleanup_events != expected_events:
                    raise AssertionError(f"GDI {failure} cleanup: {cleanup_events} != {expected_events}")
            else:
                raise AssertionError(f"GDI {failure} failure was not reported")
    finally:
        user32, gdi32 = real_user32, real_gdi32
    say("[PASS] probe self-check: 12 verdict boundaries, 2 DWM calls, 6 crop boundaries, "
        "6 GDI failure paths")


def native_process_state(handle: int) -> bool | None:
    """True=running, False=signaled/exited, None=state unavailable (never guess alive)."""
    if not handle:
        return None
    result = int(kernel32.WaitForSingleObject(wt.HANDLE(handle), 0))
    if result == WAIT_TIMEOUT:
        return True
    if result == WAIT_OBJECT_0:
        return False
    return None


class ProbeStop(Exception):
    def __init__(self, status: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def stop(status: str, detail: str) -> None:
    raise ProbeStop(status, detail)


def cleanup(app, win, hwnd: int, proc, ipc, watchdog, process_handle: int,
            foreground_before: int, job_bound: bool) -> list[str]:
    """Close and verify every resource; failures are reported, never hidden by forced process exit."""
    errors: list[str] = []
    from PyQt5.QtCore import Qt
    # Capture live references before closeEvent clears MpvPlayer._proc/_ipc.
    proc = proc or getattr(win.player, "_proc", None)
    ipc = ipc or getattr(win.player, "_ipc", None)
    watchdog = watchdog or getattr(win.player, "_watchdog", None)
    ipc_threads = ([t for t in (ipc._reader, ipc._writer) if t is not None]
                   if ipc is not None else [])
    say("[INFO] cleanup: closing hidden player and destroying its native window")
    try:
        win.setAttribute(Qt.WA_DeleteOnClose, True)
        win.close()  # MainWindow.closeEvent quits mpv, closes IPC/session and uninstalls Chrome.
        for _ in range(5):
            app.processEvents()
    except Exception as exc:
        errors.append(f"window close: {type(exc).__name__}: {exc}")

    if proc is not None:
        if not job_bound:
            errors.append("mpv kill-on-close Job binding was not verified")
        try:
            proc.wait(timeout=5.0)
        except Exception:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2.0)
                except Exception as exc:
                    errors.append(f"mpv termination: {type(exc).__name__}: {exc}")
    if process_handle:
        try:
            state = kernel32.WaitForSingleObject(wt.HANDLE(process_handle), 5000)
            exit_code = wt.DWORD(0)
            queried = bool(kernel32.GetExitCodeProcess(wt.HANDLE(process_handle), ctypes.byref(exit_code)))
            say(f"[INFO] cleanup: native_mpv_wait={state} exit_code={exit_code.value} "
                f"exit_code_query={queried}")
            if state != WAIT_OBJECT_0 or not queried or exit_code.value == STILL_ACTIVE:
                errors.append(f"native mpv still active or unqueryable: wait={state} "
                              f"exit_code={exit_code.value} queried={queried}")
        except Exception as exc:
            errors.append(f"native mpv verification: {type(exc).__name__}: {exc}")
        finally:
            if not kernel32.CloseHandle(wt.HANDLE(process_handle)):
                errors.append(f"CloseHandle(process) GetLastError={ctypes.get_last_error()}")

    if watchdog is not None and watchdog.ident is not None:
        watchdog.join(timeout=5.0)
        if watchdog.is_alive():
            errors.append("mpv watchdog thread is still alive after 5s")
    say(f"[INFO] cleanup: watchdog_alive={watchdog.is_alive() if watchdog and watchdog.ident else None}")

    if ipc is not None:
        try:
            ipc.close()  # idempotent; verifies the real named-pipe reader/writer teardown
            for thread in ipc_threads:
                if thread.ident is not None:
                    thread.join(timeout=2.0)
                if thread.ident is not None and thread.is_alive():
                    errors.append(f"IPC thread still alive: {thread.name}")
            pipe_closed = bool(ipc._pipe.wait_closed(0))
            say(f"[INFO] cleanup: ipc_threads_alive={[t.name for t in ipc_threads if t.is_alive()]} "
                f"pipe_closed={pipe_closed}")
            if not ipc_threads:
                errors.append("IPC reader/writer thread references were unavailable for verification")
            if not pipe_closed:
                errors.append("IPC named pipe is not verified closed")
        except Exception as exc:
            errors.append(f"IPC cleanup: {type(exc).__name__}: {exc}")

    try:
        from PyQt5 import sip
        from PyQt5.QtCore import QCoreApplication, QEvent, Qt
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        for _ in range(5):
            app.processEvents()
        native_alive = bool(user32.IsWindow(wt.HWND(hwnd)))
        qt_deleted = bool(sip.isdeleted(win))
        say(f"[INFO] cleanup: native_hwnd_alive={native_alive} qt_object_deleted={qt_deleted}")
        if native_alive or not qt_deleted:
            errors.append(f"native Qt window destruction unverified: HWND={native_alive} "
                          f"QtDeleted={qt_deleted}")
    except Exception as exc:
        errors.append(f"Qt destruction verification: {type(exc).__name__}: {exc}")

    foreground_after = int(user32.GetForegroundWindow() or 0)
    if foreground_after != foreground_before:
        errors.append(f"foreground changed during cleanup: {foreground_before}->{foreground_after}")
    return errors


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
        return ruling("ENV", "required probe API missing: " + ", ".join(missing))
    for path in (cfgmod.MPV_EXE, cfgmod.FFMPEG_EXE):
        if not Path(path).is_file():
            return ruling("ENV", f"runtime binary missing: {path}")

    global user32, gdi32, dwmapi, kernel32
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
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
    user32.IsWindow.argtypes = [wt.HWND]
    user32.IsWindow.restype = wt.BOOL
    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    kernel32.WaitForSingleObject.restype = wt.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    kernel32.GetExitCodeProcess.restype = wt.BOOL
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.restype = wt.BOOL
    kernel32.IsProcessInJob.argtypes = [wt.HANDLE, wt.HANDLE, ctypes.POINTER(wt.BOOL)]
    kernel32.IsProcessInJob.restype = wt.BOOL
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

    try:
        self_check(win32)
    except Exception as exc:
        return ruling("ENV", f"probe self-check failed: {type(exc).__name__}: {exc}")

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
    verdict: tuple[str, str] = ("ENV", "probe did not complete")
    win = None
    hwnd = 0
    proc = None
    ipc = None
    watchdog = None
    process_handle = 0
    job_bound = False

    def foreground_gate() -> None:
        current = int(user32.GetForegroundWindow() or 0)
        visible = bool(user32.IsWindowVisible(wt.HWND(hwnd)))
        if current != foreground_before or visible:
            stop("ENV", f"no-foreground gate violated: foreground={foreground_before}->{current}; "
                        f"Win32Visible={visible}; probe stopped")

    def pump() -> None:
        app.processEvents()
        foreground_gate()

    try:
        win = MainWindow(cfg, files=[])
        hwnd = int(win.winId())  # create the native HWND while still hidden
        proc = win.player._proc
        ipc = win.player._ipc
        watchdog = win.player._watchdog
        win.setAttribute(Qt.WA_DontShowOnScreen, True)
        win.move(60, 60)
        win.resize(1180, 720)
        win.show()  # no raise_(), activateWindow(), SetForegroundWindow() or activation flag
        win.layout().activate()
        for _ in range(5):
            pump()
        foreground_gate()
        say(f"[INFO] player_hwnd={hwnd} QtVisible={win.isVisible()} "
            f"Win32Visible={bool(user32.IsWindowVisible(wt.HWND(hwnd)))} "
            f"DontShowOnScreen={bool(win.testAttribute(Qt.WA_DontShowOnScreen))} "
            f"foreground_unchanged={int(user32.GetForegroundWindow() or 0) == foreground_before}")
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
            stop("ENV", f"mpv did not report video-params and numeric time-pos: {props}; "
                        f"running={win.player.running} chrome_error={win.chrome.last_error!r}")
        win.player.set_prop("loop-file", "inf")
        mpv_pid_before = win.player.mpv_pid
        proc = win.player._proc
        ipc = win.player._ipc
        watchdog = win.player._watchdog
        if not mpv_pid_before:
            stop("ENV", "mpv PID unavailable after readiness")
        process_handle = int(kernel32.OpenProcess(
            SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, int(mpv_pid_before)) or 0)
        if not process_handle:
            stop("ENV", f"OpenProcess(mpv) failed GetLastError={ctypes.get_last_error()}")
        if native_process_state(process_handle) is not True:
            stop("ENV", "native mpv process is not confirmed alive before baseline")
        job = win32.job_handle()
        in_job = wt.BOOL(0)
        job_bound = bool(job and kernel32.IsProcessInJob(
            wt.HANDLE(process_handle), wt.HANDLE(job), ctypes.byref(in_job)) and in_job.value)
        say(f"[INFO] mpv_pid={mpv_pid_before} native_alive=True job_bound={job_bound} "
            f"ready video-params={props['video-params']} time-pos={props['time-pos']:.3f} "
            f"duration={props['duration']} current-vo={props['vo']}")
        if not job_bound:
            stop("ENV", "mpv is not verifiably assigned to the kill-on-close Job Object")

        video_hwnd = int(win.video.hwnd)
        deadline = time.monotonic() + 5.0
        children: list[int] = []
        child = 0
        while time.monotonic() < deadline:
            children = win32.direct_children(video_hwnd)
            if children:
                # WA_DontShowOnScreen keeps the native tree invisible; visibility is not liveness.
                child = max(children, key=lambda h: (window_rect(h)[2] - window_rect(h)[0])
                            * (window_rect(h)[3] - window_rect(h)[1]))
                break
            pump()
            time.sleep(0.02)
        if not child:
            stop("ENV", f"real mpv child HWND did not appear under video_hwnd={video_hwnd}; "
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
        if parent_before.error or child_before.error or region_before is None:
            baseline_problem = (f"baseline capture/crop failed: parent={parent_before.error!r}; "
                                f"child={child_before.error!r}; crop={region_before is not None}")
        elif before["std"] < 4.0 or before["chroma"] < 0.01:
            baseline_problem = ("baseline player capture contains no measurable real video frame; "
                                "PrintWindow cannot establish mpv child visibility in this hidden-window mode")
        foreground_gate()
        if baseline_problem:
            stop("ENV", f"{baseline_problem}; DWM attribute not applied")
        if native_process_state(process_handle) is not True:
            stop("ENV", "native mpv process is not confirmed alive immediately before DWM apply")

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
        native_state = native_process_state(process_handle)
        mpv_pid_after = win.player.mpv_pid
        native_alive = bool(native_state is True and mpv_pid_after == mpv_pid_before)
        foreground_unchanged = int(user32.GetForegroundWindow() or 0) == foreground_before
        drop = (before["std"] - after["std"]) / before["std"] if before["std"] else 0.0
        say(f"[INFO] set_system_backdrop={applied} readback_type={type_after} "
            f"readback_HRESULT={type_hr} (0x{type_hr & 0xffffffff:08X}) "
            f"target_type={DWMSBT_TRANSIENTWINDOW}")
        say(f"[INFO] after parent PrintWindow error={parent_after.error or 'none'} "
            f"GetLastError={parent_after.win_error} rect={parent_after.rect}")
        say(f"[INFO] after child PrintWindow error={child_after.error or 'none'} "
            f"GetLastError={child_after.win_error} rect={child_after.rect}")
        say(f"[INFO] {stats_line('after parent video region', after)}")
        say(f"[INFO] {stats_line('after direct mpv child', child_after_stats)}")
        say(f"[INFO] luminance_std_drop={drop * 100:.3f}% threshold=35.000% "
            f"native_mpv_alive={native_alive} native_state={native_state} "
            f"mpv_pid={mpv_pid_before}->{mpv_pid_after} time_pos={win.player.prop('time-pos')} "
            f"foreground_unchanged={foreground_unchanged}")
        if region_after is not None:
            region_after.save(str(EVIDENCE_DIR / "after-parent-video.png"))
        if child_after.image is not None:
            child_after.image.save(str(EVIDENCE_DIR / "after-mpv-child.png"))
        if parent_after.image is not None:
            parent_after.image.save(str(EVIDENCE_DIR / "after-player.png"))
        observation = Observation(
            baseline_problem=baseline_problem,
            baseline_capture_ok=not (parent_before.error or child_before.error or region_before is None),
            before_std=before["std"], applied=applied, readback_type=type_after,
            readback_hr=type_hr, native_alive=native_alive,
            foreground_unchanged=foreground_unchanged,
            after_capture_ok=not (parent_after.error or child_after.error or region_after is None
                                  or after["n"] == 0),
            after_n=after["n"], after_std=after["std"], mpv_exited=native_state is False,
        )
        verdict = classify(observation)
    except ProbeStop as exc:
        verdict = (exc.status, exc.detail)
    except Exception as exc:
        verdict = ("ENV", f"probe could not measure real pixels: {type(exc).__name__}: {exc}")
    finally:
        os.environ.pop("LUHUI_GLASS_PROBE", None)
        if win is not None:
            errors = cleanup(app, win, hwnd, proc, ipc, watchdog, process_handle,
                             foreground_before, job_bound)
            if errors:
                for error in errors:
                    say(f"[ENV] cleanup verification failed: {error}")
                if verdict[0] == "PASS":
                    verdict = ("ENV", "cleanup verification failed; PASS revoked: " + "; ".join(errors))
            else:
                say("[INFO] cleanup: verified mpv PID/handle, watchdog, IPC, Qt HWND and foreground")
    return ruling(*verdict)


if __name__ == "__main__":
    try:
        code = main()
    except Exception as exc:
        say(f"[ENV] unhandled probe setup failure: {type(exc).__name__}: {exc}")
        code = 3
    # Normal interpreter teardown is intentional. A native Qt/DWM destruction crash
    # must remain visible as an independent defect, not be hidden by bypassing teardown.
    sys.stdout.flush()
    sys.stderr.flush()
    sys.exit(code)
