"""FastAPI + WebSocket backend coordinating SRASTI AI, voice, automation, and desktop UI."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hashlib
import hmac
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from srasti.agent.brain import SrastiBrain
from srasti.agent.scheduler import AutonomousScheduler
from srasti.agent.tools import ToolRegistry
from srasti.automation.confirmations import ConfirmationGate
from srasti.automation.overlay import SkydiveOverlay
from srasti.automation.skydive import SkydiveController
from srasti.automation.windows import WindowsController
from srasti.config import FRONTEND_DIR, StartupManager, get_data_dir, get_lan_ip, load_dotenv_file
from srasti.desktop.mini_pet import MiniSrastiPet

APK_PATH = FRONTEND_DIR.parent / "downloads" / "srasti.apk"
from srasti.integrations.manager import IntegrationManager
from srasti.memory.store import MemoryStore
from srasti.security.vault import CredentialVault
from srasti.voice.stt import VoiceListener
from srasti.voice.tts import InterruptibleTTS


class ChatRequest(BaseModel):
    message: str
    conversation_id: str = "default"
    speak: bool = True


class MemoryCreateRequest(BaseModel):
    category: str = "preference"
    key: str
    content: str
    pinned: bool = False


class MemoryUpdateRequest(BaseModel):
    category: str | None = None
    key: str | None = None
    content: str | None = None
    pinned: bool | None = None


class JobCreateRequest(BaseModel):
    name: str
    schedule_type: str = "interval_minutes"
    schedule_expr: str = "60"
    action_type: str = "reminder"
    message: str = ""


class SecretSetRequest(BaseModel):
    name: str
    value: str


class ConfirmationDecisionRequest(BaseModel):
    approved: bool
    note: str = ""


class MobileAuthRequest(BaseModel):
    pin: str


def _is_local_host(host: str | None) -> bool:
    return (host or "") in {"127.0.0.1", "::1", "localhost", "testclient"}


class SrastiRuntime:
    """Holds all live subsystems so both FastAPI and Tray/Desktop share one state."""

    def __init__(self, data_dir: Path | None = None, enable_voice: bool = True) -> None:
        load_dotenv_file()
        self.data_dir = data_dir or get_data_dir()
        self.memory = MemoryStore(self.data_dir / "srasti.db")
        self.vault = CredentialVault(self.data_dir / "vault")
        self.startup = StartupManager()
        self.windows = WindowsController(self.data_dir, self.memory)
        self.overlay = SkydiveOverlay()
        self.skydive = SkydiveController(self.data_dir, self.memory, self.overlay)
        self.integrations = IntegrationManager(self.data_dir, self.memory, self.vault)

        self._ws_clients: set[WebSocket] = set()
        self._ws_lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._state = {"status": "idle", "task_id": None, "activity": ""}
        self.on_show_window: Any = None
        self.server_port: int = int(self.memory.get_settings().get("server_port", 8795))
        self._pin_failures: dict[str, list[float]] = {}
        self._ensure_mobile_credentials()

        self.confirmations = ConfirmationGate(
            on_change=lambda pending: self.broadcast("confirmations", {"items": pending})
        )
        self.tools = ToolRegistry(
            windows=self.windows,
            memory=self.memory,
            confirmations=self.confirmations,
            integrations=self.integrations,
            skydive=self.skydive,
            on_notify=self.notify_desktop,
        )
        self.brain = SrastiBrain(
            memory=self.memory,
            vault=self.vault,
            tools=self.tools,
            on_event=self._handle_brain_event,
        )
        self.tts = InterruptibleTTS(
            on_state=lambda st, lvl: self.broadcast(
                "tts_state", {"status": st, "level": lvl}
            ),
            on_finished=lambda: self.voice.open_followup_window(45.0),
        )
        self.voice = VoiceListener(
            on_transcript=self._handle_voice_transcript,
            on_mic_level=lambda lvl, mode: self.broadcast(
                "mic_level", {"level": lvl, "mode": mode}
            ),
            on_voice_status=lambda msg: self.broadcast("voice_status", {"message": msg}),
            get_settings=self.memory.get_settings,
            on_interrupt_tts=self.tts.stop,
            is_tts_speaking=lambda: self.tts.is_speaking,
        )
        self.scheduler = AutonomousScheduler(
            memory=self.memory,
            windows=self.windows,
            on_notify=self.notify_desktop,
            on_event=self.broadcast,
        )
        self.enable_voice = enable_voice
        self.mini_pet = MiniSrastiPet(
            on_open_hud=lambda: self.on_show_window() if callable(self.on_show_window) else None,
            on_talk_now=lambda: self.voice.trigger_once(),
            on_visibility_changed=lambda vis: self.broadcast(
                "settings_updated", self.memory.update_settings({"mini_pet_enabled": vis})
            ),
        )

    def start_background_services(self) -> None:
        self.windows.warm_caches_async()
        self.skydive.warm_ocr_async()
        self.scheduler.start()
        if self.enable_voice:
            self.voice.start()
            if self.memory.get_settings().get("mini_pet_enabled", True):
                self.mini_pet.start()

    def shutdown(self) -> None:
        self.tts.stop()
        self.voice.stop()
        self.scheduler.stop()
        self.overlay.stop()
        self.mini_pet.stop()
        self.memory.close()

    # ── Mobile PWA Pairing & Auth ────────────────────────────────────────────
    def _ensure_mobile_credentials(self) -> None:
        if not self.vault.get_secret("mobile_pairing_pin"):
            self.vault.set_secret("mobile_pairing_pin", f"{secrets.randbelow(900000) + 100000}")
        if not self.vault.get_secret("mobile_token_secret"):
            self.vault.set_secret("mobile_token_secret", secrets.token_hex(32))

    def get_mobile_pin(self) -> str:
        self._ensure_mobile_credentials()
        return self.vault.get_secret("mobile_pairing_pin") or "000000"

    def regenerate_mobile_pin(self) -> str:
        pin = f"{secrets.randbelow(900000) + 100000}"
        self.vault.set_secret("mobile_pairing_pin", pin)
        self.vault.set_secret("mobile_token_secret", secrets.token_hex(32))
        self.memory.log_activity("security", "regenerate_mobile_pin", "Rotated phone pairing PIN", sensitive=True)
        return pin

    def issue_mobile_token(self) -> str:
        secret = self.vault.get_secret("mobile_token_secret") or "fallback"
        nonce = secrets.token_hex(12)
        sig = hmac.new(secret.encode("utf-8"), nonce.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
        return f"{nonce}.{sig}"

    def verify_mobile_token(self, token: str | None) -> bool:
        if not token or "." not in token:
            return False
        nonce, sig = token.split(".", 1)
        secret = self.vault.get_secret("mobile_token_secret") or ""
        if not secret:
            return False
        expected = hmac.new(secret.encode("utf-8"), nonce.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
        return hmac.compare_digest(sig, expected)

    def check_pin_rate_limit(self, client_ip: str) -> bool:
        now = time.monotonic()
        recent = [t for t in self._pin_failures.get(client_ip, []) if now - t < 60.0]
        self._pin_failures[client_ip] = recent
        return len(recent) < 6

    def record_pin_failure(self, client_ip: str) -> None:
        self._pin_failures.setdefault(client_ip, []).append(time.monotonic())

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        if event_type == "state":
            self._state = payload
            if hasattr(self, "mini_pet"):
                self.mini_pet.set_ai_status(status=str(payload.get("status", "idle")))
        elif event_type == "tts_state" and hasattr(self, "mini_pet"):
            st = "speaking" if payload.get("status") == "speaking" else "idle"
            self.mini_pet.set_ai_status(status=st)
        elif event_type == "mood_update" and hasattr(self, "mini_pet"):
            self.mini_pet.set_ai_status(mood=str(payload.get("mood", "sweet")))
        if not self._loop:
            return
        message = {"type": event_type, "payload": payload}
        with self._ws_lock:
            clients = list(self._ws_clients)
        for ws in clients:
            try:
                asyncio.run_coroutine_threadsafe(ws.send_json(message), self._loop)
            except Exception:
                pass

    def _handle_brain_event(self, event_type: str, payload: dict[str, Any]) -> None:
        self.broadcast(event_type, payload)

    def notify_desktop(self, title: str, message: str, severity: str = "info") -> None:
        if title == "Confirmation Required":
            self.voice.open_followup_window(45.0)
            self.speak_if_enabled(f"Permission required: {message} Say confirm or cancel.")
        elif severity == "alarm" or "Alarm" in title:
            self.speak_if_enabled(f"Alarm! {message}")
        try:
            from winotify import Notification

            toast = Notification(app_id="SRASTI AI Agent", title=title, msg=message[:220])
            toast.show()
        except Exception:
            pass

    def speak_if_enabled(self, text: str) -> None:
        settings = self.memory.get_settings()
        if not settings.get("tts_enabled", True):
            return
        self.tts.speak(
            text,
            engine=str(settings.get("tts_engine", "edge")),
            voice_en=str(settings.get("tts_voice_en", "en-IN-NeerjaNeural")),
            voice_hi=str(settings.get("tts_voice_hi", "hi-IN-SwaraNeural")),
            rate=str(settings.get("tts_rate", "+4%")),
        )

    def handle_user_chat(self, text: str, conversation_id: str = "default", speak: bool = True) -> dict[str, Any]:
        self.broadcast("chat_message", {"role": "user", "content": text})
        result = self.brain.process_message(text, conversation_id=conversation_id)
        reply = result.get("reply", "")
        if reply:
            self.broadcast("chat_message", {"role": "assistant", "content": reply})
            if speak:
                self.speak_if_enabled(reply)
        return result

    def _handle_voice_transcript(self, text: str) -> None:
        self.broadcast("transcript", {"text": text})
        if text.strip().lower() in {"hey srasti", "srasti"}:
            reply = "Yes Sir, I am listening."
            self.memory.add_message("user", text)
            self.memory.add_message("assistant", reply)
            self.broadcast("chat_message", {"role": "user", "content": text})
            self.broadcast("chat_message", {"role": "assistant", "content": reply})
            self.speak_if_enabled(reply)
            return
        self.handle_user_chat(text, speak=True)

    def get_bootstrap(self) -> dict[str, Any]:
        settings = self.memory.get_settings()
        return {
            "state": self._state,
            "mood": self.brain.current_mood_info,
            "settings": settings,
            "system": self.windows.get_system_info(),
            "memory_stats": self.memory.memory_stats(),
            "memories": self.memory.list_memories(limit=60),
            "frequent_apps": self.memory.get_frequent_apps(limit=8),
            "tasks": self.memory.list_tasks(limit=20),
            "jobs": self.memory.list_scheduled_jobs(),
            "notifications": self.memory.list_notifications(limit=25),
            "integrations": self.integrations.list_all(),
            "confirmations": self.confirmations.list_pending(),
            "vault_keys": self.vault.list_configured_keys(),
            "messages": self.memory.get_recent_messages(limit=30),
            "activity_logs": self.memory.list_activity_logs(limit=40),
            "startup_enabled": self.startup.is_enabled(),
            "mic_available": self.voice.available,
            "mic_paused": self.voice.is_paused(),
            "voice_status": self.voice.last_status,
        }


def create_app(runtime: SrastiRuntime | None = None) -> FastAPI:
    rt = runtime or SrastiRuntime()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        rt.attach_loop(asyncio.get_running_loop())
        rt.start_background_services()
        yield

    app = FastAPI(title="SRASTI Desktop AI Agent", version="1.0.0", lifespan=lifespan)
    app.state.runtime = rt

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def mobile_pin_guard(request: Request, call_next: Any) -> Any:
        path = request.url.path
        client_host = request.client.host if request.client else None
        if not path.startswith("/api/") or path in {"/api/health", "/api/mobile/auth", "/api/mobile/status"}:
            return await call_next(request)
        if _is_local_host(client_host):
            return await call_next(request)
        if not rt.memory.get_settings().get("mobile_access_enabled", True):
            return JSONResponse(status_code=403, content={"detail": "Phone access is disabled in desktop settings."})
        auth_hdr = request.headers.get("authorization", "")
        bearer = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else None
        token = bearer or request.cookies.get("srasti_token")
        if not rt.verify_mobile_token(token):
            return JSONResponse(status_code=401, content={"detail": "Pairing PIN required", "needs_pin": True})
        return await call_next(request)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "app": "SRASTI"}

    @app.get("/api/mobile/status")
    def mobile_status(request: Request) -> dict[str, Any]:
        client_host = request.client.host if request.client else None
        is_local = _is_local_host(client_host)
        auth_hdr = request.headers.get("authorization", "")
        bearer = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else None
        token = bearer or request.cookies.get("srasti_token")
        return {
            "is_local": is_local,
            "authenticated": is_local or rt.verify_mobile_token(token),
            "mobile_access_enabled": bool(rt.memory.get_settings().get("mobile_access_enabled", True)),
        }

    @app.post("/api/mobile/auth")
    def mobile_auth(req: MobileAuthRequest, request: Request, response: Response) -> dict[str, Any]:
        if not rt.memory.get_settings().get("mobile_access_enabled", True):
            raise HTTPException(status_code=403, detail="Phone access is disabled on PC.")
        client_ip = request.client.host if request.client else "unknown"
        if not rt.check_pin_rate_limit(client_ip):
            raise HTTPException(status_code=429, detail="Too many incorrect PIN attempts. Wait 60 seconds.")
        expected = rt.get_mobile_pin()
        if not hmac.compare_digest(req.pin.strip(), expected):
            rt.record_pin_failure(client_ip)
            raise HTTPException(status_code=401, detail="Invalid 6-digit Pairing PIN.")
        token = rt.issue_mobile_token()
        response.set_cookie("srasti_token", token, max_age=30 * 86400, samesite="lax")
        rt.memory.log_activity("security", "mobile_paired", f"Paired phone from {client_ip}")
        return {"ok": True, "token": token}

    @app.get("/api/mobile/info")
    def mobile_info(request: Request) -> dict[str, Any]:
        client_host = request.client.host if request.client else None
        if not _is_local_host(client_host):
            raise HTTPException(status_code=403, detail="PIN info is only visible on the host PC.")
        lan_ip = get_lan_ip()
        port = rt.server_port
        apk_exists = APK_PATH.exists()
        return {
            "ok": True,
            "lan_ip": lan_ip,
            "port": port,
            "url": f"http://{lan_ip}:{port}/",
            "apk_available": apk_exists,
            "apk_url": f"http://{lan_ip}:{port}/download/srasti.apk" if apk_exists else None,
            "pin": rt.get_mobile_pin(),
            "mobile_access_enabled": bool(rt.memory.get_settings().get("mobile_access_enabled", True)),
        }

    @app.post("/api/mobile/regenerate-pin")
    def mobile_regen(request: Request) -> dict[str, Any]:
        client_host = request.client.host if request.client else None
        if not _is_local_host(client_host):
            raise HTTPException(status_code=403, detail="PIN regeneration is only allowed on the host PC.")
        return {"ok": True, "pin": rt.regenerate_mobile_pin()}

    @app.post("/api/window/show")
    def show_window() -> dict[str, Any]:
        if callable(rt.on_show_window):
            rt.on_show_window()
            return {"ok": True, "shown": True}
        return {"ok": True, "shown": False}

    @app.get("/api/bootstrap")
    def bootstrap() -> dict[str, Any]:
        return rt.get_bootstrap()

    @app.get("/api/system")
    def system_info() -> dict[str, Any]:
        return rt.windows.get_system_info()

    @app.post("/api/chat")
    async def chat(req: ChatRequest) -> dict[str, Any]:
        if not req.message.strip():
            raise HTTPException(status_code=400, detail="Message cannot be empty")
        return await asyncio.to_thread(
            rt.handle_user_chat, req.message.strip(), req.conversation_id, req.speak
        )

    @app.post("/api/mood")
    def set_mood(payload: dict[str, Any]) -> dict[str, Any]:
        mood = str(payload.get("mood", "auto")).strip().lower()
        if mood not in {"auto", "sweet", "playful", "caring", "focus", "protective"}:
            raise HTTPException(status_code=400, detail="Invalid mood")
        updated = rt.memory.update_settings({"conversation_mood": mood})
        info = rt.brain.personality.infer_mood(
            "",
            configured_mood=mood,
            personality_mode=str(updated.get("personality_mode", "charming")),
            study_mode=bool(updated.get("study_mode", False)),
        )
        rt.brain.current_mood_info = info
        rt.broadcast("mood_update", info)
        rt.broadcast("settings_updated", updated)
        return {"ok": True, "mood": info, "settings": updated}

    @app.post("/api/chat/clear")
    def clear_chat() -> dict[str, Any]:
        rt.memory.clear_conversation()
        return {"ok": True}

    @app.post("/api/voice/ptt/start")
    def ptt_start() -> dict[str, Any]:
        rt.voice.start_ptt()
        return {"ok": True, "ptt": True}

    @app.post("/api/voice/ptt/stop")
    def ptt_stop() -> dict[str, Any]:
        rt.voice.stop_ptt()
        return {"ok": True, "ptt": False}

    @app.post("/api/voice/listen-once")
    def listen_once() -> dict[str, Any]:
        rt.voice.trigger_listen_once()
        return {"ok": True, "listening": True}

    @app.post("/api/voice/pause")
    def toggle_pause(paused: bool | None = None) -> dict[str, Any]:
        next_val = (not rt.voice.is_paused()) if paused is None else bool(paused)
        rt.voice.set_paused(next_val)
        rt.broadcast("mic_paused", {"paused": next_val})
        return {"ok": True, "paused": next_val}

    @app.post("/api/voice/interrupt")
    def interrupt_tts() -> dict[str, Any]:
        rt.tts.stop()
        return {"ok": True}

    @app.post("/api/confirmations/{req_id}")
    def resolve_confirmation(req_id: str, body: ConfirmationDecisionRequest) -> dict[str, Any]:
        res = rt.confirmations.resolve(req_id, approved=body.approved, note=body.note)
        if not res:
            raise HTTPException(status_code=404, detail="Confirmation request not found")
        return {"ok": True, "confirmation": res}

    @app.post("/api/tasks/{task_id}/stop")
    def stop_task(task_id: str) -> dict[str, Any]:
        stopped = rt.brain.stop_task(task_id)
        return {"ok": True, "stopped": stopped}

    @app.post("/api/tasks/stop-all")
    def stop_all_tasks() -> dict[str, Any]:
        count = rt.brain.stop_all_tasks()
        return {"ok": True, "stopped_count": count}

    @app.get("/api/memories")
    def list_memories(category: str | None = None, q: str | None = None) -> dict[str, Any]:
        return {
            "items": rt.memory.list_memories(category=category, query=q),
            "stats": rt.memory.memory_stats(),
        }

    @app.post("/api/memories")
    def create_memory(req: MemoryCreateRequest) -> dict[str, Any]:
        mem = rt.memory.add_memory(req.category, req.key, req.content, source="user", pinned=req.pinned)
        return {"ok": True, "memory": mem, "stats": rt.memory.memory_stats()}

    @app.put("/api/memories/{mem_id}")
    def update_memory(mem_id: str, req: MemoryUpdateRequest) -> dict[str, Any]:
        mem = rt.memory.update_memory(
            mem_id, category=req.category, key=req.key, content=req.content, pinned=req.pinned
        )
        if not mem:
            raise HTTPException(status_code=404, detail="Memory not found")
        return {"ok": True, "memory": mem}

    @app.delete("/api/memories/{mem_id}")
    def delete_memory(mem_id: str) -> dict[str, Any]:
        ok = rt.memory.delete_memory(mem_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Memory not found")
        return {"ok": True, "stats": rt.memory.memory_stats()}

    @app.get("/api/memories/export")
    def export_memories() -> JSONResponse:
        data = rt.memory.export_memories()
        return JSONResponse(
            content=data,
            headers={"Content-Disposition": "attachment; filename=srasti_memories.json"},
        )

    @app.get("/api/jobs")
    def list_jobs() -> dict[str, Any]:
        return {"items": rt.memory.list_scheduled_jobs()}

    @app.post("/api/jobs")
    def create_job(req: JobCreateRequest) -> dict[str, Any]:
        res = rt.tools.execute(
            "schedule_task",
            {
                "name": req.name,
                "schedule_type": req.schedule_type,
                "schedule_expr": req.schedule_expr,
                "action_type": req.action_type,
                "message": req.message,
            },
        )
        return res

    @app.post("/api/jobs/{job_id}/run")
    async def run_job(job_id: str) -> dict[str, Any]:
        return await asyncio.to_thread(rt.scheduler.run_job_now, job_id)

    @app.patch("/api/jobs/{job_id}")
    def toggle_job(job_id: str, enabled: bool) -> dict[str, Any]:
        job = rt.memory.update_scheduled_job(job_id, enabled=enabled)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        return {"ok": True, "job": job}

    @app.delete("/api/jobs/{job_id}")
    def delete_job(job_id: str) -> dict[str, Any]:
        ok = rt.memory.delete_scheduled_job(job_id)
        return {"ok": ok}

    @app.post("/api/settings")
    def update_settings(updates: dict[str, Any]) -> dict[str, Any]:
        saved = rt.memory.update_settings(updates)
        if "mini_pet_enabled" in updates:
            if saved.get("mini_pet_enabled", True):
                rt.mini_pet.show()
            else:
                rt.mini_pet.hide()
        rt.memory.log_activity("settings", "update_settings", ", ".join(updates.keys()))
        rt.broadcast("settings_updated", saved)
        return {"ok": True, "settings": saved}

    @app.post("/api/pet/toggle")
    def toggle_mini_pet(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        cur = bool(rt.memory.get_settings().get("mini_pet_enabled", True))
        target = bool(payload["enabled"]) if payload and "enabled" in payload else (not cur)
        saved = rt.memory.update_settings({"mini_pet_enabled": target})
        if target:
            rt.mini_pet.show()
        else:
            rt.mini_pet.hide()
        rt.broadcast("settings_updated", saved)
        return {"ok": True, "mini_pet_enabled": target, "settings": saved}

    @app.post("/api/pet/action")
    def trigger_mini_pet(payload: dict[str, Any]) -> dict[str, Any]:
        action = str(payload.get("action", "happy")).strip().lower()
        bubble = str(payload.get("bubble", "")).strip()
        if action not in {"confuse", "happy", "walk"}:
            raise HTTPException(status_code=400, detail="Unsupported pet action")
        rt.mini_pet.trigger_reaction(action, bubble)
        return {"ok": True, "action": action}

    @app.post("/api/vault")
    def set_vault_secret(req: SecretSetRequest) -> dict[str, Any]:
        rt.vault.set_secret(req.name, req.value)
        rt.memory.log_activity("security", "update_vault_secret", f"Updated encrypted secret '{req.name}'", sensitive=True)
        return {"ok": True, "vault_keys": rt.vault.list_configured_keys()}

    @app.post("/api/startup")
    def set_startup(enabled: bool) -> dict[str, Any]:
        res = rt.startup.set_enabled(enabled)
        if res.get("ok"):
            rt.memory.update_settings({"start_with_windows": enabled})
            rt.memory.log_activity("system", "startup_toggle", f"Start with Windows = {enabled}")
        return res

    @app.get("/api/integrations")
    def list_integrations() -> dict[str, Any]:
        return {"items": rt.integrations.list_all()}

    @app.post("/api/integrations/{integration_id}/connect")
    async def connect_integration(integration_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return await asyncio.to_thread(rt.integrations.connect, integration_id, body or {})

    @app.post("/api/integrations/{integration_id}/disconnect")
    def disconnect_integration(integration_id: str) -> dict[str, Any]:
        return rt.integrations.disconnect(integration_id)

    @app.post("/api/integrations/{integration_id}/check")
    async def check_integration(integration_id: str, query: str = "") -> dict[str, Any]:
        return await asyncio.to_thread(rt.integrations.fetch_messages, integration_id, query)

    @app.post("/api/quick-action")
    async def quick_action(body: dict[str, Any]) -> dict[str, Any]:
        action = body.get("action", "")
        args = body.get("args", {})
        return await asyncio.to_thread(rt.tools.execute, action, args)

    @app.get("/api/skydive/frame")
    async def skydive_frame() -> dict[str, Any]:
        settings = rt.memory.get_settings()
        if settings.get("privacy_mode"):
            return {"ok": False, "error": "Privacy Mode is enabled."}
        frame = await asyncio.to_thread(rt.skydive.capture_screen_frame, 720)
        if not frame.get("ok"):
            return {"ok": False, "error": frame.get("error")}
        return {"ok": True, "image": f"data:image/jpeg;base64,{frame['base64']}", "width": frame["width"], "height": frame["height"]}

    @app.get("/api/skydive/elements")
    async def skydive_elements() -> dict[str, Any]:
        if rt.memory.get_settings().get("privacy_mode"):
            return {"ok": False, "error": "Privacy Mode is enabled.", "elements": []}
        return await asyncio.to_thread(rt.skydive.scan_screen_elements)

    @app.post("/api/skydive/clear")
    def skydive_clear() -> dict[str, Any]:
        rt.overlay.clear()
        return {"ok": True}

    @app.post("/api/notifications/read")
    def mark_notifications_read() -> dict[str, Any]:
        rt.memory.mark_notifications_read()
        return {"ok": True}

    @app.get("/api/activity")
    def activity_logs() -> dict[str, Any]:
        return {"items": rt.memory.list_activity_logs(limit=100)}

    @app.get("/api/screenshots/{filename}")
    def get_screenshot(filename: str) -> FileResponse:
        safe_name = Path(filename).name
        target = rt.windows.screenshots_dir / safe_name
        if not target.exists():
            raise HTTPException(status_code=404, detail="Screenshot not found")
        return FileResponse(str(target))

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        client_host = ws.client.host if ws.client else None
        if not _is_local_host(client_host):
            token = ws.query_params.get("token") or ws.cookies.get("srasti_token")
            if not rt.memory.get_settings().get("mobile_access_enabled", True) or not rt.verify_mobile_token(token):
                await ws.close(code=4401)
                return
        await ws.accept()
        with rt._ws_lock:
            rt._ws_clients.add(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            with rt._ws_lock:
                rt._ws_clients.discard(ws)

    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/manifest.json")
        def manifest() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "manifest.json"), media_type="application/manifest+json")

        @app.get("/sw.js")
        def service_worker() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "sw.js"), media_type="application/javascript")

        @app.get("/download/srasti.apk")
        def download_apk() -> FileResponse:
            if not rt.memory.get_settings().get("mobile_access_enabled", True):
                raise HTTPException(status_code=403, detail="Phone access is disabled on PC.")
            if not APK_PATH.exists():
                raise HTTPException(status_code=404, detail="APK not built yet.")
            return FileResponse(
                str(APK_PATH),
                media_type="application/vnd.android.package-archive",
                filename="srasti.apk",
            )

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "index.html"))

    return app
