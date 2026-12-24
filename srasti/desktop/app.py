"""SRASTI Desktop Runner: pywebview (Edge WebView2) + pystray + global Push-to-Talk hotkey."""

from __future__ import annotations

import socket
import threading
import time
import webbrowser
from typing import Any

import httpx
from PIL import Image, ImageDraw
import pystray
import uvicorn
import webview

from srasti.config import ASSETS_DIR
from srasti.server import SrastiRuntime, create_app


def _find_free_port(preferred: int = 8795) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _create_tray_icon_image() -> Image.Image:
    png_path = ASSETS_DIR / "srasti.png"
    if png_path.exists():
        try:
            return Image.open(png_path).convert("RGBA")
        except Exception:
            pass
    img = Image.new("RGBA", (64, 64), (3, 7, 14, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((6, 6, 58, 58), outline=(0, 229, 255, 255), width=4)
    draw.ellipse((16, 16, 48, 48), outline=(41, 121, 255, 255), width=3)
    draw.ellipse((24, 24, 40, 40), fill=(0, 229, 255, 255))
    return img


class SrastiDesktopApp:
    """Coordinates FastAPI server, Edge WebView2 window, tray icon, and global hotkeys."""

    def __init__(self, tray_only: bool = False, port: int | None = None) -> None:
        self.tray_only = tray_only
        self.runtime = SrastiRuntime(enable_voice=True)
        self.runtime.on_show_window = self.show_window
        pref_port = port or int(self.runtime.memory.get_settings().get("server_port", 8795))
        self.port = _find_free_port(pref_port)
        self.runtime.server_port = self.port
        self.app = create_app(self.runtime)
        self.window: webview.Window | None = None
        self.tray: pystray.Icon | None = None
        self._quitting = False
        self._ptt_toggled = False
        self._server: uvicorn.Server | None = None

    def show_window(self) -> None:
        if self.window:
            try:
                self.window.show()
                self.window.restore()
            except Exception:
                pass

    def _start_server(self) -> None:
        mobile_on = bool(self.runtime.memory.get_settings().get("mobile_access_enabled", True))
        bind_host = "0.0.0.0" if mobile_on else "127.0.0.1"
        config = uvicorn.Config(
            self.app,
            host=bind_host,
            port=self.port,
            log_level="warning",
        )
        self._server = uvicorn.Server(config)
        t = threading.Thread(target=self._server.run, name="SRASTI-API", daemon=True)
        t.start()

        # Wait until FastAPI HTTP server is actually responding 200 OK
        for _ in range(80):
            try:
                r = httpx.get(f"http://127.0.0.1:{self.port}/api/health", timeout=0.5)
                if r.status_code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.1)

    def _start_hotkeys(self) -> None:
        try:
            from pynput import keyboard

            def _toggle_ptt() -> None:
                if not self._ptt_toggled:
                    self._ptt_toggled = True
                    self.runtime.voice.start_ptt()
                    self.runtime.notify_desktop("SRASTI Voice", "Push-to-Talk listening... Press Ctrl+Shift+Space again to send.")
                else:
                    self._ptt_toggled = False
                    self.runtime.voice.stop_ptt()

            hotkeys = keyboard.GlobalHotKeys({"<ctrl>+<shift>+<space>": _toggle_ptt})
            hotkeys.daemon = True
            hotkeys.start()
        except Exception:
            pass

    def _start_tray(self) -> None:
        def on_open(icon: Any, item: Any) -> None:
            if self.window:
                self.window.show()
                self.window.restore()

        def on_toggle_pause(icon: Any, item: Any) -> None:
            paused = not self.runtime.voice.is_paused()
            self.runtime.voice.set_paused(paused)
            self.runtime.broadcast("mic_paused", {"paused": paused})

        def on_toggle_privacy(icon: Any, item: Any) -> None:
            cur = bool(self.runtime.memory.get_settings().get("privacy_mode", False))
            saved = self.runtime.memory.update_settings({"privacy_mode": not cur})
            self.runtime.broadcast("settings_updated", saved)

        def on_toggle_pet(icon: Any, item: Any) -> None:
            cur = bool(self.runtime.memory.get_settings().get("mini_pet_enabled", True))
            nxt = not cur
            saved = self.runtime.memory.update_settings({"mini_pet_enabled": nxt})
            if nxt:
                self.runtime.mini_pet.show()
            else:
                self.runtime.mini_pet.hide()
            self.runtime.broadcast("settings_updated", saved)

        def on_quit(icon: Any, item: Any) -> None:
            self.quit()

        def on_open_browser(icon: Any, item: Any) -> None:
            webbrowser.open(f"http://127.0.0.1:{self.port}/")

        menu = pystray.Menu(
            pystray.MenuItem("Open SRASTI HUD", on_open, default=True),
            pystray.MenuItem("Open HUD in Browser", on_open_browser),
            pystray.MenuItem(
                "Mini Desktop Character (200px)",
                on_toggle_pet,
                checked=lambda item: bool(self.runtime.memory.get_settings().get("mini_pet_enabled", True)),
            ),
            pystray.MenuItem(
                "Pause / Resume Listening",
                on_toggle_pause,
                checked=lambda item: self.runtime.voice.is_paused(),
            ),
            pystray.MenuItem(
                "Privacy Mode",
                on_toggle_privacy,
                checked=lambda item: bool(self.runtime.memory.get_settings().get("privacy_mode", False)),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit SRASTI", on_quit),
        )
        self.tray = pystray.Icon("SRASTI", _create_tray_icon_image(), "SRASTI AI Agent", menu)
        threading.Thread(target=self.tray.run, name="SRASTI-Tray", daemon=True).start()

    def _on_window_closing(self) -> bool:
        if self._quitting:
            return True
        minimize = bool(self.runtime.memory.get_settings().get("minimize_to_tray", True))
        if minimize and self.window:
            self.window.hide()
            self.runtime.notify_desktop(
                "SRASTI Running in Background",
                "Minimized to system tray. Use Ctrl+Shift+Space for Push-to-Talk or click tray icon.",
            )
            return False
        self.quit()
        return True

    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self.runtime.shutdown()
        if self._server:
            self._server.should_exit = True
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        if self.window:
            try:
                self.window.destroy()
            except Exception:
                pass

    def run(self) -> None:
        self._start_server()
        self._start_tray()
        self._start_hotkeys()

        url = f"http://127.0.0.1:{self.port}/"
        cache_dir = self.runtime.data_dir / "webview_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)

        self.window = webview.create_window(
            "SRASTI — Personal AI Desktop Agent",
            url,
            width=1360,
            height=840,
            min_size=(1060, 680),
            background_color="#03070e",
            hidden=self.tray_only,
        )
        self.window.events.closing += self._on_window_closing
        webview.start(
            gui="edgechromium",
            private_mode=False,
            storage_path=str(cache_dir),
        )
