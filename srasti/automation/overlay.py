"""Transparent, click-through Windows HUD overlay for SRASTI Skydive visual guidance."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import os
import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass
class OverlayShape:
    kind: str  # "box" | "reticle" | "banner"
    x: int
    y: int
    w: int
    h: int
    label: str
    expires_at: float


class SkydiveOverlay:
    """Draws non-intrusive cyan bounding boxes, click reticles, and guide banners on screen."""

    TRANSPARENT_KEY = 0x00010101  # RGB(1, 1, 1)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._shapes: list[OverlayShape] = []
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._hwnd: int = 0
        self._enabled = True

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not self._enabled:
            self.clear()

    def highlight_box(self, x: int, y: int, w: int, h: int, label: str = "", duration: float = 3.0) -> None:
        if not self._enabled or os.name != "nt":
            return
        self._ensure_started()
        with self._lock:
            now = time.monotonic()
            self._shapes = [s for s in self._shapes if s.expires_at > now]
            self._shapes.append(
                OverlayShape("box", int(x), int(y), max(16, int(w)), max(16, int(h)), label[:64], now + duration)
            )
        self._invalidate()

    def show_click_marker(self, x: int, y: int, label: str = "", duration: float = 1.4) -> None:
        if not self._enabled or os.name != "nt":
            return
        self._ensure_started()
        with self._lock:
            now = time.monotonic()
            self._shapes = [s for s in self._shapes if s.expires_at > now]
            self._shapes.append(
                OverlayShape("reticle", int(x), int(y), 44, 44, label[:48], now + duration)
            )
        self._invalidate()

    def show_banner(self, text: str, duration: float = 3.5) -> None:
        if not self._enabled or os.name != "nt":
            return
        self._ensure_started()
        screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        bw = min(680, max(260, len(text) * 9 + 48))
        bx = max(20, (screen_w - bw) // 2)
        with self._lock:
            now = time.monotonic()
            self._shapes = [s for s in self._shapes if s.expires_at > now and s.kind != "banner"]
            self._shapes.append(OverlayShape("banner", bx, 22, bw, 38, text[:90], now + duration))
        self._invalidate()

    def clear(self) -> None:
        with self._lock:
            self._shapes.clear()
        self._invalidate()

    def stop(self) -> None:
        self._stop_event.set()
        if self._hwnd and os.name == "nt":
            try:
                ctypes.windll.user32.PostMessageW(self._hwnd, 0x0010, 0, 0)  # WM_CLOSE
            except Exception:
                pass

    def _ensure_started(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._window_thread, name="SRASTI-Overlay", daemon=True)
        self._thread.start()

    def _invalidate(self) -> None:
        if self._hwnd and os.name == "nt":
            try:
                ctypes.windll.user32.InvalidateRect(self._hwnd, None, True)
            except Exception:
                pass

    def _window_thread(self) -> None:
        try:
            user32 = ctypes.windll.user32
            gdi32 = ctypes.windll.gdi32
            kernel32 = ctypes.windll.kernel32

            WNDPROC = ctypes.WINFUNCTYPE(
                ctypes.c_ssize_t,
                ctypes.wintypes.HWND,
                ctypes.c_uint,
                ctypes.wintypes.WPARAM,
                ctypes.wintypes.LPARAM,
            )

            class WNDCLASSEX(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_uint),
                    ("style", ctypes.c_uint),
                    ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", ctypes.wintypes.HINSTANCE),
                    ("hIcon", ctypes.wintypes.HICON),
                    ("hCursor", ctypes.wintypes.HANDLE),
                    ("hbrBackground", ctypes.wintypes.HBRUSH),
                    ("lpszMenuName", ctypes.wintypes.LPCWSTR),
                    ("lpszClassName", ctypes.wintypes.LPCWSTR),
                    ("hIconSm", ctypes.wintypes.HICON),
                ]

            class PAINTSTRUCT(ctypes.Structure):
                _fields_ = [
                    ("hdc", ctypes.wintypes.HDC),
                    ("fErase", ctypes.wintypes.BOOL),
                    ("rcPaint", ctypes.wintypes.RECT),
                    ("fRestore", ctypes.wintypes.BOOL),
                    ("fIncUpdate", ctypes.wintypes.BOOL),
                    ("rgbReserved", ctypes.c_byte * 32),
                ]

            bg_brush = gdi32.CreateSolidBrush(self.TRANSPARENT_KEY)
            cyan_pen = gdi32.CreatePen(0, 3, 0x00FFE500)  # BGR for #00e5ff
            blue_pen = gdi32.CreatePen(0, 2, 0x00FF7929)  # BGR for #2979ff
            banner_brush = gdi32.CreateSolidBrush(0x00241408)  # Dark navy BGR
            null_brush = gdi32.GetStockObject(5)  # HOLLOW_BRUSH

            def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
                if msg == 0x000F:  # WM_PAINT
                    ps = PAINTSTRUCT()
                    hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
                    try:
                        now = time.monotonic()
                        with self._lock:
                            self._shapes = [s for s in self._shapes if s.expires_at > now]
                            shapes = list(self._shapes)

                        gdi32.SetBkMode(hdc, 1)  # TRANSPARENT
                        gdi32.SetTextColor(hdc, 0x00FFE500)

                        for sh in shapes:
                            if sh.kind == "box":
                                gdi32.SelectObject(hdc, cyan_pen)
                                gdi32.SelectObject(hdc, null_brush)
                                gdi32.Rectangle(hdc, sh.x, sh.y, sh.x + sh.w, sh.y + sh.h)
                                if sh.label:
                                    rect = ctypes.wintypes.RECT(sh.x, max(4, sh.y - 24), sh.x + max(sh.w, 240), sh.y - 2)
                                    gdi32.FillRect(hdc, ctypes.byref(rect), banner_brush)
                                    user32.DrawTextW(hdc, sh.label, -1, ctypes.byref(rect), 0x24)
                            elif sh.kind == "reticle":
                                gdi32.SelectObject(hdc, cyan_pen)
                                gdi32.SelectObject(hdc, null_brush)
                                r = sh.w // 2
                                gdi32.Ellipse(hdc, sh.x - r, sh.y - r, sh.x + r, sh.y + r)
                                gdi32.SelectObject(hdc, blue_pen)
                                gdi32.Ellipse(hdc, sh.x - 8, sh.y - 8, sh.x + 8, sh.y + 8)
                            elif sh.kind == "banner":
                                gdi32.SelectObject(hdc, cyan_pen)
                                gdi32.SelectObject(hdc, banner_brush)
                                gdi32.Rectangle(hdc, sh.x, sh.y, sh.x + sh.w, sh.y + sh.h)
                                rect = ctypes.wintypes.RECT(sh.x + 12, sh.y + 4, sh.x + sh.w - 12, sh.y + sh.h - 4)
                                user32.DrawTextW(hdc, sh.label, -1, ctypes.byref(rect), 0x25)
                    finally:
                        user32.EndPaint(hwnd, ctypes.byref(ps))
                    return 0
                if msg == 0x0113:  # WM_TIMER
                    user32.InvalidateRect(hwnd, None, True)
                    return 0
                if msg == 0x0002:  # WM_DESTROY
                    user32.PostQuitMessage(0)
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            proc_ref = WNDPROC(wnd_proc)
            hinst = kernel32.GetModuleHandleW(None)
            cls_name = f"SRASTI_SkydiveOverlay_{id(self)}"
            wc = WNDCLASSEX()
            wc.cbSize = ctypes.sizeof(WNDCLASSEX)
            wc.lpfnWndProc = proc_ref
            wc.hInstance = hinst
            wc.hbrBackground = bg_brush
            wc.lpszClassName = cls_name
            user32.RegisterClassExW(ctypes.byref(wc))

            sw = user32.GetSystemMetrics(0)
            sh = user32.GetSystemMetrics(1)
            ex_style = 0x08000000 | 0x00080000 | 0x00000020 | 0x00000008 | 0x00000080
            # WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
            hwnd = user32.CreateWindowExW(
                ex_style,
                cls_name,
                "SRASTI Overlay",
                0x80000000 | 0x10000000,  # WS_POPUP | WS_VISIBLE
                0,
                0,
                sw,
                sh,
                None,
                None,
                hinst,
                None,
            )
            self._hwnd = hwnd
            if not hwnd:
                return
            user32.SetLayeredWindowAttributes(hwnd, self.TRANSPARENT_KEY, 0, 0x00000001)  # LWA_COLORKEY
            user32.SetTimer(hwnd, 1, 250, None)

            msg = ctypes.wintypes.MSG()
            while not self._stop_event.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            pass
