"""Real Windows desktop control, file management, OCR, volume, brightness, and media."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

import mss
import psutil
from PIL import Image
from pypdf import PdfReader

from srasti.memory.store import MemoryStore


APP_ALIASES: dict[str, list[str]] = {
    "chrome": ["chrome.exe", "chrome"],
    "google chrome": ["chrome.exe", "chrome"],
    "edge": ["msedge.exe", "msedge"],
    "microsoft edge": ["msedge.exe", "msedge"],
    "firefox": ["firefox.exe", "firefox"],
    "vscode": ["code.exe", "code"],
    "vs code": ["code.exe", "code"],
    "visual studio code": ["code.exe", "code"],
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
    "files": ["explorer.exe"],
    "cmd": ["cmd.exe"],
    "command prompt": ["cmd.exe"],
    "terminal": ["wt.exe", "powershell.exe"],
    "powershell": ["powershell.exe"],
    "paint": ["mspaint.exe"],
    "task manager": ["taskmgr.exe"],
    "settings": ["ms-settings:"],
    "whatsapp": ["whatsapp:"],
    "instagram": ["instagram:"],
    "spotify": ["spotify.exe", "spotify:"],
    "vlc": ["vlc.exe"],
    "word": ["winword.exe"],
    "excel": ["excel.exe"],
    "powerpoint": ["powerpnt.exe"],
}

WEBSITE_SHORTCUTS: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "calendar": "https://calendar.google.com",
    "google calendar": "https://calendar.google.com",
    "instagram": "https://www.instagram.com",
    "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com",
    "telegram": "https://web.telegram.org",
    "github": "https://github.com",
    "chatgpt": "https://chatgpt.com",
}

FILE_TYPE_CATEGORIES: dict[str, set[str]] = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico", ".heic"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt", ".ppt", ".pptx", ".xls", ".xlsx", ".csv"},
    "Videos": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    "Installers": {".exe", ".msi", ".msix", ".bat"},
    "Code": {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".yaml", ".yml", ".sql", ".cpp", ".java"},
}


class WindowsController:
    """Executes real Windows system, file, media, screenshot, and OCR operations."""

    def __init__(self, data_dir: Path, memory: MemoryStore) -> None:
        self.data_dir = Path(data_dir)
        self.screenshots_dir = self.data_dir / "screenshots"
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.memory = memory
        self._ocr_engine: Any = None
        self._shortcut_cache: dict[str, Path] | None = None
        self._store_apps_cache: dict[str, str] | None = None
        self._cached_brightness: int | None = None
        self._brightness_ts: float = 0.0

    def warm_caches_async(self) -> None:
        """Pre-populate Start Menu shortcuts, Store apps, and brightness in the background."""
        import threading

        def _warm() -> None:
            try:
                self._scan_start_menu()
                self._scan_store_apps()
                br = self.get_brightness().get("brightness")
                if br is not None:
                    import time

                    self._cached_brightness = br
                    self._brightness_ts = time.monotonic()
            except Exception:
                pass

        threading.Thread(target=_warm, name="SRASTI-WarmCaches", daemon=True).start()

    # ── System Telemetry ─────────────────────────────────────────────────────
    def get_system_info(self) -> dict[str, Any]:
        import time

        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        battery = psutil.sensors_battery()
        active_window = self.get_active_window_title()
        vol_info = self.get_volume()
        now = time.monotonic()
        if self._cached_brightness is None or (now - self._brightness_ts) > 60.0:
            br = self.get_brightness().get("brightness")
            if br is not None:
                self._cached_brightness = br
            self._brightness_ts = now
        return {
            "cpu_percent": psutil.cpu_percent(interval=0.0),
            "memory_percent": vm.percent,
            "memory_used_gb": round(vm.used / (1024**3), 2),
            "memory_total_gb": round(vm.total / (1024**3), 2),
            "disk_percent": disk.percent,
            "disk_free_gb": round(disk.free / (1024**3), 2),
            "battery_percent": round(battery.percent) if battery else None,
            "power_plugged": battery.power_plugged if battery else None,
            "active_window": active_window,
            "volume": vol_info.get("volume"),
            "muted": vol_info.get("muted"),
            "brightness": self._cached_brightness,
        }

    def get_active_window_title(self) -> str:
        if os.name != "nt":
            return ""
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return ""
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            return buf.value.strip()
        except Exception:
            return ""

    def list_running_apps(self, limit: int = 20) -> list[dict[str, Any]]:
        seen: dict[str, dict[str, Any]] = {}
        for proc in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                name = proc.info["name"] or ""
                if not name:
                    continue
                mem_mb = round((proc.info["memory_info"].rss if proc.info["memory_info"] else 0) / (1024**2), 1)
                if name not in seen:
                    seen[name] = {"name": name, "pid": proc.info["pid"], "memory_mb": mem_mb, "count": 1}
                else:
                    seen[name]["memory_mb"] = round(seen[name]["memory_mb"] + mem_mb, 1)
                    seen[name]["count"] += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        items = sorted(seen.values(), key=lambda x: x["memory_mb"], reverse=True)
        return items[:limit]

    # ── Application Launching & Closing ──────────────────────────────────────
    def _scan_start_menu(self) -> dict[str, Path]:
        if self._shortcut_cache is not None:
            return self._shortcut_cache
        shortcuts: dict[str, Path] = {}
        roots = [
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
            Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
        ]
        for root in roots:
            if not root.exists():
                continue
            for lnk in root.rglob("*.lnk"):
                shortcuts[lnk.stem.lower()] = lnk
        self._shortcut_cache = shortcuts
        return shortcuts

    def _uri_scheme_exists(self, scheme_with_colon: str) -> bool:
        if os.name != "nt":
            return False
        scheme = scheme_with_colon.rstrip(":")
        try:
            import winreg

            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_CLASSES_ROOT):
                try:
                    with winreg.OpenKey(root, rf"Software\Classes\{scheme}" if root == winreg.HKEY_CURRENT_USER else scheme):
                        return True
                except FileNotFoundError:
                    continue
        except Exception:
            pass
        return False

    def _scan_store_apps(self) -> dict[str, str]:
        if self._store_apps_cache is not None:
            return self._store_apps_cache
        apps: dict[str, str] = {}
        if os.name != "nt":
            self._store_apps_cache = apps
            return apps
        try:
            import json

            res = self._run_hidden_powershell(
                "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress",
                timeout=6,
            )
            if res.returncode == 0 and res.stdout.strip():
                raw = json.loads(res.stdout.strip())
                items = raw if isinstance(raw, list) else [raw]
                for item in items:
                    name = str(item.get("Name") or "").strip().lower()
                    app_id = str(item.get("AppID") or "").strip()
                    if name and app_id:
                        apps[name] = app_id
        except Exception:
            pass
        self._store_apps_cache = apps
        return apps

    def _resolve_executable(self, candidate: str) -> str | None:
        if candidate.endswith(":"):
            return candidate if self._uri_scheme_exists(candidate) else None
        found = shutil.which(candidate)
        if found:
            return found
        common_paths = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Mozilla Firefox/firefox.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Microsoft VS Code/Code.exe",
        ]
        for path in common_paths:
            if path.exists() and path.name.lower() == candidate.lower():
                return str(path)
        return None

    def open_application(self, app_name: str) -> dict[str, Any]:
        clean = app_name.strip().lower()
        if not clean:
            return {"ok": False, "error": "Application name is empty."}

        # Check explicit alias table
        candidates = APP_ALIASES.get(clean, [clean if clean.endswith(".exe") else f"{clean}.exe", clean])
        for cand in candidates:
            resolved = self._resolve_executable(cand)
            if resolved:
                try:
                    if resolved.endswith(":"):
                        os.startfile(resolved)  # type: ignore[attr-defined]
                    else:
                        subprocess.Popen([resolved], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    self.memory.record_app_usage(clean)
                    self.memory.log_activity("automation", "open_application", f"Opened {clean} ({resolved})")
                    return {"ok": True, "app": clean, "target": resolved}
                except Exception as exc:
                    return {"ok": False, "error": str(exc)}

        # Check Start Menu shortcuts
        shortcuts = self._scan_start_menu()
        for title, path in shortcuts.items():
            if clean == title or clean in title:
                try:
                    os.startfile(str(path))  # type: ignore[attr-defined]
                    self.memory.record_app_usage(title)
                    self.memory.log_activity("automation", "open_application", f"Opened shortcut {path.name}")
                    return {"ok": True, "app": title, "target": str(path)}
                except Exception as exc:
                    return {"ok": False, "error": str(exc)}

        # Check installed Windows Store / UWP apps (shell:AppsFolder)
        store_apps = self._scan_store_apps()
        for title, app_id in store_apps.items():
            if clean == title or clean in title:
                try:
                    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
                    self.memory.record_app_usage(title)
                    self.memory.log_activity("automation", "open_application", f"Opened Store app {title} ({app_id})")
                    return {"ok": True, "app": title, "target": f"shell:AppsFolder\\{app_id}"}
                except Exception as exc:
                    return {"ok": False, "error": str(exc)}

        # Standalone Windows App-mode window for Instagram/Telegram/WhatsApp if Store app isn't installed
        if clean in WEBSITE_SHORTCUTS:
            url = WEBSITE_SHORTCUTS[clean]
            for browser in ("msedge.exe", "chrome.exe"):
                bpath = self._resolve_executable(browser)
                if bpath:
                    subprocess.Popen([bpath, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    self.memory.record_app_usage(clean)
                    self.memory.log_activity("automation", "open_application", f"Opened {clean} in standalone app window")
                    return {
                        "ok": True,
                        "app": clean,
                        "target": f"{browser} --app={url}",
                        "note": f"{clean.title()} ka Windows Store app installed nahi tha, isliye standalone desktop app window mein khol diya hai.",
                    }

        # Fallback: if user said "open chrome" and chrome is not installed, explain honestly
        return {
            "ok": False,
            "error": f"Could not find '{app_name}' installed on this Windows PC.",
        }

    def _find_and_focus_window(self, keyword: str, timeout: float = 0.0) -> int | None:
        """Find a visible top-level window whose title contains `keyword` and bring it to foreground."""
        if os.name != "nt":
            return None
        import time

        user32 = ctypes.windll.user32
        deadline = time.monotonic() + max(0.0, timeout)
        kw = keyword.lower()

        while True:
            matched: list[int] = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def _enum_cb(hwnd: int, _lparam: int) -> bool:
                if user32.IsWindowVisible(hwnd):
                    ln = user32.GetWindowTextLengthW(hwnd)
                    if ln > 0:
                        buf = ctypes.create_unicode_buffer(ln + 1)
                        user32.GetWindowTextW(hwnd, buf, ln + 1)
                        if kw in buf.value.lower():
                            matched.append(hwnd)
                return True

            user32.EnumWindows(_enum_cb, 0)
            if matched:
                hwnd = matched[0]
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                user32.SetForegroundWindow(hwnd)
                return hwnd
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.1)

    def _close_browser_tab_by_title(self, keyword: str) -> bool:
        """Find a visible browser/app window whose title contains `keyword`, focus it, and press Ctrl+W."""
        if not self._find_and_focus_window(keyword):
            return False
        import time
        import pyautogui

        time.sleep(0.15)
        pyautogui.hotkey("ctrl", "w")
        return True

    def close_application(self, app_name: str) -> dict[str, Any]:
        clean = app_name.strip().lower()
        clean = clean.replace("the ", "").strip()

        # Closing a web app/tab like YouTube, Instagram, Gmail, WhatsApp Web
        if clean in WEBSITE_SHORTCUTS or clean in {"youtube", "tab", "this tab"}:
            if clean in {"tab", "this tab"}:
                import pyautogui

                pyautogui.hotkey("ctrl", "w")
                self.memory.log_activity("automation", "close_tab", f"Closed active tab ({clean})")
                return {"ok": True, "app": clean, "mode": "active_tab"}
            closed_tab = self._close_browser_tab_by_title(clean)
            if clean == "youtube":
                # Also ensure media playback stops if needed
                try:
                    self.media_control("stop")
                except Exception:
                    pass
            if closed_tab:
                self.memory.log_activity("automation", "close_tab", f"Closed browser tab matching '{clean}'")
                return {"ok": True, "app": clean, "mode": "browser_tab"}

        protected_procs = {"explorer.exe", "svchost.exe", "csrss.exe", "winlogon.exe", "lsass.exe", "dwm.exe"}
        targets = set(APP_ALIASES.get(clean, [clean, f"{clean}.exe"])) - protected_procs
        terminated = 0
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = (proc.info["name"] or "").lower()
                if pname in protected_procs:
                    continue
                if pname in targets or pname.removesuffix(".exe") == clean:
                    proc.terminate()
                    terminated += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if terminated == 0:
            return {"ok": False, "error": f"No running app or tab matched '{app_name}'."}
        self.memory.log_activity("automation", "close_application", f"Closed {terminated} process(es) for {clean}")
        return {"ok": True, "app": clean, "terminated_count": terminated}

    # ── Websites ─────────────────────────────────────────────────────────────
    def open_website(self, site_or_url: str) -> dict[str, Any]:
        raw = site_or_url.strip()
        key = raw.lower()
        url = WEBSITE_SHORTCUTS.get(key, raw)
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        webbrowser.open(url)
        self.memory.log_activity("automation", "open_website", f"Opened {url}")
        return {"ok": True, "url": url}

    def play_youtube(self, query: str) -> dict[str, Any]:
        """Resolve the top YouTube video for `query` and open its direct watch URL so it auto-plays."""
        import re
        from urllib.parse import quote_plus
        import httpx

        clean_q = query.strip()
        if not clean_q:
            return {"ok": False, "error": "Please specify a song or video name."}

        search_url = f"https://www.youtube.com/results?search_query={quote_plus(clean_q)}"
        video_id: str | None = None
        try:
            resp = httpx.get(
                "https://www.youtube.com/results",
                params={"search_query": clean_q},
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                    )
                },
                timeout=8.0,
                follow_redirects=True,
            )
            m = re.search(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"', resp.text)
            if not m:
                m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', resp.text)
            if m:
                video_id = m.group(1)
        except Exception:
            video_id = None

        if video_id:
            watch_url = f"https://www.youtube.com/watch?v={video_id}&autoplay=1"
            webbrowser.open(watch_url)
            self.memory.log_activity("automation", "play_youtube", f"Playing '{clean_q}' ({watch_url})")
            return {"ok": True, "query": clean_q, "video_id": video_id, "url": watch_url, "mode": "direct_watch"}

        webbrowser.open(search_url)
        self.memory.log_activity("automation", "play_youtube", f"Fallback search '{clean_q}'")
        return {"ok": True, "query": clean_q, "url": search_url, "mode": "search_fallback"}

    # ── Volume & Brightness ──────────────────────────────────────────────────
    def _get_volume_endpoint(self) -> Any:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        devices = AudioUtilities.GetSpeakers()
        return devices.EndpointVolume

    def get_volume(self) -> dict[str, Any]:
        if os.name != "nt":
            return {"ok": False, "error": "Windows only"}
        try:
            ep = self._get_volume_endpoint()
            level = round(ep.GetMasterVolumeLevelScalar() * 100)
            muted = bool(ep.GetMute())
            return {"ok": True, "volume": level, "muted": muted}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_volume(self, level: int | None = None, mute: bool | None = None, delta: int | None = None) -> dict[str, Any]:
        if os.name != "nt":
            return {"ok": False, "error": "Windows only"}
        try:
            ep = self._get_volume_endpoint()
            if delta is not None:
                cur = round(ep.GetMasterVolumeLevelScalar() * 100)
                level = max(0, min(100, cur + delta))
            if level is not None:
                clamped = max(0, min(100, int(level)))
                ep.SetMasterVolumeLevelScalar(clamped / 100.0, None)
            if mute is not None:
                ep.SetMute(int(bool(mute)), None)
            state = self.get_volume()
            self.memory.log_activity("automation", "set_volume", f"Volume={state.get('volume')}% Muted={state.get('muted')}")
            return state
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _run_hidden_powershell(self, command: str, timeout: int = 5) -> subprocess.CompletedProcess[str]:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        startupinfo = None
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
        return subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", command],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=creationflags,
            startupinfo=startupinfo,
        )

    def get_brightness(self) -> dict[str, Any]:
        if os.name != "nt":
            return {"ok": False, "error": "Windows only"}
        try:
            res = self._run_hidden_powershell(
                "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness",
                timeout=4,
            )
            val = res.stdout.strip()
            if val.isdigit():
                return {"ok": True, "brightness": int(val)}
            return {"ok": False, "error": res.stderr.strip() or "Monitor brightness unavailable"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_brightness(self, level: int | None = None, delta: int | None = None) -> dict[str, Any]:
        if os.name != "nt":
            return {"ok": False, "error": "Windows only"}
        try:
            import time

            if delta is not None:
                cur = self.get_brightness().get("brightness", 50)
                level = int(cur) + int(delta)
            clamped = max(0, min(100, int(level if level is not None else 50)))
            cmd = (
                f"$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Select-Object -First 1; "
                f"if ($m) {{ Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={clamped}}} | Out-Null; 'OK' }}"
            )
            res = self._run_hidden_powershell(cmd, timeout=5)
            if "OK" in res.stdout:
                self._cached_brightness = clamped
                self._brightness_ts = time.monotonic()
                self.memory.log_activity("automation", "set_brightness", f"Brightness={clamped}%")
                return {"ok": True, "brightness": clamped}
            return {"ok": False, "error": res.stderr.strip() or "Failed to set brightness"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ── Media Playback ───────────────────────────────────────────────────────
    def media_control(self, action: str) -> dict[str, Any]:
        vk_map = {
            "play": 0xB3,
            "pause": 0xB3,
            "play_pause": 0xB3,
            "toggle": 0xB3,
            "next": 0xB0,
            "previous": 0xB1,
            "prev": 0xB1,
            "stop": 0xB2,
        }
        vk = vk_map.get(action.strip().lower())
        if vk is None:
            return {"ok": False, "error": f"Unknown media action: {action}"}
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        self.memory.log_activity("automation", "media_control", f"Media action: {action}")
        return {"ok": True, "action": action}

    # ── Screenshots & OCR ────────────────────────────────────────────────────
    def take_screenshot(self, region: dict[str, int] | None = None) -> dict[str, Any]:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = self.screenshots_dir / f"screen_{stamp}.png"
        try:
            with mss.MSS() as sct:
                if region:
                    monitor = {
                        "left": int(region["left"]),
                        "top": int(region["top"]),
                        "width": int(region["width"]),
                        "height": int(region["height"]),
                    }
                else:
                    monitor = sct.monitors[1]
                shot = sct.grab(monitor)
                img = Image.frombytes("RGB", shot.size, shot.rgb)
                img.save(str(out_path))
            self.memory.log_activity("automation", "take_screenshot", str(out_path))
            return {"ok": True, "path": str(out_path), "filename": out_path.name}
        except Exception as mss_exc:
            try:
                from PIL import ImageGrab

                bbox = (
                    (
                        int(region["left"]),
                        int(region["top"]),
                        int(region["left"]) + int(region["width"]),
                        int(region["top"]) + int(region["height"]),
                    )
                    if region
                    else None
                )
                img = ImageGrab.grab(bbox=bbox)
                img.save(str(out_path))
                self.memory.log_activity("automation", "take_screenshot", str(out_path))
                return {"ok": True, "path": str(out_path), "filename": out_path.name}
            except Exception as grab_exc:
                return {
                    "ok": False,
                    "error": f"Screen capture unavailable in current session ({mss_exc}; {grab_exc})",
                }

    def read_image_ocr(self, image_path: str) -> dict[str, Any]:
        target = self._resolve_user_path(image_path)
        if not target.exists():
            return {"ok": False, "error": f"Image not found: {target}"}
        try:
            if self._ocr_engine is None:
                from rapidocr_onnxruntime import RapidOCR

                self._ocr_engine = RapidOCR()
            result, _ = self._ocr_engine(str(target))
            lines = [item[1] for item in (result or []) if len(item) >= 2]
            text = "\n".join(lines).strip()
            self.memory.log_activity("automation", "read_image_ocr", f"Extracted {len(lines)} lines")
            return {
                "ok": True,
                "image_path": str(target),
                "line_count": len(lines),
                "text": text,
            }
        except Exception as exc:
            return {"ok": False, "image_path": str(target), "error": str(exc)}

    def read_screen_ocr(self, region: dict[str, int] | None = None) -> dict[str, Any]:
        shot = self.take_screenshot(region=region)
        if not shot.get("ok"):
            return shot
        res = self.read_image_ocr(shot["path"])
        res["screenshot_path"] = shot["path"]
        return res

    # ── Typing ───────────────────────────────────────────────────────────────
    def type_text(self, text: str, press_enter: bool = False) -> dict[str, Any]:
        import pyautogui

        pyautogui.write(text, interval=0.01)
        if press_enter:
            pyautogui.press("enter")
        self.memory.log_activity("automation", "type_text", f"Typed {len(text)} chars", sensitive=True)
        return {"ok": True, "typed_chars": len(text)}

    # ── File Management & Downloads Organizer ────────────────────────────────
    def _resolve_user_path(self, raw_path: str) -> Path:
        expanded = os.path.expandvars(os.path.expanduser(raw_path.strip()))
        special = {
            "desktop": Path.home() / "Desktop",
            "downloads": Path.home() / "Downloads",
            "documents": Path.home() / "Documents",
            "pictures": Path.home() / "Pictures",
            "music": Path.home() / "Music",
            "videos": Path.home() / "Videos",
            "home": Path.home(),
        }
        low = expanded.lower()
        if low in special:
            return special[low]
        p = Path(expanded)
        if not p.is_absolute():
            p = Path.home() / p
        return p.resolve()

    def list_files(self, folder_path: str = "downloads", limit: int = 50) -> dict[str, Any]:
        target = self._resolve_user_path(folder_path)
        if not target.exists() or not target.is_dir():
            return {"ok": False, "error": f"Folder not found: {target}"}
        entries = []
        for entry in os.scandir(target):
            try:
                stat = entry.stat()
                entries.append(
                    {
                        "name": entry.name,
                        "path": entry.path,
                        "is_dir": entry.is_dir(),
                        "size_kb": round(stat.st_size / 1024, 1) if not entry.is_dir() else None,
                    }
                )
            except OSError:
                continue
            if len(entries) >= limit:
                break
        entries.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
        return {"ok": True, "folder": str(target), "entries": entries}

    def search_files(self, query: str, root_folder: str = "home", max_results: int = 25) -> dict[str, Any]:
        root = self._resolve_user_path(root_folder)
        if not root.exists():
            return {"ok": False, "error": f"Root folder not found: {root}"}
        q = query.strip().lower()
        matches: list[dict[str, Any]] = []
        skip_dirs = {"AppData", ".git", "node_modules", ".venv", "__pycache__", "$Recycle.Bin"}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith(".")]
            for name in filenames:
                if q in name.lower():
                    full = Path(dirpath) / name
                    matches.append({"name": name, "path": str(full)})
                    if len(matches) >= max_results:
                        return {"ok": True, "query": query, "matches": matches, "truncated": True}
        return {"ok": True, "query": query, "matches": matches, "truncated": False}

    def create_folder(self, folder_path: str) -> dict[str, Any]:
        target = self._resolve_user_path(folder_path)
        target.mkdir(parents=True, exist_ok=True)
        self.memory.log_activity("automation", "create_folder", str(target))
        return {"ok": True, "path": str(target)}

    def delete_path(self, target_path: str) -> dict[str, Any]:
        target = self._resolve_user_path(target_path)
        if not target.exists():
            return {"ok": False, "error": f"Path does not exist: {target}"}
        # Guard critical OS directories
        protected = {Path("C:/"), Path("C:/Windows"), Path.home()}
        if target in protected:
            return {"ok": False, "error": f"Refusing to delete protected path: {target}"}
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        self.memory.log_activity("automation", "delete_path", str(target), sensitive=True)
        return {"ok": True, "deleted": str(target)}

    def read_document(self, file_path: str, max_chars: int = 8000) -> dict[str, Any]:
        target = self._resolve_user_path(file_path)
        if not target.exists() or not target.is_file():
            return {"ok": False, "error": f"File not found: {target}"}
        ext = target.suffix.lower()
        try:
            if ext == ".pdf":
                reader = PdfReader(str(target))
                pages = [page.extract_text() or "" for page in reader.pages[:25]]
                text = "\n".join(pages).strip()
            else:
                text = target.read_text(encoding="utf-8", errors="replace")
            self.memory.log_activity("automation", "read_document", str(target))
            return {
                "ok": True,
                "path": str(target),
                "chars": len(text),
                "content": text[:max_chars],
                "truncated": len(text) > max_chars,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def organize_downloads(self, target_folder: str = "downloads", dry_run: bool = False) -> dict[str, Any]:
        folder = self._resolve_user_path(target_folder)
        if not folder.exists() or not folder.is_dir():
            return {"ok": False, "error": f"Folder not found: {folder}"}

        plan: list[dict[str, str]] = []
        for entry in os.scandir(folder):
            if not entry.is_file():
                continue
            src = Path(entry.path)
            if src.name.startswith(".") or src.suffix.lower() in {".crdownload", ".part", ".tmp"}:
                continue
            ext = src.suffix.lower()
            category = "Other"
            for cat, exts in FILE_TYPE_CATEGORIES.items():
                if ext in exts:
                    category = cat
                    break
            dest_dir = folder / category
            dest = dest_dir / src.name
            if dest.exists():
                stem = src.stem
                dest = dest_dir / f"{stem}_{datetime.now().strftime('%H%M%S')}{ext}"
            plan.append({"file": src.name, "category": category, "from": str(src), "to": str(dest)})

        if not dry_run:
            for item in plan:
                dest_path = Path(item["to"])
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(item["from"], str(dest_path))
            self.memory.log_activity(
                "automation",
                "organize_downloads",
                f"Organized {len(plan)} files in {folder}",
            )

        summary: dict[str, int] = {}
        for item in plan:
            summary[item["category"]] = summary.get(item["category"], 0) + 1

        return {
            "ok": True,
            "folder": str(folder),
            "dry_run": dry_run,
            "moved_count": len(plan),
            "summary": summary,
            "moves": plan[:40],
        }

    # ── Contacts, Calling & Messaging ────────────────────────────────────────
    def save_contact(self, name: str, phone: str) -> dict[str, Any]:
        clean_name = name.strip()
        digits = "".join(ch for ch in phone if ch.isdigit() or ch == "+").strip()
        if not clean_name or len(digits) < 7:
            return {"ok": False, "error": "Provide a valid contact name and phone number."}
        mem = self.memory.add_memory("contact", clean_name, digits, source="user", pinned=True)
        self.memory.log_activity("contacts", "save_contact", f"{clean_name} -> {digits}")
        return {"ok": True, "contact": mem}

    def find_contact_phone(self, recipient: str) -> str | None:
        raw = recipient.strip()
        raw_digits = "".join(ch for ch in raw if ch.isdigit() or ch == "+")
        if sum(c.isdigit() for c in raw_digits) >= 7 and not any(c.isalpha() for c in raw):
            return raw_digits
        for mem in self.memory.list_memories(category="contact", limit=100):
            if mem["key"].strip().lower() == raw.lower() or raw.lower() in mem["key"].strip().lower():
                digits = "".join(ch for ch in mem["content"] if ch.isdigit() or ch == "+")
                if sum(c.isdigit() for c in digits) >= 7:
                    return digits
        return None

    def _scan_ocr_boxes(self, image_path: str) -> list[dict[str, Any]]:
        """Run RapidOCR and return text items with bounding-box centers."""
        import numpy as np

        if self._ocr_engine is None:
            from rapidocr_onnxruntime import RapidOCR

            self._ocr_engine = RapidOCR()
        img = Image.open(image_path)
        boxes, _ = self._ocr_engine(np.array(img))
        items: list[dict[str, Any]] = []
        for item in boxes or []:
            if len(item) < 2:
                continue
            b, label = item[0], str(item[1]).strip()
            if not label:
                continue
            xs = [int(p[0]) for p in b]
            ys = [int(p[1]) for p in b]
            items.append(
                {
                    "text": label,
                    "cx": (min(xs) + max(xs)) // 2,
                    "cy": (min(ys) + max(ys)) // 2,
                    "w": max(1, max(xs) - min(xs)),
                    "h": max(1, max(ys) - min(ys)),
                }
            )
        return items

    def _open_whatsapp_contact_by_search(self, recipient: str) -> dict[str, Any]:
        """Launch/focus WhatsApp Desktop, search `recipient`, and open the matching chat."""
        import time
        import pyautogui
        import pyperclip

        os.startfile("whatsapp:")  # type: ignore[attr-defined]
        self._find_and_focus_window("whatsapp", timeout=4.0)
        time.sleep(0.25)

        pyautogui.hotkey("ctrl", "f")
        time.sleep(0.12)
        pyautogui.hotkey("ctrl", "a")
        pyautogui.press("backspace")
        pyperclip.copy(recipient)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.65)

        clicked_contact = False
        shot = self.take_screenshot()
        if shot.get("ok"):
            boxes = self._scan_ocr_boxes(shot["path"])
            txt_low = " ".join(b["text"].lower() for b in boxes)
            if "no chats, contacts" in txt_low or "no results" in txt_low:
                return {
                    "ok": False,
                    "error": f"WhatsApp mein '{recipient}' naam ka contact nahi mila.",
                }
            rec_low = recipient.strip().lower()
            for item in boxes:
                if rec_low in item["text"].lower() and item["cy"] > 165 and item["cx"] < 650:
                    pyautogui.click(item["cx"], item["cy"])
                    clicked_contact = True
                    break

        if not clicked_contact:
            pyautogui.press("down")
            time.sleep(0.15)
            pyautogui.press("enter")

        return {"ok": True, "recipient": recipient}

    def open_whatsapp_chat(self, recipient: str) -> dict[str, Any]:
        """Open a specific contact's chat in WhatsApp Desktop."""
        clean = recipient.strip()
        if not clean:
            return {"ok": False, "error": "Please specify whose WhatsApp chat to open."}

        phone = self.find_contact_phone(clean)
        if phone:
            try:
                clean_digits = phone.lstrip("+")
                os.startfile(f"whatsapp://send?phone={clean_digits}")  # type: ignore[attr-defined]
                self.memory.log_activity("messaging", "open_whatsapp_chat", f"Opened chat for {clean} ({phone})")
                return {
                    "ok": True,
                    "mode": "whatsapp_uri_chat",
                    "recipient": clean,
                    "phone": phone,
                    "note": f"WhatsApp par {clean} ki chat khol di hai.",
                }
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        try:
            res = self._open_whatsapp_contact_by_search(clean)
            if not res.get("ok"):
                return res
            self.memory.log_activity("messaging", "open_whatsapp_chat", f"Opened WhatsApp chat for '{clean}'")
            return {
                "ok": True,
                "mode": "whatsapp_chat_opened",
                "recipient": clean,
                "note": f"WhatsApp par {clean} ki chat khol di hai.",
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def send_whatsapp_desktop_message(
        self, recipient: str, message: str, auto_send: bool = True
    ) -> dict[str, Any]:
        from urllib.parse import quote

        phone = self.find_contact_phone(recipient)
        if phone:
            clean_digits = phone.lstrip("+")
            uri = f"whatsapp://send?phone={clean_digits}&text={quote(message)}"
            try:
                os.startfile(uri)  # type: ignore[attr-defined]
                if auto_send:
                    import time
                    import pyautogui

                    time.sleep(1.5)
                    pyautogui.press("enter")
                self.memory.log_activity(
                    "messaging",
                    "whatsapp_desktop_send",
                    f"Opened WhatsApp chat for {recipient} ({phone})",
                    sensitive=True,
                )
                return {
                    "ok": True,
                    "mode": "whatsapp_desktop_uri",
                    "recipient": recipient,
                    "phone": phone,
                    "sent": auto_send,
                }
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        try:
            import time
            import pyautogui
            import pyperclip

            open_res = self._open_whatsapp_contact_by_search(recipient)
            if not open_res.get("ok"):
                return open_res

            time.sleep(0.25)
            pyperclip.copy(message)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.12)
            if auto_send:
                pyautogui.press("enter")

            self.memory.log_activity(
                "messaging",
                "whatsapp_desktop_contact_send",
                f"Searched '{recipient}' and {'sent' if auto_send else 'typed'} message in WhatsApp Desktop",
                sensitive=True,
            )
            return {
                "ok": True,
                "mode": "whatsapp_desktop_contact_send",
                "recipient": recipient,
                "sent": auto_send,
                "note": f"WhatsApp par {recipient} ko message bhej diya hai.",
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def delete_whatsapp_message(
        self, message_query: str = "", recipient: str = "", scope: str = "everyone"
    ) -> dict[str, Any]:
        """Locate a sent message in WhatsApp Desktop via OCR, open its menu, and delete it."""
        import time
        import pyautogui

        try:
            if recipient.strip():
                open_res = self.open_whatsapp_chat(recipient.strip())
                if not open_res.get("ok"):
                    return open_res
                time.sleep(0.4)
            else:
                os.startfile("whatsapp:")  # type: ignore[attr-defined]
                self._find_and_focus_window("whatsapp", timeout=3.5)
                time.sleep(0.3)

            shot = self.take_screenshot()
            if not shot.get("ok"):
                return {"ok": False, "error": shot.get("error", "Screen capture unavailable.")}

            img = Image.open(shot["path"])
            sw, sh = img.size
            boxes = self._scan_ocr_boxes(shot["path"])

            # Chat pane items (ignore left chat sidebar & top/bottom bars)
            chat_boxes = [b for b in boxes if b["cx"] > sw * 0.34 and 110 < b["cy"] < sh - 115]
            q = message_query.strip().lower()
            target = None

            if q and q not in {"last", "last message", "that", "that message", "latest"}:
                matches = [b for b in chat_boxes if q in b["text"].lower()]
                if matches:
                    right_matches = [m for m in matches if m["cx"] > sw * 0.5]
                    pool = right_matches or matches
                    target = max(pool, key=lambda b: b["cy"])
            else:
                sent_boxes = [b for b in chat_boxes if b["cx"] > sw * 0.54]
                if sent_boxes:
                    target = max(sent_boxes, key=lambda b: b["cy"])
                elif chat_boxes:
                    target = max(chat_boxes, key=lambda b: b["cy"])

            if not target:
                return {
                    "ok": False,
                    "error": (
                        f"WhatsApp screen par '{message_query}' message nahi mila."
                        if message_query
                        else "WhatsApp chat mein delete karne ke liye koi sent message screen par nahi mila."
                    ),
                }

            pyautogui.moveTo(target["cx"], target["cy"], duration=0.1)
            pyautogui.rightClick(target["cx"], target["cy"])
            time.sleep(0.35)

            menu_shot = self.take_screenshot()
            if not menu_shot.get("ok"):
                return {"ok": False, "error": "Could not inspect WhatsApp context menu."}
            menu_boxes = self._scan_ocr_boxes(menu_shot["path"])
            del_opt = next((b for b in menu_boxes if b["text"].strip().lower() == "delete"), None)
            if not del_opt:
                del_opt = next((b for b in menu_boxes if "delete" in b["text"].lower()), None)
            if not del_opt:
                pyautogui.press("esc")
                return {"ok": False, "error": "WhatsApp message context menu mein 'Delete' option nahi dikha."}

            pyautogui.click(del_opt["cx"], del_opt["cy"])
            time.sleep(0.35)

            confirm_shot = self.take_screenshot()
            if not confirm_shot.get("ok"):
                return {"ok": False, "error": "Could not inspect WhatsApp delete dialog."}
            dlg_boxes = self._scan_ocr_boxes(confirm_shot["path"])

            want_everyone = scope.strip().lower() != "me"
            btn = None
            clicked_scope = "everyone"
            if want_everyone:
                btn = next((b for b in dlg_boxes if "delete for everyone" in b["text"].lower()), None)
            if not btn:
                btn = next((b for b in dlg_boxes if "delete for me" in b["text"].lower()), None)
                clicked_scope = "me"
            if not btn:
                btn = next((b for b in dlg_boxes if b["text"].strip().lower() == "delete"), None)
                clicked_scope = "delete"

            if not btn:
                pyautogui.press("esc")
                return {"ok": False, "error": "Delete confirmation button WhatsApp dialog mein nahi mila."}

            pyautogui.click(btn["cx"], btn["cy"])
            self.memory.log_activity(
                "messaging",
                "whatsapp_delete_message",
                f"Deleted WhatsApp message '{target['text'][:60]}' ({clicked_scope})",
                sensitive=True,
            )
            return {
                "ok": True,
                "deleted_text": target["text"],
                "scope": clicked_scope,
                "note": f"WhatsApp message '{target['text']}' delete ({clicked_scope}) kar diya hai.",
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def start_call(self, recipient: str, platform: str = "auto") -> dict[str, Any]:
        phone = self.find_contact_phone(recipient)
        pref = platform.strip().lower()

        if pref in ("phone", "dialer", "sim") or (pref == "auto" and phone):
            if not phone:
                return {
                    "ok": False,
                    "needs_phone": True,
                    "error": f"'{recipient}' ka phone number memory mein saved nahi hai. Pehle number save karein ya WhatsApp call bolein.",
                }
            try:
                os.startfile(f"tel:{phone}")  # type: ignore[attr-defined]
                self.memory.log_activity("calling", "tel_uri", f"Initiated call dialer for {recipient} ({phone})", sensitive=True)
                return {"ok": True, "mode": "phone_link_tel", "recipient": recipient, "phone": phone}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        # WhatsApp Desktop call prep
        try:
            if phone:
                clean_digits = phone.lstrip("+")
                os.startfile(f"whatsapp://send?phone={clean_digits}")  # type: ignore[attr-defined]
                self.memory.log_activity("calling", "whatsapp_open_chat", f"Opened WhatsApp for {recipient}", sensitive=True)
                return {
                    "ok": True,
                    "mode": "whatsapp_ready_to_call",
                    "recipient": recipient,
                    "phone": phone,
                    "note": f"WhatsApp par {recipient} ki chat open kar di hai — call icon par click karein.",
                }
            import time
            import pyautogui

            os.startfile("whatsapp:")  # type: ignore[attr-defined]
            time.sleep(1.2)
            pyautogui.hotkey("ctrl", "f")
            time.sleep(0.2)
            pyautogui.write(recipient, interval=0.02)
            self.memory.log_activity("calling", "whatsapp_search_contact", f"Searched {recipient} in WhatsApp", sensitive=True)
            return {
                "ok": True,
                "mode": "whatsapp_search_opened",
                "recipient": recipient,
                "note": f"WhatsApp mein '{recipient}' search kar diya hai — contact select karke call karein.",
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ── Clipboard, File Write/Move, Hotkeys, PowerShell & Power Control ──────
    def get_clipboard_text(self) -> dict[str, Any]:
        try:
            import pyperclip

            txt = pyperclip.paste() or ""
            return {"ok": True, "text": txt[:8000], "chars": len(txt)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_clipboard_text(self, text: str) -> dict[str, Any]:
        try:
            import pyperclip

            pyperclip.copy(text)
            self.memory.log_activity("automation", "set_clipboard", f"Copied {len(text)} chars")
            return {"ok": True, "chars": len(text)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def move_or_rename(self, source_path: str, dest_path: str) -> dict[str, Any]:
        src = self._resolve_user_path(source_path)
        dst = self._resolve_user_path(dest_path)
        if not src.exists():
            return {"ok": False, "error": f"Source not found: {src}"}
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        self.memory.log_activity("automation", "move_or_rename", f"{src} -> {dst}", sensitive=True)
        return {"ok": True, "from": str(src), "to": str(dst)}

    def write_text_file(self, file_path: str, content: str, append: bool = False) -> dict[str, Any]:
        target = self._resolve_user_path(file_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if append else "w"
        with target.open(mode, encoding="utf-8") as fh:
            fh.write(content)
        self.memory.log_activity("automation", "write_text_file", str(target), sensitive=True)
        return {"ok": True, "path": str(target), "chars": len(content), "append": append}

    def press_hotkey(self, keys: list[str]) -> dict[str, Any]:
        import pyautogui

        clean = [k.strip().lower() for k in keys if k.strip()]
        if not clean:
            return {"ok": False, "error": "No keys provided."}
        pyautogui.hotkey(*clean)
        self.memory.log_activity("automation", "press_hotkey", "+".join(clean))
        return {"ok": True, "keys": clean}

    def run_powershell(self, command: str) -> dict[str, Any]:
        try:
            res = self._run_hidden_powershell(command, timeout=15)
            self.memory.log_activity(
                "automation", "run_powershell", command[:160], status="ok" if res.returncode == 0 else "error", sensitive=True
            )
            return {
                "ok": res.returncode == 0,
                "returncode": res.returncode,
                "stdout": res.stdout.strip()[:4000],
                "stderr": res.stderr.strip()[:2000],
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def system_power_action(self, action: str) -> dict[str, Any]:
        act = action.strip().lower()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if act == "lock":
            ctypes.windll.user32.LockWorkStation()
            self.memory.log_activity("system", "power:lock", "Locked workstation", sensitive=True)
            return {"ok": True, "action": "lock"}
        if act == "sleep":
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=flags)
            self.memory.log_activity("system", "power:sleep", "Put PC to sleep", sensitive=True)
            return {"ok": True, "action": "sleep"}
        if act == "restart":
            subprocess.Popen(["shutdown", "/r", "/t", "5"], creationflags=flags)
            self.memory.log_activity("system", "power:restart", "Scheduled restart in 5s", sensitive=True)
            return {"ok": True, "action": "restart"}
        if act == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "5"], creationflags=flags)
            self.memory.log_activity("system", "power:shutdown", "Scheduled shutdown in 5s", sensitive=True)
            return {"ok": True, "action": "shutdown"}
        return {"ok": False, "error": f"Unknown power action: {action}"}
