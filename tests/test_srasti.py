"""Comprehensive test suite for SRASTI core subsystems."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from srasti.agent.brain import SrastiBrain
from srasti.agent.scheduler import AutonomousScheduler
from srasti.agent.tools import ToolRegistry
from srasti.automation.confirmations import ConfirmationGate
from srasti.automation.windows import WindowsController
from srasti.integrations.manager import IntegrationManager
from srasti.memory.store import MemoryStore
from srasti.security.vault import CredentialVault, mask_secret, redact_secrets
from srasti.server import SrastiRuntime, create_app


def test_encrypted_vault_never_stores_plaintext(tmp_path: Path) -> None:
    vault = CredentialVault(tmp_path / "vault")
    secret_val = "AIzaSyTestSecretKey1234567890"
    vault.set_secret("gemini_api_key", secret_val)

    raw_bytes = (tmp_path / "vault" / "vault.enc").read_bytes()
    assert secret_val.encode("utf-8") not in raw_bytes
    assert vault.get_secret("gemini_api_key") == secret_val
    assert mask_secret(secret_val) == "AIza...7890"
    assert "[REDACTED_SECRET]" in redact_secrets(f"key={secret_val}")

    assert vault.delete_secret("gemini_api_key") is True
    assert vault.get_secret("gemini_api_key") is None


def test_memory_store_crud_and_export(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "srasti.db")
    try:
        mem = store.add_memory("preference", "theme", "Dark cyan HUD", pinned=True)
        assert mem["key"] == "theme"
        assert store.memory_stats()["total"] == 1

        updated = store.update_memory(mem["id"], content="Dark cyan + electric blue HUD")
        assert updated is not None
        assert "electric blue" in updated["content"]

        exported = store.export_memories()
        assert len(exported["memories"]) == 1

        store.record_app_usage("chrome")
        store.record_app_usage("chrome")
        apps = store.get_frequent_apps()
        assert apps[0]["app_name"] == "chrome"
        assert apps[0]["launch_count"] == 2

        assert store.delete_memory(mem["id"]) is True
        assert store.memory_stats()["total"] == 0
    finally:
        store.close()


def test_windows_file_organizer_document_and_screenshot(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "srasti.db")
    try:
        win = WindowsController(tmp_path / "data", store)
        dl = tmp_path / "mock_downloads"
        dl.mkdir()
        (dl / "photo.png").write_bytes(b"png")
        (dl / "report.txt").write_text("Hello SRASTI test doc", encoding="utf-8")
        (dl / "script.py").write_text("print('hi')", encoding="utf-8")
        (dl / "archive.zip").write_bytes(b"zip")

        preview = win.organize_downloads(str(dl), dry_run=True)
        assert preview["ok"] is True
        assert preview["moved_count"] == 4
        assert (dl / "photo.png").exists()

        executed = win.organize_downloads(str(dl), dry_run=False)
        assert executed["ok"] is True
        assert (dl / "Images" / "photo.png").exists()
        assert (dl / "Documents" / "report.txt").exists()
        assert (dl / "Code" / "script.py").exists()
        assert (dl / "Archives" / "archive.zip").exists()

        doc = win.read_document(str(dl / "Documents" / "report.txt"))
        assert doc["ok"] is True
        assert "Hello SRASTI" in doc["content"]

        sys_info = win.get_system_info()
        assert "cpu_percent" in sys_info
        assert "memory_percent" in sys_info

        # Verify background PowerShell calls never open visible console windows
        import subprocess

        captured_flags: list[int] = []
        orig_run = subprocess.run

        def _fake_run(*args, **kwargs):
            captured_flags.append(kwargs.get("creationflags", 0))
            return subprocess.CompletedProcess(args[0], 0, stdout="80\n", stderr="")

        try:
            subprocess.run = _fake_run  # type: ignore[assignment]
            br = win.get_brightness()
            assert br["ok"] is True and br["brightness"] == 80
            assert captured_flags and captured_flags[0] == getattr(subprocess, "CREATE_NO_WINDOW", 0)
        finally:
            subprocess.run = orig_run  # type: ignore[assignment]

        shot = win.take_screenshot()
        if shot["ok"]:
            assert Path(shot["path"]).exists()
        else:
            assert "error" in shot

        # Verify RapidOCR directly on a generated PNG
        from PIL import Image, ImageDraw

        ocr_img = tmp_path / "ocr_sample.png"
        im = Image.new("RGB", (320, 80), "white")
        ImageDraw.Draw(im).text((20, 25), "SRASTI OCR OK", fill="black")
        im.save(str(ocr_img))
        ocr_res = win.read_image_ocr(str(ocr_img))
        assert ocr_res["ok"] is True
        assert "SRASTI" in ocr_res["text"]
    finally:
        store.close()


def test_confirmation_gate_blocks_sensitive_tool_until_decision(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "srasti.db")
    try:
        store.update_settings({"auto_confirm_actions": False})
        win = WindowsController(tmp_path / "data", store)
        gate = ConfirmationGate()
        tools = ToolRegistry(windows=win, memory=store, confirmations=gate)

        victim = tmp_path / "sensitive.txt"
        victim.write_text("important", encoding="utf-8")

        def _deny_soon() -> None:
            for _ in range(30):
                pending = gate.list_pending()
                if pending:
                    gate.resolve(pending[0]["id"], approved=False, note="Test deny")
                    return
                time.sleep(0.05)

        t = threading.Thread(target=_deny_soon, daemon=True)
        t.start()
        denied_res = tools.execute("delete_path", {"target_path": str(victim)})
        t.join(timeout=2)
        assert denied_res["ok"] is False
        assert denied_res.get("denied") is True
        assert victim.exists()

        def _approve_soon() -> None:
            for _ in range(30):
                pending = gate.list_pending()
                if pending:
                    gate.resolve(pending[0]["id"], approved=True, note="Test approve")
                    return
                time.sleep(0.05)

        t2 = threading.Thread(target=_approve_soon, daemon=True)
        t2.start()
        approved_res = tools.execute("delete_path", {"target_path": str(victim)})
        t2.join(timeout=2)
        assert approved_res["ok"] is True
        assert not victim.exists()

        # When auto_confirm_actions is True, commands execute immediately without blocking
        store.update_settings({"auto_confirm_actions": True})
        victim2 = tmp_path / "auto_ok.txt"
        victim2.write_text("auto", encoding="utf-8")
        auto_res = tools.execute("delete_path", {"target_path": str(victim2)})
        assert auto_res["ok"] is True
        assert not victim2.exists()
    finally:
        store.close()


def test_brain_local_commands_and_privacy_mode(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "srasti.db")
    vault = CredentialVault(tmp_path / "vault")
    try:
        store.update_settings({"auto_confirm_actions": False})
        win = WindowsController(tmp_path / "data", store)
        gate = ConfirmationGate()
        integ = IntegrationManager(tmp_path / "data", store, vault)
        tools = ToolRegistry(windows=win, memory=store, confirmations=gate, integrations=integ)
        brain = SrastiBrain(memory=store, vault=vault, tools=tools)

        hello = brain.process_message("hello")
        assert hello["ok"] is True

        how = brain.process_message("kaise ho?")
        assert how["ok"] is True

        flirt = brain.process_message("Flirt with me")
        assert flirt["ok"] is True and len(flirt["reply"]) > 10

        date_banter = brain.process_message("Date pe chalein?")
        assert date_banter["ok"] is True

        date_banter2 = brain.process_message("kya aap mere sath date per chalenge")
        assert date_banter2["ok"] is True and "2026" not in date_banter2["reply"]

        date_banter3 = brain.process_message("chalogi Mere Sath")
        assert date_banter3["ok"] is True

        save_c = brain.process_message("Save Rahul's number +919876543210")
        assert save_c["ok"] is True
        assert win.find_contact_phone("Rahul") == "+919876543210"

        # Calling / messaging must wait for ConfirmationGate and honor denial cleanly
        def _deny_call() -> None:
            for _ in range(30):
                pending = gate.list_pending()
                if pending:
                    gate.resolve(pending[0]["id"], approved=False, note="Test deny call")
                    return
                time.sleep(0.05)

        t_call = threading.Thread(target=_deny_call, daemon=True)
        t_call.start()
        call_res = brain.process_message("Call Rahul")
        t_call.join(timeout=2)
        assert "not approve" in call_res["reply"] or "cancelled" in call_res["reply"].lower()

        t_msg = threading.Thread(target=_deny_call, daemon=True)
        t_msg.start()
        msg_res = brain.process_message("Send this person message hello")
        t_msg.join(timeout=2)
        assert "Rahul" in (brain._last_contact or "")
        assert "not approve" in msg_res["reply"] or "cancelled" in msg_res["reply"].lower()

        tired_res = brain.process_message("I feel tired and stressed")
        assert tired_res["ok"] is True and "brightness" in tired_res["reply"].lower()

        suggest_res = brain.process_message("Suggest something fun")
        assert suggest_res["ok"] is True and "suggestions" in suggest_res["reply"].lower()

        # Sensitive write_file and run_powershell must require ConfirmationGate approval
        t_ps = threading.Thread(target=_deny_call, daemon=True)
        t_ps.start()
        ps_res = tools.execute("run_powershell", {"command": "Write-Output 'hi'"})
        t_ps.join(timeout=2)
        assert ps_res["ok"] is False and ps_res.get("denied") is True

        act_res = tools.execute("get_recent_activity", {})
        assert act_res["ok"] is True

        # Natural "type Namita that where are you" & "WhatsApp mein Namita ko message bhejo ..."
        store.update_settings({"auto_confirm_actions": True})
        sent_calls: list[tuple[str, str, bool]] = []
        orig_wa_send = win.send_whatsapp_desktop_message
        try:
            win.send_whatsapp_desktop_message = lambda recipient, message, auto_send=True: (  # type: ignore[assignment]
                sent_calls.append((recipient, message, auto_send))
                or {"ok": True, "recipient": recipient, "sent": auto_send, "note": f"Sent to {recipient}"}
            )
            wa1 = brain.process_message("type Namita that where are you")
            assert wa1["ok"] is True
            assert sent_calls[-1] == ("Namita", "where are you", True)

            wa2 = brain.process_message("WhatsApp mein Namita ko message bhejo where are you")
            assert wa2["ok"] is True
            assert sent_calls[-1] == ("Namita", "where are you", True)

            # Delete sent WhatsApp message routing
            del_calls: list[tuple[str, str, str]] = []
            orig_wa_del = win.delete_whatsapp_message
            try:
                win.delete_whatsapp_message = lambda message_query="", recipient="", scope="everyone": (  # type: ignore[assignment]
                    del_calls.append((message_query, recipient, scope))
                    or {"ok": True, "note": "Deleted WhatsApp message."}
                )
                d1 = brain.process_message("delete my last message in whatsapp")
                assert d1["ok"] is True
                assert del_calls[-1] == ("", "Namita", "everyone")

                d2 = brain.process_message("delete 'where are you' message in whatsapp")
                assert d2["ok"] is True
                assert del_calls[-1][0] == "where are you"
            finally:
                win.delete_whatsapp_message = orig_wa_del  # type: ignore[assignment]
        finally:
            win.send_whatsapp_desktop_message = orig_wa_send  # type: ignore[assignment]
            store.update_settings({"auto_confirm_actions": False})

        # Study Mode toggle, book topic search, and offline Thermodynamics explainer
        st_on = brain.process_message("Study mode on")
        assert st_on["ok"] is True and store.get_settings()["study_mode"] is True

        book_file = tmp_path / "physics_book.txt"
        book_file.write_text(
            "Chapter 1: Kinematics...\n\nChapter 5: Thermodynamics\nFirst Law: Energy conservation dU = dQ - dW.\n",
            encoding="utf-8",
        )
        from srasti.agent.study import explain_study_topic_offline, search_book_or_notes

        book_hit = search_book_or_notes(str(book_file), "Thermodynamics")
        assert book_hit["ok"] is True and book_hit["matched_query"] is True
        assert "First Law" in book_hit["content"]

        study_out = explain_study_topic_offline("Thermodynamics", book_path=str(book_file))
        assert study_out["ok"] is True and "Thermodynamics" in study_out["explanation"]

        st_off = brain.process_message("Study mode off")
        assert st_off["ok"] is True and store.get_settings()["study_mode"] is False

        # Open specific contact's chat in WhatsApp ("open ma chat in whatsapp", "whatsapp par ma ki chat kholo")
        opened_chats: list[str] = []
        orig_open_chat = win.open_whatsapp_chat
        try:
            win.open_whatsapp_chat = lambda recipient: opened_chats.append(recipient) or {"ok": True, "recipient": recipient, "note": f"Opened {recipient}"}  # type: ignore[assignment]
            assert brain.process_message("open ma chat in whatsapp")["ok"] is True
            assert brain.process_message("open ma ki chat in whatsapp")["ok"] is True
            assert brain.process_message("whatsapp par Rahul ki chat kholo")["ok"] is True
            assert opened_chats == ["ma", "ma", "Rahul"]
        finally:
            win.open_whatsapp_chat = orig_open_chat  # type: ignore[assignment]

        # Open WhatsApp and Instagram route to desktop open_application (not web browser), while "whatsapp web" opens web
        opened_apps: list[str] = []
        opened_sites: list[str] = []
        orig_open_app = win.open_application
        orig_open_site = win.open_website
        try:
            win.open_application = lambda app_name: opened_apps.append(app_name) or {"ok": True, "app": app_name}  # type: ignore[assignment]
            win.open_website = lambda site: opened_sites.append(site) or {"ok": True, "url": site}  # type: ignore[assignment]
            assert brain.process_message("open WhatsApp")["ok"] is True
            assert brain.process_message("Instagram kholo")["ok"] is True
            assert opened_apps == ["whatsapp", "instagram"]
            assert opened_sites == []
            assert brain.process_message("open WhatsApp web")["ok"] is True
            assert opened_sites == ["whatsapp web"]
        finally:
            win.open_application = orig_open_app  # type: ignore[assignment]
            win.open_website = orig_open_site  # type: ignore[assignment]

        # Media stop and YouTube close never block for confirmation even when auto_confirm_actions is False
        orig_media = win.media_control
        orig_close_tab = win._close_browser_tab_by_title
        try:
            win.media_control = lambda action: {"ok": True, "action": action}  # type: ignore[assignment]
            win._close_browser_tab_by_title = lambda kw: kw == "youtube"  # type: ignore[assignment]
            song_stop = brain.process_message("gaana band karo")
            assert song_stop["ok"] is True and not gate.list_pending()
            yt_close = brain.process_message("YouTube band kar do")
            assert yt_close["ok"] is True and not gate.list_pending()
        finally:
            win.media_control = orig_media  # type: ignore[assignment]
            win._close_browser_tab_by_title = orig_close_tab  # type: ignore[assignment]

        from srasti.voice.tts import InterruptibleTTS

        tts = InterruptibleTTS()
        assert tts._detect_emotion_prosody("I am sorry you feel tired", "+4%") == ("-2%", "-2Hz")
        assert tts._detect_emotion_prosody("Haha awesome! Ready!", "+4%") == ("+6%", "+3Hz")

        from srasti.automation.overlay import SkydiveOverlay
        from srasti.automation.skydive import SkydiveController

        ov = SkydiveOverlay()
        ov.set_enabled(False)
        ov.clear()
        sd_ctrl = SkydiveController(tmp_path / "data", store, ov)
        skydive_tools = ToolRegistry(windows=win, memory=store, confirmations=gate, skydive=sd_ctrl)
        decl_names = {d["name"] for d in skydive_tools.get_gemini_declarations()}
        assert {"see_screen", "click_text_on_screen", "click_at", "scroll_screen", "drag_mouse", "highlight_on_screen", "play_youtube"}.issubset(decl_names)

        # Direct YouTube watch-page resolution & Hinglish command routing
        import webbrowser
        import httpx

        opened_urls: list[str] = []

        class _FakeResp:
            text = '...{"videoRenderer":{"videoId":"BddP6PYo2gs"}}...'

        monkeypatch_orig_get = httpx.get
        monkeypatch_orig_open = webbrowser.open
        try:
            httpx.get = lambda *a, **kw: _FakeResp()  # type: ignore[assignment]
            webbrowser.open = lambda url, *a, **kw: opened_urls.append(url) or True  # type: ignore[assignment]
            yt_res = brain.process_message("YouTube par Kesariya play karo")
            assert yt_res["ok"] is True
            assert opened_urls and "watch?v=BddP6PYo2gs&autoplay=1" in opened_urls[-1]
        finally:
            httpx.get = monkeypatch_orig_get  # type: ignore[assignment]
            webbrowser.open = monkeypatch_orig_open  # type: ignore[assignment]

        date_q = brain.process_message("Aaj kya date hai?")
        assert date_q["ok"] is True and ("202" in date_q["reply"])

        math_q = brain.process_message("What is 15% of 200?")
        assert math_q["ok"] is True and "30" in math_q["reply"]

        res1 = brain.process_message("What's happening on my laptop?")
        assert res1["ok"] is True
        assert "CPU" in res1["reply"]

        res2 = brain.process_message("Remember that I prefer Hinglish")
        assert res2["ok"] is True
        assert any("Hinglish" in m["content"] for m in store.list_memories())

        res3 = brain.process_message("SRASTI, mujhe kal subah yaad dilana")
        assert res3["ok"] is True
        assert len(store.list_scheduled_jobs()) == 1

        # Alarm scheduling & cancellation (clock time + relative minutes + cancel)
        al1 = brain.process_message("subah 6:30 am ka alarm lagao")
        assert al1["ok"] is True and "06:30" in al1["reply"]
        al2 = brain.process_message("10 minute baad ka alarm lagao")
        assert al2["ok"] is True and "10 minute" in al2["reply"]
        alarm_jobs = [j for j in store.list_scheduled_jobs() if j["action_type"] == "alarm" and j["enabled"]]
        assert len(alarm_jobs) == 2
        al_off = brain.process_message("alarm band karo")
        assert al_off["ok"] is True
        assert not [j for j in store.list_scheduled_jobs() if j["action_type"] == "alarm" and j["enabled"]]

        # Protective loving scolding on dramatic "m mar rha hu" & Personality Engine moods
        scold_res = brain.process_message("m mar rha hu")
        assert scold_res["ok"] is True and ("ख़बरदार" in scold_res["reply"] or "डाँट" in scold_res["reply"])
        assert scold_res["mood"]["mood"] == "protective"

        mood_sw = brain.process_message("playful mood mein aao")
        assert mood_sw["ok"] is True and store.get_settings()["conversation_mood"] == "playful"
        assert brain.process_message("auto mood on karo")["ok"] is True
        assert store.get_settings()["conversation_mood"] == "auto"

        # Weather & 3-day forecasting (mocked wttr.in JSON response)
        from srasti.agent import conversational as conv_mod

        class _FakeWeatherResp:
            status_code = 200
            text = ""

            @staticmethod
            def json() -> dict:
                return {
                    "current_condition": [
                        {
                            "temp_C": "22",
                            "FeelsLikeC": "21",
                            "humidity": "55",
                            "windspeedKmph": "12",
                            "weatherDesc": [{"value": "Partly cloudy"}],
                        }
                    ],
                    "nearest_area": [{"areaName": [{"value": "Delhi"}], "country": [{"value": "India"}]}],
                    "weather": [
                        {"date": "2026-12-23", "mintempC": "11", "maxtempC": "24", "hourly": [{"chanceofrain": "10", "weatherDesc": [{"value": "Sunny"}]}]},
                        {"date": "2026-12-24", "mintempC": "12", "maxtempC": "23", "hourly": [{"chanceofrain": "40", "weatherDesc": [{"value": "Light rain"}]}]},
                    ],
                }

        class _FakeClient:
            def __init__(self, *a, **kw) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a) -> None:
                pass

            def get(self, *a, **kw):
                return _FakeWeatherResp()

        orig_client = conv_mod.httpx.Client
        try:
            conv_mod.httpx.Client = _FakeClient  # type: ignore[assignment]
            w_res = brain.process_message("Delhi ka weather forecast batao")
            assert w_res["ok"] is True
            assert "Delhi" in w_res["reply"] and "22°C" in w_res["reply"] and "Tomorrow" in w_res["reply"]
        finally:
            conv_mod.httpx.Client = orig_client  # type: ignore[assignment]

        # Privacy mode blocks cloud LLM reasoning cleanly
        store.update_settings({"privacy_mode": True})
        res4 = brain.process_message("Explain quantum entanglement in detail")
        assert "Privacy Mode" in res4["reply"]
    finally:
        store.close()


def test_autonomous_scheduler_executes_job(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "srasti.db")
    try:
        win = WindowsController(tmp_path / "data", store)
        sched = AutonomousScheduler(memory=store, windows=win)
        job = store.add_scheduled_job(
            name="Test Briefing",
            schedule_type="once_delay_minutes",
            schedule_expr="1",
            action_type="morning_briefing",
            action_payload={},
            next_run_at="2020-01-01T00:00:00+00:00",
        )
        res = sched.run_job_now(job["id"])
        assert res["ok"] is True
        assert len(store.list_notifications()) >= 1

        alarm_job = store.add_scheduled_job(
            name="Alarm 06:30",
            schedule_type="once_time",
            schedule_expr="06:30",
            action_type="alarm",
            action_payload={"message": "Wake up!"},
            next_run_at="2020-01-01T00:00:00+00:00",
        )
        sched._play_alarm_chime = lambda: None  # type: ignore[method-assign]
        al_res = sched.run_job_now(alarm_job["id"])
        assert al_res["ok"] is True and "Alarm rang" in al_res["result"]
        assert not store.get_scheduled_job(alarm_job["id"])["enabled"]
    finally:
        store.close()


def test_fastapi_endpoints_end_to_end(tmp_path: Path) -> None:
    rt = SrastiRuntime(data_dir=tmp_path / "runtime", enable_voice=False)
    app = create_app(rt)
    try:
        with TestClient(app) as client:
            assert client.get("/api/health").json()["ok"] is True
            assert client.post("/api/window/show").json()["ok"] is True
            boot = client.get("/api/bootstrap").json()
            assert "settings" in boot
            assert len(boot["integrations"]) == 5

            # Vault secret round-trip (masked only)
            v = client.post("/api/vault", json={"name": "openai_api_key", "value": "sk-test1234567890"}).json()
            assert v["ok"] is True
            entry = next(k for k in v["vault_keys"] if k["name"] == "openai_api_key")
            assert entry["configured"] is True
            assert entry["masked"] == "sk-t...7890"

            # Chat local command & mood API
            chat = client.post("/api/chat", json={"message": "laptop status", "speak": False}).json()
            assert chat["ok"] is True
            assert "CPU" in chat["reply"]
            mood_res = client.post("/api/mood", json={"mood": "playful"}).json()
            assert mood_res["ok"] is True and mood_res["mood"]["mood"] == "playful"
            assert client.post("/api/mood", json={"mood": "auto"}).json()["ok"] is True

            # Mini desktop character (200px) API & physics/confuse state
            assert rt.mini_pet.CHAR_HEIGHT_PX == 200
            rt.mini_pet._enter_confused("Dizzy test!")
            assert rt.mini_pet._mode == "confused"
            rt.mini_pet.show = lambda: None  # type: ignore[method-assign]
            rt.mini_pet.hide = lambda: None  # type: ignore[method-assign]
            assert client.post("/api/pet/toggle", json={"enabled": False}).json()["mini_pet_enabled"] is False
            assert client.post("/api/pet/toggle", json={"enabled": True}).json()["mini_pet_enabled"] is True
            assert client.post("/api/pet/action", json={"action": "confuse"}).json()["ok"] is True

            # 1-click Talk Now endpoint
            listen_once = client.post("/api/voice/listen-once").json()
            assert listen_once["ok"] is True

            # Skydive endpoints (overlay clear + privacy-respected frame)
            assert client.post("/api/skydive/clear").json()["ok"] is True
            client.post("/api/settings", json={"privacy_mode": True})
            frame_priv = client.get("/api/skydive/frame").json()
            assert frame_priv["ok"] is False and "Privacy" in frame_priv["error"]
            client.post("/api/settings", json={"privacy_mode": False})

            # Memory API
            m = client.post("/api/memories", json={"category": "fact", "key": "city", "content": "Delhi"}).json()
            assert m["ok"] is True
            mem_id = m["memory"]["id"]
            assert client.delete(f"/api/memories/{mem_id}").json()["ok"] is True

            # Frontend index & PWA assets served
            idx = client.get("/")
            assert idx.status_code == 200
            assert "SRASTI" in idx.text
            assert "/manifest.json" in idx.text

            manifest = client.get("/manifest.json")
            assert manifest.status_code == 200
            assert manifest.json()["display"] == "standalone"

            sw = client.get("/sw.js")
            assert sw.status_code == 200
            assert "serviceWorker" in idx.text or "CACHE_NAME" in sw.text

            icon_resp = client.get("/static/icons/icon-192.png")
            assert icon_resp.status_code == 200

            # Mobile pairing info & PIN auth (localhost vs LAN client)
            m_status = client.get("/api/mobile/status").json()
            assert m_status["is_local"] is True

            m_info = client.get("/api/mobile/info").json()
            assert m_info["ok"] is True and m_info["url"].startswith("http://")
            assert m_info["apk_available"] is True
            apk_dl = client.get("/download/srasti.apk")
            assert apk_dl.status_code == 200
            assert apk_dl.content.startswith(b"PK")
            pin = m_info["pin"]
            assert len(pin) == 6 and pin.isdigit()

            bad_auth = client.post("/api/mobile/auth", json={"pin": "000000" if pin != "000000" else "111111"})
            assert bad_auth.status_code == 401

            regen = client.post("/api/mobile/regenerate-pin").json()
            assert regen["ok"] is True and len(regen["pin"]) == 6
            new_pin = regen["pin"]

        with TestClient(app, client=("192.168.1.50", 12345)) as lan_client:
            unauth_boot = lan_client.get("/api/bootstrap")
            assert unauth_boot.status_code == 401 and unauth_boot.json()["needs_pin"] is True
            assert lan_client.get("/api/mobile/info").status_code == 401

            good_auth = lan_client.post("/api/mobile/auth", json={"pin": new_pin})
            assert good_auth.status_code == 200
            token = good_auth.json()["token"]

            blocked_info = lan_client.get("/api/mobile/info", headers={"Authorization": f"Bearer {token}"})
            assert blocked_info.status_code == 403

            authed_boot = lan_client.get("/api/bootstrap", headers={"Authorization": f"Bearer {token}"})
            assert authed_boot.status_code == 200 and "settings" in authed_boot.json()
    finally:
        rt.shutdown()
