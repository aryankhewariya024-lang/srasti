"""Entrypoint for SRASTI Personal AI Desktop Agent."""

from __future__ import annotations

import argparse
import ctypes
import os
import traceback
from pathlib import Path

import httpx
import uvicorn

from srasti.config import DEFAULT_SETTINGS, get_data_dir
from srasti.desktop.app import SrastiDesktopApp
from srasti.server import SrastiRuntime, create_app


def _try_focus_existing_instance(port: int) -> bool:
    """If SRASTI is already running on `port`, bring its window forward instead of launching a duplicate."""
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1.0)
        if r.status_code == 200 and r.json().get("app") == "SRASTI":
            httpx.post(f"http://127.0.0.1:{port}/api/window/show", timeout=1.5)
            return True
    except Exception:
        pass
    return False


def _report_fatal_error(exc: BaseException) -> None:
    log_path = get_data_dir() / "logs" / "srasti_error.log"
    details = traceback.format_exc()
    log_path.write_text(details, encoding="utf-8")
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(
                None,
                f"SRASTI failed to start:\n\n{exc}\n\nFull details saved to:\n{log_path}",
                "SRASTI Launch Error",
                0x10,
            )
        except Exception:
            pass


def main() -> None:
    parser = argparse.ArgumentParser(description="SRASTI Personal AI Desktop Agent")
    parser.add_argument("--tray-only", action="store_true", help="Start minimized to Windows system tray")
    parser.add_argument("--headless", action="store_true", help="Run backend API/HUD server without native window")
    parser.add_argument("--port", type=int, default=None, help="Override HTTP server port")
    args = parser.parse_args()

    target_port = args.port or int(DEFAULT_SETTINGS["server_port"])

    try:
        if args.headless:
            rt = SrastiRuntime(enable_voice=True)
            rt.server_port = target_port
            app = create_app(rt)
            bind_host = "0.0.0.0" if rt.memory.get_settings().get("mobile_access_enabled", True) else "127.0.0.1"
            uvicorn.run(app, host=bind_host, port=target_port)
            return

        if not args.tray_only and _try_focus_existing_instance(target_port):
            return

        desktop = SrastiDesktopApp(tray_only=args.tray_only, port=args.port)
        desktop.run()
    except Exception as exc:
        _report_fatal_error(exc)
        raise


if __name__ == "__main__":
    main()
