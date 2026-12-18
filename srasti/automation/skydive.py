"""SRASTI Skydive — Real-time screen vision, OCR UI targeting, and fast GUI execution."""

from __future__ import annotations

import base64
import io
import threading
from pathlib import Path
from typing import Any

import mss
import pyautogui
from PIL import Image

from srasti.automation.overlay import SkydiveOverlay
from srasti.memory.store import MemoryStore


pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.04


class SkydiveController:
    """Provides real-time screen perception, OCR bounding-box targeting, and visual GUI actions."""

    def __init__(self, data_dir: Path, memory: MemoryStore, overlay: SkydiveOverlay) -> None:
        self.data_dir = Path(data_dir)
        self.memory = memory
        self.overlay = overlay
        self._ocr_engine: Any = None
        self._ocr_lock = threading.Lock()
        self._last_screenshot_b64: str | None = None

    def warm_ocr_async(self) -> None:
        """Pre-load RapidOCR ONNX models in background so screen clicks/OCR respond immediately."""
        threading.Thread(target=self._get_ocr, name="SRASTI-WarmOCR", daemon=True).start()

    def capture_screen_frame(self, max_width: int = 1280) -> dict[str, Any]:
        """Capture current desktop frame as resized JPEG/PNG bytes for vision & HUD preview."""
        try:
            with mss.MSS() as sct:
                mon = sct.monitors[1]
                shot = sct.grab(mon)
                img = Image.frombytes("RGB", shot.size, shot.rgb)
                orig_w, orig_h = img.size
        except Exception as exc:
            try:
                from PIL import ImageGrab

                img = ImageGrab.grab()
                orig_w, orig_h = img.size
            except Exception as grab_exc:
                return {"ok": False, "error": f"Screen capture unavailable ({exc}; {grab_exc})"}

        if orig_w > max_width:
            ratio = max_width / float(orig_w)
            resized = img.resize((max_width, max(1, int(orig_h * ratio))), Image.Resampling.LANCZOS)
        else:
            resized = img

        buf = io.BytesIO()
        resized.save(buf, format="JPEG", quality=78)
        raw_bytes = buf.getvalue()
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        self._last_screenshot_b64 = b64
        return {
            "ok": True,
            "width": orig_w,
            "height": orig_h,
            "scaled_width": resized.width,
            "scaled_height": resized.height,
            "jpeg_bytes": raw_bytes,
            "base64": b64,
        }

    def _get_ocr(self) -> Any:
        with self._ocr_lock:
            if self._ocr_engine is None:
                from rapidocr_onnxruntime import RapidOCR

                self._ocr_engine = RapidOCR()
            return self._ocr_engine

    def scan_screen_elements(self) -> dict[str, Any]:
        """Run OCR with bounding boxes on the live desktop so UI text can be located & clicked."""
        try:
            with mss.MSS() as sct:
                mon = sct.monitors[1]
                shot = sct.grab(mon)
                img = Image.frombytes("RGB", shot.size, shot.rgb)
        except Exception as exc:
            try:
                from PIL import ImageGrab

                img = ImageGrab.grab()
            except Exception as grab_exc:
                return {"ok": False, "error": f"Screen capture unavailable ({exc}; {grab_exc})", "elements": []}

        import numpy as np

        ocr = self._get_ocr()
        result, _ = ocr(np.array(img))
        elements: list[dict[str, Any]] = []
        for item in result or []:
            if len(item) < 2:
                continue
            box, text = item[0], str(item[1]).strip()
            score = float(item[2]) if len(item) > 2 else 1.0
            if not text:
                continue
            xs = [int(pt[0]) for pt in box]
            ys = [int(pt[1]) for pt in box]
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            elements.append(
                {
                    "text": text,
                    "confidence": round(score, 2),
                    "x": x0,
                    "y": y0,
                    "w": max(1, x1 - x0),
                    "h": max(1, y1 - y0),
                    "cx": (x0 + x1) // 2,
                    "cy": (y0 + y1) // 2,
                }
            )
        return {"ok": True, "count": len(elements), "elements": elements}

    def find_text_on_screen(self, query: str) -> dict[str, Any]:
        clean = query.strip().lower()
        if not clean:
            return {"ok": False, "error": "Empty query."}
        scan = self.scan_screen_elements()
        if not scan.get("ok"):
            return scan
        matches = [el for el in scan["elements"] if clean in el["text"].lower()]
        matches.sort(key=lambda e: (e["text"].lower() != clean, len(e["text"])))
        return {"ok": True, "query": query, "matches": matches}

    def highlight_text_on_screen(self, query: str, label: str = "", duration: float = 4.0) -> dict[str, Any]:
        found = self.find_text_on_screen(query)
        if not found.get("ok"):
            return found
        matches = found.get("matches") or []
        if not matches:
            return {"ok": False, "error": f"Could not see '{query}' on screen."}
        top = matches[0]
        self.overlay.highlight_box(top["x"], top["y"], top["w"], top["h"], label or top["text"], duration=duration)
        self.memory.log_activity("skydive", "highlight_element", f"Highlighted '{top['text']}' at ({top['cx']},{top['cy']})")
        return {"ok": True, "element": top}

    def click_at(self, x: int, y: int, button: str = "left", clicks: int = 1, label: str = "") -> dict[str, Any]:
        ix, iy = int(x), int(y)
        self.overlay.show_click_marker(ix, iy, label=label)
        pyautogui.moveTo(ix, iy, duration=0.12)
        pyautogui.click(x=ix, y=iy, clicks=int(clicks), button=button)
        self.memory.log_activity("skydive", "click_at", f"{button}x{clicks} at ({ix},{iy})")
        return {"ok": True, "x": ix, "y": iy, "button": button, "clicks": clicks}

    def click_text_on_screen(self, query: str, button: str = "left", clicks: int = 1) -> dict[str, Any]:
        found = self.find_text_on_screen(query)
        if not found.get("ok"):
            return found
        matches = found.get("matches") or []
        if not matches:
            return {"ok": False, "error": f"Text '{query}' not visible on screen."}
        target = matches[0]
        self.overlay.highlight_box(target["x"], target["y"], target["w"], target["h"], f"Click: {target['text']}", duration=1.5)
        self.click_at(target["cx"], target["cy"], button=button, clicks=clicks, label=target["text"])
        return {"ok": True, "clicked": target}

    def scroll_screen(self, direction: str = "down", amount: int = 450, x: int | None = None, y: int | None = None) -> dict[str, Any]:
        d = direction.strip().lower()
        clicks = abs(int(amount))
        if x is not None and y is not None:
            pyautogui.moveTo(int(x), int(y), duration=0.08)
        if d in ("up", "u"):
            pyautogui.scroll(clicks)
        elif d in ("down", "d"):
            pyautogui.scroll(-clicks)
        elif d in ("left", "l"):
            pyautogui.hscroll(-clicks)
        elif d in ("right", "r"):
            pyautogui.hscroll(clicks)
        else:
            return {"ok": False, "error": f"Unknown scroll direction: {direction}"}
        self.memory.log_activity("skydive", "scroll_screen", f"{d} {clicks}")
        return {"ok": True, "direction": d, "amount": clicks}

    def drag_mouse(self, start_x: int, start_y: int, end_x: int, end_y: int, duration: float = 0.25) -> dict[str, Any]:
        self.overlay.show_click_marker(int(start_x), int(start_y), "Drag start")
        pyautogui.moveTo(int(start_x), int(start_y), duration=0.1)
        pyautogui.dragTo(int(end_x), int(end_y), duration=float(duration), button="left")
        self.overlay.show_click_marker(int(end_x), int(end_y), "Drop")
        self.memory.log_activity("skydive", "drag_mouse", f"({start_x},{start_y}) -> ({end_x},{end_y})")
        return {"ok": True, "from": [start_x, start_y], "to": [end_x, end_y]}
