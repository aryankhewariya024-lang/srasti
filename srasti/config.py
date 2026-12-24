"""Configuration and Windows startup management for SRASTI."""

from __future__ import annotations

import os
import shutil
import socket
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def get_lan_ip() -> str:
    """Return the active local Wi-Fi/LAN IPv4 address for phone access."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127."):
                return ip
    except Exception:
        pass
    return "127.0.0.1"


IS_FROZEN = bool(getattr(sys, "frozen", False))
if IS_FROZEN:
    PROJECT_ROOT = Path(sys.executable).resolve().parent
    BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", str(PROJECT_ROOT)))
else:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent
    BUNDLE_ROOT = PROJECT_ROOT

FRONTEND_DIR = BUNDLE_ROOT / "frontend"
ASSETS_DIR = BUNDLE_ROOT / "assets"


def get_data_dir() -> Path:
    env_dir = os.environ.get("SRASTI_DATA_DIR")
    if env_dir:
        base = Path(env_dir)
    elif IS_FROZEN:
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SRASTI"
        # One-time migration from dev data/ folder when launching packaged exe for the first time
        if not (base / "srasti.db").exists():
            for candidate in (PROJECT_ROOT / "data", PROJECT_ROOT.parent.parent / "data"):
                if (candidate / "srasti.db").exists():
                    base.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(candidate / "srasti.db", base / "srasti.db")
                    if (candidate / "vault").exists() and not (base / "vault").exists():
                        shutil.copytree(candidate / "vault", base / "vault")
                    break
    else:
        base = PROJECT_ROOT / "data"
    base.mkdir(parents=True, exist_ok=True)
    (base / "screenshots").mkdir(parents=True, exist_ok=True)
    (base / "browser_profiles").mkdir(parents=True, exist_ok=True)
    (base / "exports").mkdir(parents=True, exist_ok=True)
    (base / "logs").mkdir(parents=True, exist_ok=True)
    return base


def load_dotenv_file(dotenv_path: Path | None = None) -> None:
    """Load simple KEY=VALUE lines from .env without overriding existing env vars."""
    target = dotenv_path or (PROJECT_ROOT / ".env")
    if not target.exists():
        return
    for raw_line in target.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


DEFAULT_SETTINGS: dict[str, Any] = {
    "user_name": "Sir",
    "preferred_language": "hinglish",  # english | hindi | hinglish
    "personality_mode": "charming",  # charming | professional | friendly
    "conversation_mood": "auto",  # auto | sweet | playful | caring | focus | protective
    "llm_provider": os.environ.get("SRASTI_LLM_PROVIDER", "gemini"),
    "llm_model": os.environ.get("SRASTI_LLM_MODEL", "gemini-3.5-flash-lite"),
    "ollama_base_url": os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
    "voice_enabled": True,
    "wake_word_enabled": True,
    "voice_barge_in": False,
    "wake_word": "hey srasti",
    "tts_enabled": True,
    "tts_engine": "edge",  # edge | sapi
    "tts_voice_en": "en-IN-NeerjaNeural",
    "tts_voice_hi": "hi-IN-SwaraNeural",
    "tts_rate": "+4%",
    "stt_engine": "google",  # google | whisper
    "stt_language": "en-IN",
    "push_to_talk_hotkey": "ctrl+shift+space",
    "privacy_mode": False,
    "study_mode": False,
    "auto_confirm_actions": True,
    "skydive_enabled": False,
    "skydive_overlays": True,
    "minimize_to_tray": True,
    "mini_pet_enabled": True,
    "mobile_access_enabled": True,
    "start_with_windows": False,
    "allow_external_ai": True,
    "server_port": int(os.environ.get("SRASTI_PORT", "8795")),
}


@dataclass
class StartupManager:
    """Manage Windows startup registry entry (HKCU Run) with user permission."""

    app_name: str = "SRASTI_Desktop_Agent"

    def _get_launch_command(self) -> str:
        if IS_FROZEN:
            return f'"{sys.executable}" --tray-only'
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        exe = str(pythonw if pythonw.exists() else Path(sys.executable))
        main_script = str(PROJECT_ROOT / "main.py")
        return f'"{exe}" "{main_script}" --tray-only'

    def is_enabled(self) -> bool:
        if os.name != "nt":
            return False
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_READ,
            ) as key:
                winreg.QueryValueEx(key, self.app_name)
                return True
        except FileNotFoundError:
            return False
        except OSError:
            return False

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        if os.name != "nt":
            return {"ok": False, "error": "Windows startup is only supported on Windows."}
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                if enabled:
                    cmd = self._get_launch_command()
                    winreg.SetValueEx(key, self.app_name, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, self.app_name)
                    except FileNotFoundError:
                        pass
            return {"ok": True, "enabled": self.is_enabled()}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
