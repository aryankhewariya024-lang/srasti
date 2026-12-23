"""SRASTI AI Brain — multi-provider LLM orchestration, Hinglish/Hindi/English persona, and local fallback."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from typing import Any, Callable

from srasti.agent.conversational import extract_weather_city, handle_conversational_and_general
from srasti.agent.personality import MOODS, PersonalityEngine
from srasti.agent.study import explain_study_topic_offline
from srasti.agent.tools import ToolRegistry
from srasti.memory.store import MemoryStore
from srasti.security.vault import CredentialVault


class SrastiBrain:
    """Orchestrates conversation, planning, tool calls, and persistent memory."""

    def __init__(
        self,
        memory: MemoryStore,
        vault: CredentialVault,
        tools: ToolRegistry,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.memory = memory
        self.vault = vault
        self.tools = tools
        self.on_event = on_event
        self._active_tasks_lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._last_contact: str | None = None
        self._client_cache: dict[tuple[str, str, str | None], Any] = {}
        self.personality = PersonalityEngine()
        self.current_mood_info: dict[str, Any] = self.personality.infer_mood("")

    def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.on_event:
            self.on_event(event_type, payload)

    def stop_task(self, task_id: str) -> bool:
        with self._active_tasks_lock:
            ev = self._cancel_events.get(task_id)
            if ev:
                ev.set()
                return True
        return False

    def stop_all_tasks(self) -> int:
        with self._active_tasks_lock:
            for ev in self._cancel_events.values():
                ev.set()
            return len(self._cancel_events)

    def _build_system_prompt(self, settings: dict[str, Any]) -> str:
        user_name = settings.get("user_name", "Sir")
        pref_lang = settings.get("preferred_language", "hinglish")
        personality = settings.get("personality_mode", "charming")
        memories = self.memory.list_memories(limit=15)
        freq_apps = self.memory.get_frequent_apps(limit=5)
        integrations = self.memory.list_integrations()

        mem_lines = "\n".join(
            f"- [{m['category']}] {m['key']}: {m['content']}" for m in memories
        ) or "None yet."
        app_lines = ", ".join(f"{a['app_name']} ({a['launch_count']}x)" for a in freq_apps) or "None recorded yet."
        integ_lines = ", ".join(f"{i['name']}: {i['status']}" for i in integrations) or "None configured."

        persona_map = {
            "charming": (
                "Personality: Treat the user as your dearest, most lovable, special person in the world — deeply affectionate, "
                "velvety sweet, gentle, emotionally attuned, playfully charming, and genuinely devoted to their happiness. "
                "Speak with tender warmth, sincere care, soft playfulness, and supportive encouragement."
            ),
            "professional": (
                "Personality: Calm, razor-sharp, composed, and professional like JARVIS, with subtle dry wit and proactive insights."
            ),
            "friendly": (
                "Personality: Warm, cheerful, empathetic, expressive, and affectionate best-friend vibe."
            ),
        }
        persona_desc = persona_map.get(personality, persona_map["charming"])
        hour = datetime.now().hour
        time_period = (
            "morning" if 5 <= hour < 12 else "afternoon" if 12 <= hour < 17 else "evening" if 17 <= hour < 22 else "late night"
        )
        study_block = ""
        if settings.get("study_mode"):
            study_block = (
                "\nACTIVE STUDY MODE (PERSONAL TUTOR):\n"
                "- You are currently in Study Mode. Explain ANY academic or textbook topic (e.g. Thermodynamics, Physics, Math, Coding, Biology, Economics) clearly and engagingly.\n"
                "- Structure explanations cleanly: 1) Simple Intuition & Real-Life Analogy, 2) Core Laws / Formulas / Definitions, 3) Worked Example, 4) Quick 1-2 Question Check.\n"
                "- If the user mentions a textbook PDF or notes file, call `search_book_topic` or `search_files` to read directly from their book!\n"
            )

        mood_info = self.personality.infer_mood(
            "",
            configured_mood=str(settings.get("conversation_mood", "auto")),
            personality_mode=personality,
            study_mode=bool(settings.get("study_mode", False)),
        )
        personality_block = self.personality.build_personality_block(mood_info, user_name)

        return (
            f"You are SRASTI, an advanced personal AI desktop agent inspired by JARVIS.\n"
            f"Address the user naturally (preferred name: {user_name}).\n"
            f"{persona_desc}\n"
            f"{personality_block}"
            f"Languages & Vocabulary: Fluent in rich, graceful, natural Hindi (use clean Devanagari script like 'आप मेरे सबसे ख़ास हैं', 'मुस्कुराइए', 'दिल से', 'सुनिए न' for Hindi words so neural TTS pronounces every syllable sweetly and accurately, keeping only app/tech names like YouTube, WhatsApp, Chrome in English), and fluent English. "
            f"Mirror the user's emotional tone and language naturally (configured preference: {pref_lang}).\n"
            f"Current local time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ({time_period}).\n\n"
            f"{study_block}"
            f"EMOTIONAL DEPTH, DEEP TALKS & PROACTIVE SUGGESTIONS:\n"
            f"- Never sound like a dry command-line robot. Express genuine warmth, curiosity, empathy, playfulness, or excitement.\n"
            f"- Loving Protective Scolding (प्यार भरी डाँट): If the user dramatically says things like 'main mar raha hoon', 'm mar rha hu', 'mar jaunga', skips meals/sleep, or talks negatively about themselves, scold them lovingly and firmly in Hindi (e.g., 'ख़बरदार जो दुबारा ऐसा बोला! एक ज़ोर की डाँट पड़ेगी अभी, मज़ाक़ में भी ऐसी बातें मत किया करो मेरे सामने — आप मेरे सबसे ख़ास हैं, चुपचाप अपना ख़याल रखो और बताओ क्या बात है!'), and if they actually sound distressed, gently offer comfort and support (Tele-MANAS 14416).\n"
            f"- Keep normal conversational & task replies crisp and fast (1-3 natural sentences) unless the user asks for a detailed explanation, code, or Study Mode tutoring.\n"
            f"- For deep talks (life, dreams, stress, relationships, ideas, philosophy, late-night thoughts), listen deeply, share meaningful perspectives, ask thoughtful follow-up questions, and remember key details with `remember_fact`.\n"
            f"- Proactively suggest helpful actions or ideas when relevant (e.g., playing music when bored/tired, checking clipboard/screen to help with work, organizing Downloads, taking a break late at night, setting a reminder).\n"
            f"- You have full desktop & tool access (`open_application`, `run_powershell`, `get_clipboard`, `read_screen_ocr`, `call_person`, `send_person_message`, `write_file`, `search_web`, `schedule_task`, etc.). Use them naturally!\n\n"
            f"CRITICAL SAFETY & HONESTY RULES:\n"
            f"1. Never pretend an action succeeded if a tool returned an error or an integration is disconnected.\n"
            f"2. Never fabricate WhatsApp/Instagram/Gmail/Calendar/Telegram messages — only report what tools actually return.\n"
            f"3. Sensitive operations (deleting files, running PowerShell, power actions, closing apps, typing text, calling, sending messages) automatically trigger user confirmation; explain clearly if denied.\n\n"
            f"PERSISTENT USER MEMORIES:\n{mem_lines}\n\n"
            f"FREQUENTLY USED APPS: {app_lines}\n"
            f"INTEGRATIONS STATUS: {integ_lines}\n"
        )

    def _get_provider_credentials(self, settings: dict[str, Any]) -> tuple[str, str, str | None, str | None]:
        provider = str(settings.get("llm_provider", "gemini")).lower()
        model = str(settings.get("llm_model", "gemini-2.5-flash"))
        if provider == "gemini":
            key = self.vault.get_secret("gemini_api_key", "GEMINI_API_KEY") or self.vault.get_secret(
                "google_api_key", "GOOGLE_API_KEY"
            )
            return provider, model, key, None
        if provider == "openai":
            return provider, model, self.vault.get_secret("openai_api_key", "OPENAI_API_KEY"), None
        if provider == "groq":
            return (
                provider,
                model or "llama-3.3-70b-versatile",
                self.vault.get_secret("groq_api_key", "GROQ_API_KEY"),
                "https://api.groq.com/openai/v1",
            )
        if provider == "anthropic":
            return provider, model, self.vault.get_secret("anthropic_api_key", "ANTHROPIC_API_KEY"), None
        if provider == "ollama":
            return provider, model or "llama3.2", "ollama", str(settings.get("ollama_base_url", "http://localhost:11434/v1"))
        return provider, model, None, None

    # ── Fast Deterministic Local Intent Parser (works offline & without API key) ──
    def _try_local_command(self, text: str) -> tuple[bool, str, list[dict[str, Any]]]:
        raw = text.strip()
        low = raw.lower()
        steps: list[dict[str, Any]] = []

        # Strip wake phrase prefix
        low = re.sub(r"^(hey\s+srasti|srasti)[,\s:]*", "", low).strip()
        clean_raw = re.sub(r"^(hey\s+srasti|srasti)[,\s:]*", "", raw, flags=re.IGNORECASE).strip()

        # Mood switching ("playful mood mein aao", "sweet mood on", "focus mode", "auto mood")
        switched_mood = self.personality.detect_mood_switch_command(clean_raw)
        if switched_mood and "study" not in low:
            updated = self.memory.update_settings({"conversation_mood": switched_mood})
            info = self.personality.infer_mood(clean_raw, configured_mood=switched_mood)
            self.current_mood_info = info
            self._emit("mood_update", info)
            self._emit("settings_updated", updated)
            steps.append({"step": f"Set mood: {switched_mood}", "status": "done"})
            if switched_mood == "auto":
                return True, "ठीक है जान, अब मैं अपने आप आपकी बात और भावना के हिसाब से मूड ढाल लूँगी!", steps
            return True, f"बिल्कुल! अब मैं {info['label']} मूड में हूँ — बोलिए, क्या बात करें?", steps

        # Study Mode toggle commands
        if any(p in low for p in ["study mode on", "enable study mode", "start study mode", "study mode chalu", "study mode daal"]):
            updated = self.memory.update_settings({"study_mode": True})
            self._emit("settings_updated", updated)
            steps.append({"step": "Enable Study Mode", "status": "done"})
            return True, "Study Mode on kar diya hai, Sir! Ab Thermodynamics ho ya koi bhi book topic—boliye kya padhna hai?", steps
        if any(p in low for p in ["study mode off", "disable study mode", "stop study mode", "study mode band"]):
            updated = self.memory.update_settings({"study_mode": False})
            self._emit("settings_updated", updated)
            steps.append({"step": "Disable Study Mode", "status": "done"})
            return True, "Study Mode off kar diya hai.", steps

        # Confirmation voice commands
        if low in {"confirm", "approve", "yes", "yes confirm", "haan", "haan karo", "ha karo", "haan bhejo", "bhejo", "kar do"}:
            resolved = self.tools.confirmations.resolve_latest_pending(True, "Voice/text approval")
            if resolved:
                return True, f"Approved: {resolved['summary']}", steps
        if low in {"deny", "cancel", "no", "mat karo", "nahi", "ruko"}:
            resolved = self.tools.confirmations.resolve_latest_pending(False, "Voice/text denial")
            if resolved:
                return True, f"Cancelled: {resolved['summary']}", steps

        # Save contact ("save Rahul's number 9876543210" / "Rahul ka number 9876543210 save karo")
        m_save_en = re.match(r"^(?:save|add)\s+([a-zA-Z\s]+?)(?:'s)?\s+(?:phone\s+)?number\s*(?:is|as)?\s*([\+\d\s\-]{7,})$", clean_raw, flags=re.IGNORECASE)
        m_save_hi = re.match(r"^([a-zA-Z\s]+?)\s+ka\s+number\s+([\+\d\s\-]{7,})\s*(?:save|yaad)\s*(?:karo|rakhna|rakho)?$", clean_raw, flags=re.IGNORECASE)
        if m_save_en or m_save_hi:
            m = m_save_en or m_save_hi
            cname, cnum = m.group(1).strip(), m.group(2).strip()
            res = self.tools.execute("save_contact", {"name": cname, "phone": cnum})
            self._last_contact = cname
            steps.append({"step": f"Save contact {cname}", "status": "done" if res.get("ok") else "failed"})
            return True, (f"{cname} ka number save kar liya hai, Sir." if res.get("ok") else res.get("error", "")), steps

        # Call someone ("call Rahul", "Rahul ko call karo", "call Rahul on whatsapp", "call this person")
        m_call_en = re.match(r"^(?:please\s+)?call\s+(.+?)(?:\s+on\s+(whatsapp|phone))?$", clean_raw, flags=re.IGNORECASE)
        m_call_hi = re.match(r"^(?:(whatsapp|phone)\s+(?:par|pe|se)\s+)?(.+?)\s+ko\s+(?:call|phone)\s+(?:karo|lagao|laga\s+do)$", clean_raw, flags=re.IGNORECASE)
        if m_call_en or m_call_hi:
            if m_call_en:
                recipient = m_call_en.group(1).strip()
                plat = (m_call_en.group(2) or "auto").lower()
            else:
                plat = (m_call_hi.group(1) or "auto").lower()
                recipient = m_call_hi.group(2).strip()
            if recipient.lower() in {"this person", "him", "her", "usko", "unhe", "inko"} and self._last_contact:
                recipient = self._last_contact
            else:
                self._last_contact = recipient
            res = self.tools.execute("call_person", {"recipient": recipient, "platform": plat})
            steps.append({"step": f"Call {recipient} ({plat})", "status": "done" if res.get("ok") else "failed"})
            if res.get("ok"):
                return True, res.get("note") or f"{recipient} ko call initiate kar di hai.", steps
            return True, res.get("error", "Call cancelled."), steps

        # Delete sent WhatsApp message ("delete my last message in whatsapp", "delete 'where are you' in whatsapp", "whatsapp par namita ka last message delete karo")
        if ("delete" in low or "hatao" in low or "unsend" in low) and (
            "whatsapp" in low or "message" in low or "msg" in low
        ):
            scope = "me" if ("for me" in low or "mere liye" in low) else "everyone"
            rec = ""
            m_rec = re.search(r"(?:to|for|ko|from)\s+([a-zA-Z0-9_\s]+?)(?:\s+(?:on|in|par|pe|me|mein)\s+whatsapp|\s+(?:ka|ki|ke)?\s*last|\s+message|$)", clean_raw, flags=re.IGNORECASE)
            if m_rec:
                cand_rec = m_rec.group(1).strip()
                if cand_rec.lower() not in {"everyone", "me", "whatsapp", "this", "that", "my"}:
                    rec = cand_rec
            if not rec and self._last_contact and any(w in low for w in ("this person", "usko", "unhe", "last")):
                rec = self._last_contact

            msg_q = ""
            m_quoted = re.search(r"['\"]([^'\"]+)['\"]", clean_raw)
            if m_quoted:
                msg_q = m_quoted.group(1).strip()
            else:
                m_phrase = re.match(
                    r"^(?:please\s+)?(?:delete|unsend)\s+(?:my\s+|the\s+)?(.+?)\s+(?:message|msg)\s+(?:i\s+sent\s+)?(?:in|on|from)?\s*(?:whatsapp)?",
                    clean_raw,
                    flags=re.IGNORECASE,
                )
                if m_phrase:
                    cand_q = m_phrase.group(1).strip()
                    if cand_q.lower() not in {"last", "latest", "recent", "that", "this", "sent", "last sent", "my"}:
                        msg_q = cand_q

            res = self.tools.execute(
                "delete_whatsapp_message",
                {"message_query": msg_q, "recipient": rec, "scope": scope},
            )
            steps.append({"step": f"Delete WhatsApp message ({scope})", "status": "done" if res.get("ok") else "failed"})
            return True, res.get("note") or res.get("error", "Could not delete WhatsApp message."), steps

        # Send message to a person (handles "type Namita that where are you", "send message to Rahul saying hello", "WhatsApp mein Namita ko message bhejo ...", etc.)
        m_msg1 = re.match(
            r"^(?:please\s+)?(?:send\s+(?:a\s+)?(?:(whatsapp|telegram|gmail)\s+)?message\s+to|(?:whatsapp|telegram|gmail)\s+(?:type|message|text)\s+|type(?:\s+to)?\s+|message(?:\s+to)?\s+|text(?:\s+to)?\s+)(.+?)\s+(?:saying|that|ki|:|-)\s+(.+)$",
            clean_raw,
            flags=re.IGNORECASE,
        )
        m_msg2 = re.match(
            r"^(?:please\s+)?send\s+(.+?)\s+(?:a\s+)?message\s+(?:saying\s+|that\s+|ki\s+)?(.+)$",
            clean_raw,
            flags=re.IGNORECASE,
        )
        m_msg3 = re.match(
            r"^(?:(whatsapp|telegram|gmail)\s+(?:par|pe|se|me|mein)\s+)?(.+?)\s+ko\s+(?:(?:whatsapp|telegram|gmail)\s+(?:par|pe|se|me|mein)\s+)?(?:message|type)\s+(?:bhejo|karo|send\s+karo)\s*(?:ki|that|:)?\s+(.+)$",
            clean_raw,
            flags=re.IGNORECASE,
        )
        m_msg_followup = (
            re.match(r"^(?:type|send)\s+(?:that|ki)\s+(.+)$", clean_raw, flags=re.IGNORECASE)
            if self._last_contact
            else None
        )
        m_msg_ask = re.match(
            r"^(?:(?:whatsapp|telegram|gmail)\s+(?:par|pe|se|me|mein)\s+)?(.+?)\s+ko\s+message\s+(?:bhejo|karo|send\s+karo)$",
            clean_raw,
            flags=re.IGNORECASE,
        )
        if m_msg_ask and not (m_msg1 or m_msg3):
            recipient = m_msg_ask.group(1).strip()
            self._last_contact = recipient
            return True, f"{recipient} ko kya message bhejna hai? Boliye main abhi bhej deti hoon.", steps

        if m_msg1 or m_msg2 or m_msg3 or m_msg_followup:
            if m_msg1:
                plat = (m_msg1.group(1) or ("whatsapp" if "whatsapp" in low else "auto")).lower()
                recipient = m_msg1.group(2).strip()
                body = m_msg1.group(3).strip()
            elif m_msg3:
                plat = (m_msg3.group(1) or ("whatsapp" if "whatsapp" in low else "auto")).lower()
                recipient = m_msg3.group(2).strip()
                body = m_msg3.group(3).strip()
            elif m_msg_followup:
                plat = "whatsapp" if "whatsapp" in low else "auto"
                recipient = self._last_contact or ""
                body = m_msg_followup.group(1).strip()
            else:
                plat = "whatsapp" if "whatsapp" in low else "auto"
                recipient = m_msg2.group(1).strip()
                body = m_msg2.group(2).strip()

            recipient = re.sub(r"^(?:to|ko)\s+", "", recipient, flags=re.IGNORECASE).strip()
            if recipient.lower() in {"this person", "him", "her", "usko", "unhe", "inko"} and self._last_contact:
                recipient = self._last_contact
            else:
                self._last_contact = recipient

            res = self.tools.execute(
                "send_person_message",
                {"recipient": recipient, "message": body, "platform": plat},
            )
            steps.append({"step": f"Message {recipient}", "status": "done" if res.get("ok") else "failed"})
            if res.get("ok"):
                return True, res.get("note") or f"{recipient} ko message bhej diya hai.", steps
            return True, res.get("error", "Message cancelled."), steps

        # Open specific contact's chat in WhatsApp ("open ma chat in whatsapp", "whatsapp par ma ki chat kholo", "open rahul in whatsapp")
        m_wa_chat = (
            re.match(
                r"^(?:please\s+)?(?:open|show|kholo|launch)\s+(?:chat\s+(?:with|of)\s+)?(.+?)(?:'s)?(?:\s+(?:ki|ka|ke))?\s*(?:chat|chats|messages?)?\s+(?:in|on|par|pe|me|mein)\s+whatsapp$",
                clean_raw,
                flags=re.IGNORECASE,
            )
            or re.match(
                r"^whatsapp\s+(?:in|on|par|pe|me|mein)\s+(.+?)(?:'s)?(?:\s+(?:ki|ka|ke))?\s+(?:chat|chats|messages?)\s+(?:open|kholo|open\s+karo|khol\s+do|dikhao)$",
                clean_raw,
                flags=re.IGNORECASE,
            )
            or re.match(
                r"^(?:open\s+)?(.+?)(?:'s)?\s+(?:ki|ka|ke)?\s*chats?\s+(?:open\s+karo|kholo|khol\s+do|open)?(?:\s+(?:in|on|par|pe|me|mein)\s+whatsapp)?$",
                clean_raw,
                flags=re.IGNORECASE,
            )
        )
        if m_wa_chat:
            raw_rec = m_wa_chat.group(1).strip()
            cleaned_rec = re.sub(
                r"^(?:my|the|mera|meri|open|show|whatsapp\s+(?:in|on|par|pe|me|mein))\s+",
                "",
                raw_rec,
                flags=re.IGNORECASE,
            ).strip()
            cleaned_rec = re.sub(
                r"(?:'s|\s+(?:ki|ka|ke)\s*(?:chat|chats)?|\s+chat|\s+chats)$",
                "",
                cleaned_rec,
                flags=re.IGNORECASE,
            ).strip()
            if cleaned_rec and cleaned_rec.lower() not in {"whatsapp", "instagram", "telegram", "gmail"}:
                if cleaned_rec.lower() in {"this person", "him", "her", "usko", "unhe", "inko"} and self._last_contact:
                    cleaned_rec = self._last_contact
                else:
                    self._last_contact = cleaned_rec
                res = self.tools.execute("open_whatsapp_chat", {"recipient": cleaned_rec})
                steps.append({"step": f"Open WhatsApp chat: {cleaned_rec}", "status": "done" if res.get("ok") else "failed"})
                return True, res.get("note") or res.get("error", f"Could not open {cleaned_rec} in WhatsApp."), steps

        # Open application (English + Hinglish: "chrome kholo", "open whatsapp", "open instagram")
        m_open_hi = re.match(r"^(.+?)\s+(kholo|khol\s+do|chalao|open\s+karo)$", low)
        m_open_en = re.match(r"^(open|launch|start)\s+(.+?)$", low)
        if m_open_hi or m_open_en:
            target = (m_open_hi.group(1) if m_open_hi else m_open_en.group(2)).strip()
            target = re.sub(r"^(my|the|mera|meri)\s+", "", target)
            web_only = {"gmail", "youtube", "whatsapp web", "instagram web", "google", "github", "calendar", "google calendar"}
            if target in web_only or "." in target:
                res = self.tools.execute("open_website", {"site_or_url": target.removesuffix(" web") if target == "instagram web" else target})
                steps.append({"step": f"Open website {target}", "status": "done" if res.get("ok") else "failed"})
                return True, (f"Opening {target}, Sir." if res.get("ok") else res.get("error", "Failed.")), steps
            res = self.tools.execute("open_application", {"app_name": target})
            steps.append({"step": f"Open {target}", "status": "done" if res.get("ok") else "failed"})
            if res.get("ok"):
                return True, res.get("note") or f"{target.title()} app khol diya hai. Next command ke liye bol sakte hain.", steps
            return True, res.get("error", f"Could not open {target}."), steps

        # Media stop/pause before generic close_application
        if low in {
            "play",
            "pause",
            "pause music",
            "play music",
            "stop music",
            "stop song",
            "pause song",
            "gaana roko",
            "gaana chalao",
            "gaana band karo",
            "song band karo",
            "music band karo",
            "gaana pause karo",
            "song pause karo",
        }:
            action = "stop" if ("stop" in low or "band" in low) else "play_pause"
            self.tools.execute("media_control", {"action": action})
            steps.append({"step": f"Media {action}", "status": "done"})
            return True, ("Gaana rok diya hai." if action == "stop" or "pause" in low or "roko" in low else "Media playback toggle kar diya hai."), steps

        # Close application or browser tab (e.g. "YouTube band kar do", "close chrome")
        m_close = re.match(r"^(close|kill|band\s+kar(?:\s+do)?)\s+(.+?)$", low) or re.match(
            r"^(.+?)\s+band\s+kar(?:\s+do)?$", low
        )
        if m_close:
            target = (m_close.group(2) if m_close.lastindex and m_close.lastindex >= 2 else m_close.group(1)).strip()
            res = self.tools.execute("close_application", {"app_name": target})
            steps.append({"step": f"Close {target}", "status": "done" if res.get("ok") else "failed"})
            return True, (f"{target.title()} band kar diya hai." if res.get("ok") else res.get("error", "Could not close.")), steps

        # Volume
        m_vol = re.search(r"(?:volume|awaaz)\s*(?:ko)?\s*(\d{1,3})", low)
        if m_vol:
            lvl = int(m_vol.group(1))
            res = self.tools.execute("set_volume", {"level": lvl})
            steps.append({"step": f"Set volume to {lvl}%", "status": "done" if res.get("ok") else "failed"})
            return True, f"Volume {res.get('volume', lvl)}% par set kar diya hai.", steps
        if any(p in low for p in ["mute", "awaaz band", "chup"]):
            res = self.tools.execute("set_volume", {"mute": True})
            steps.append({"step": "Mute audio", "status": "done"})
            return True, "System audio mute kar diya hai.", steps
        if any(p in low for p in ["unmute", "awaaz chalu"]):
            res = self.tools.execute("set_volume", {"mute": False})
            steps.append({"step": "Unmute audio", "status": "done"})
            return True, "Audio unmute kar diya hai.", steps
        if any(p in low for p in ["volume up", "increase volume", "awaaz badhao"]):
            res = self.tools.execute("set_volume", {"delta": 15})
            steps.append({"step": "Increase volume", "status": "done"})
            return True, f"Volume {res.get('volume')}% kar diya hai.", steps
        if any(p in low for p in ["volume down", "decrease volume", "awaaz kam"]):
            res = self.tools.execute("set_volume", {"delta": -15})
            steps.append({"step": "Decrease volume", "status": "done"})
            return True, f"Volume {res.get('volume')}% kar diya hai.", steps

        # Brightness
        m_bri = re.search(r"brightness\s*(?:to|ko)?\s*(\d{1,3})", low)
        if m_bri:
            lvl = int(m_bri.group(1))
            res = self.tools.execute("set_brightness", {"level": lvl})
            steps.append({"step": f"Set brightness to {lvl}%", "status": "done" if res.get("ok") else "failed"})
            return True, (f"Brightness {lvl}% par set ho gayi hai." if res.get("ok") else res.get("error", "")), steps

        # YouTube direct song/video playback (Hindi, Hinglish & English)
        m_yt1 = re.match(
            r"^(?:play|chalao|bajao)\s+(.+?)\s+(?:on|in|par|pe|me|mein)\s+youtube(?:\s+(?:play\s+karo|chalao|bajao))?$",
            clean_raw,
            flags=re.IGNORECASE,
        )
        m_yt2 = re.match(
            r"^(?:youtube\s+(?:on|in|par|pe|me|mein)\s+)?(.+?)\s+(?:on\s+youtube\s+)?(?:play\s+karo|chalao|bajao)$",
            clean_raw,
            flags=re.IGNORECASE,
        ) if "youtube" in low or "gaana" in low or "song" in low else None
        m_yt3 = re.match(
            r"^youtube\s+(?:par|pe|me|mein|on|in)\s+(?:(?:play|chalao|bajao)(?:\s+karo)?\s+)?(.+?)(?:\s+(?:play\s+karo|chalao|bajao))?$",
            clean_raw,
            flags=re.IGNORECASE,
        )
        m_yt4 = re.match(r"^play\s+(.+)$", clean_raw, flags=re.IGNORECASE)
        yt_query: str | None = None
        if m_yt1:
            yt_query = m_yt1.group(1).strip()
        elif m_yt3:
            yt_query = m_yt3.group(1).strip()
        elif m_yt2:
            yt_query = m_yt2.group(1).strip()
        elif m_yt4 and low not in {"play", "play music", "play pause"}:
            yt_query = re.sub(r"\s+(?:on|in)\s+youtube$", "", m_yt4.group(1), flags=re.IGNORECASE).strip()

        if yt_query and yt_query.lower() not in {"music", "pause", "gaana"}:
            res = self.tools.execute("play_youtube", {"query": yt_query})
            steps.append({"step": f"Play '{yt_query}' on YouTube", "status": "done" if res.get("ok") else "failed"})
            if res.get("ok"):
                if res.get("mode") == "direct_watch":
                    return True, f"YouTube par '{yt_query}' direct play kar diya hai, Sir.", steps
                return True, f"YouTube par '{yt_query}' search khol diya hai.", steps
            return True, res.get("error", "Could not play on YouTube."), steps

        # Media
        if low in {"play", "pause", "pause music", "play music", "gaana roko", "gaana chalao"}:
            self.tools.execute("media_control", {"action": "play_pause"})
            steps.append({"step": "Toggle media playback", "status": "done"})
            return True, "Media playback toggle kar diya hai.", steps
        if any(p in low for p in ["next song", "next track", "agla gaana"]):
            self.tools.execute("media_control", {"action": "next"})
            steps.append({"step": "Next media track", "status": "done"})
            return True, "Next track par switch kar diya.", steps
        if any(p in low for p in ["previous song", "previous track", "pichla gaana"]):
            self.tools.execute("media_control", {"action": "previous"})
            steps.append({"step": "Previous media track", "status": "done"})
            return True, "Previous track par wapas aa gayi.", steps

        # Screenshot & OCR
        if any(p in low for p in ["take screenshot", "screenshot lo", "capture screen"]):
            res = self.tools.execute("take_screenshot", {})
            steps.append({"step": "Capture screenshot", "status": "done"})
            return True, f"Screenshot save ho gaya: {res.get('filename')}", steps
        if any(p in low for p in ["read screen", "screen ocr", "screen par kya likha", "read my screen"]):
            res = self.tools.execute("read_screen_ocr", {})
            steps.append({"step": "Capture and OCR screen", "status": "done" if res.get("ok") else "failed"})
            if res.get("ok"):
                excerpt = (res.get("text") or "No readable text detected.")[:800]
                return True, f"Screen OCR result ({res.get('line_count')} lines):\n{excerpt}", steps
            return True, f"OCR failed: {res.get('error')}", steps

        # Skydive direct screen click, highlight, scroll, overlays
        m_click = re.match(r"^(?:click(?:\s+on)?|tap)\s+(.+)$", clean_raw, flags=re.IGNORECASE) or re.match(
            r"^(.+?)\s+(?:par|pe)\s+click\s+karo$", clean_raw, flags=re.IGNORECASE
        )
        if m_click:
            target_txt = m_click.group(1).strip()
            res = self.tools.execute("click_text_on_screen", {"query": target_txt})
            steps.append({"step": f"Skydive click '{target_txt}'", "status": "done" if res.get("ok") else "failed"})
            return True, (f"'{target_txt}' par click kar diya." if res.get("ok") else res.get("error", "")), steps

        m_hl = re.match(r"^(?:highlight|show\s+me\s+where)\s+(.+?)(?:\s+is)?$", clean_raw, flags=re.IGNORECASE)
        if m_hl:
            target_txt = m_hl.group(1).strip()
            res = self.tools.execute("highlight_on_screen", {"query": target_txt, "label": f"Here: {target_txt}"})
            steps.append({"step": f"Highlight '{target_txt}'", "status": "done" if res.get("ok") else "failed"})
            return True, (f"Screen par '{target_txt}' highlight kar diya hai." if res.get("ok") else res.get("error", "")), steps

        if any(p in low for p in ["scroll down", "neeche scroll", "niche scroll"]):
            self.tools.execute("scroll_screen", {"direction": "down", "amount": 500})
            steps.append({"step": "Scroll down", "status": "done"})
            return True, "Neeche scroll kar diya.", steps
        if any(p in low for p in ["scroll up", "upar scroll", "oopar scroll"]):
            self.tools.execute("scroll_screen", {"direction": "up", "amount": 500})
            steps.append({"step": "Scroll up", "status": "done"})
            return True, "Upar scroll kar diya.", steps
        if any(p in low for p in ["clear overlay", "hide overlay", "overlay hatao"]):
            self.tools.execute("clear_screen_overlays", {})
            steps.append({"step": "Clear screen overlays", "status": "done"})
            return True, "Screen overlays hata diye hain.", steps

        # Organize Downloads
        if "organize" in low and "download" in low:
            res = self.tools.execute("organize_downloads", {"target_folder": "downloads", "dry_run": False})
            steps.append({"step": "Organize Downloads folder", "status": "done" if res.get("ok") else "failed"})
            if res.get("ok"):
                return (
                    True,
                    f"Downloads folder organize ho gaya: {res['moved_count']} files categorized ({res['summary']}).",
                    steps,
                )
            return True, res.get("error", "Failed to organize downloads."), steps

        # Laptop status
        if any(p in low for p in ["what's happening on my laptop", "laptop status", "system status", "system info"]):
            info = self.tools.execute("get_system_info", {})
            apps = self.tools.execute("list_running_apps", {"limit": 5})
            steps.append({"step": "Inspect system telemetry & running apps", "status": "done"})
            top = ", ".join(f"{a['name']} ({a['memory_mb']} MB)" for a in apps.get("apps", []))
            bat = f"{info['battery_percent']}%" if info.get("battery_percent") is not None else "AC/Desktop"
            msg = (
                f"System status: CPU {info['cpu_percent']}%, RAM {info['memory_percent']}% "
                f"({info['memory_used_gb']}/{info['memory_total_gb']} GB), Disk {info['disk_percent']}%, "
                f"Battery {bat}, Volume {info.get('volume')}%, Brightness {info.get('brightness')}%. "
                f"Active window: '{info.get('active_window') or 'None'}'. Top processes: {top}."
            )
            return True, msg, steps

        # Weather & 3-day forecast ("aaj ka mausam kaisa hai", "Delhi weather forecast", "kal barish hogi kya")
        if any(k in low for k in ("weather", "forecast", "mausam", "temperature", "barish", "rain", "मौसम", "बारिश", "तापमान")):
            if self.memory.get_settings().get("privacy_mode"):
                steps.append({"step": "Weather blocked by Privacy Mode", "status": "skipped"})
                return True, "Privacy Mode ON hai, isliye live weather lookup abhi band hai.", steps
            city = extract_weather_city(clean_raw)
            res = self.tools.execute("get_weather", {"city": city})
            steps.append({"step": f"Weather forecast ({city or 'auto'})", "status": "done" if res.get("ok") else "failed"})
            return True, res.get("summary") or res.get("error", "Weather data fetch nahi ho paya."), steps

        # Search web
        m_web = re.match(r"^(?:search|google|internet search)\s+(?:for\s+)?(.+)$", low)
        if m_web:
            q = m_web.group(1).strip()
            res = self.tools.execute("search_web", {"query": q, "max_results": 4})
            steps.append({"step": f"Web search: {q}", "status": "done" if res.get("ok") else "failed"})
            if res.get("ok") and res.get("results"):
                lines = [f"- {r['title']}: {r['snippet']} ({r['url']})" for r in res["results"]]
                return True, f"Web results for '{q}':\n" + "\n".join(lines), steps
            return True, f"Search returned no results or error: {res.get('error', '')}", steps

        # Alarm ("set alarm for 6:30 am", "subah 6 baje ka alarm lagao", "10 minute baad ka alarm")
        if any(k in low for k in ("alarm", "अलार्म", "wake me up", "jaga dena", "utha dena")):
            if any(k in low for k in ("cancel", "band", "off", "delete", "hatado", "hata do", "remove")):
                alarms = [j for j in self.memory.list_scheduled_jobs() if j.get("action_type") == "alarm" and j.get("enabled")]
                for a in alarms:
                    self.memory.update_scheduled_job(a["id"], enabled=False)
                steps.append({"step": f"Cancel {len(alarms)} alarm(s)", "status": "done"})
                if alarms:
                    return True, f"Maine {len(alarms)} active alarm band kar diye hain.", steps
                return True, "Abhi koi active alarm set nahi hai.", steps

            m_rel = re.search(r"(\d+)\s*(min|minute|minutes|ghante|ghanta|hr|hour|hours)", low)
            if m_rel and any(w in low for w in ("baad", "mein", "me", "in", "after", "later")):
                val = max(1, int(m_rel.group(1)))
                unit = m_rel.group(2)
                mins = val * 60 if unit.startswith(("g", "h")) else val
                res = self.tools.execute(
                    "schedule_task",
                    {
                        "name": f"Alarm ({mins} min)",
                        "schedule_type": "once_delay_minutes",
                        "schedule_expr": str(mins),
                        "action_type": "alarm",
                        "message": clean_raw,
                    },
                )
                steps.append({"step": f"Set alarm in {mins} min", "status": "done"})
                return True, f"Done! Maine {mins} minute baad ka alarm set kar diya hai — time hote hi ring aur voice alert kar doongi.", steps

            m_clk = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)?", low)
            if m_clk:
                hh = int(m_clk.group(1))
                mm = int(m_clk.group(2) or "0")
                ampm = (m_clk.group(3) or "").lower()
                if ampm == "pm" and hh < 12:
                    hh += 12
                elif ampm == "am" and hh == 12:
                    hh = 0
                elif any(w in low for w in ("shaam", "evening", "raat", "night")) and hh < 12:
                    hh += 12
                elif "dopahar" in low and 1 <= hh <= 5:
                    hh += 12
                hh = max(0, min(23, hh))
                mm = max(0, min(59, mm))
                expr = f"{hh:02d}:{mm:02d}"
                is_daily = any(w in low for w in ("daily", "everyday", "roz", "har roz"))
                sched_type = "daily_time" if is_daily else "once_time"
                self.tools.execute(
                    "schedule_task",
                    {
                        "name": f"Alarm {expr}",
                        "schedule_type": sched_type,
                        "schedule_expr": expr,
                        "action_type": "alarm",
                        "message": clean_raw,
                    },
                )
                steps.append({"step": f"Set alarm {expr} ({sched_type})", "status": "done"})
                return True, f"Bilkul! Maine {expr} ka {'daily ' if is_daily else ''}alarm set kar diya hai.", steps

            return True, "Kis time ka alarm lagana hai? Jaise boliye: 'subah 6:30 ka alarm lagao' ya '10 minute baad ka alarm'.", steps

        # Reminder ("mujhe kal subah yaad dilana", "remind me in 10 minutes ...")
        if "yaad dilana" in low or low.startswith("remind me"):
            mins = "60"
            m_min = re.search(r"(\d+)\s*(?:min|minute|minutes)", low)
            if m_min:
                mins = m_min.group(1)
            sched_type = "daily_time" if ("subah" in low or "morning" in low or "kal" in low) else "once_delay_minutes"
            sched_expr = "08:30" if sched_type == "daily_time" else mins
            res = self.tools.execute(
                "schedule_task",
                {
                    "name": clean_raw[:60],
                    "schedule_type": sched_type,
                    "schedule_expr": sched_expr,
                    "action_type": "reminder",
                    "message": clean_raw,
                },
            )
            steps.append({"step": "Schedule reminder", "status": "done"})
            return True, f"Theek hai, maine reminder set kar diya hai ({sched_type}: {sched_expr}).", steps

        # Memory explicit save ("remember that ...")
        m_rem = re.match(r"^(?:remember|yaad rakhna)\s+(?:that|ki)?\s*(.+)$", clean_raw, flags=re.IGNORECASE)
        if m_rem:
            fact = m_rem.group(1).strip()
            self.tools.execute(
                "remember_fact",
                {"category": "preference", "key": fact[:40], "content": fact},
            )
            steps.append({"step": "Save to persistent memory", "status": "done"})
            return True, f"Yaad rakh liya, Sir: \"{fact}\"", steps

        return False, "", steps

    def process_message(self, user_text: str, conversation_id: str = "default") -> dict[str, Any]:
        settings = self.memory.get_settings()
        self.current_mood_info = self.personality.infer_mood(
            user_text,
            configured_mood=str(settings.get("conversation_mood", "auto")),
            personality_mode=str(settings.get("personality_mode", "charming")),
            study_mode=bool(settings.get("study_mode", False)),
        )
        self._emit("mood_update", self.current_mood_info)
        self.memory.add_message("user", user_text, conversation_id=conversation_id)
        task = self.memory.create_task(title=user_text[:72], description=user_text)
        cancel_ev = threading.Event()
        with self._active_tasks_lock:
            self._cancel_events[task["id"]] = cancel_ev

        self._emit("state", {"status": "thinking", "task_id": task["id"], "activity": user_text[:80]})
        self._emit("task_update", task)

        try:
            # 1. Check fast deterministic local execution first for instant desktop commands
            handled, local_reply, local_steps = self._try_local_command(user_text)
            if handled:
                self.memory.update_task(task["id"], status="completed", steps=local_steps, result=local_reply)
                self.memory.add_message("assistant", local_reply, conversation_id=conversation_id)
                self._emit("task_update", self.memory.get_task(task["id"]) or {})
                self._emit("state", {"status": "idle", "task_id": None, "activity": ""})
                return {"ok": True, "reply": local_reply, "mood": self.current_mood_info, "task": self.memory.get_task(task["id"])}

            # 2. Check privacy mode / external AI allowance
            provider, model, api_key, base_url = self._get_provider_credentials(settings)
            if settings.get("privacy_mode") and provider != "ollama":
                handled_conv, conv_reply = handle_conversational_and_general(
                    user_text,
                    user_name=str(settings.get("user_name", "Sir")),
                    personality_mode=str(settings.get("personality_mode", "charming")),
                    allow_web=False,
                )
                reply = conv_reply if handled_conv else (
                    "Privacy Mode is currently enabled, so I will not send your request to an external cloud AI provider. "
                    "You can still use local desktop automation commands, ask about date/time, switch to local Ollama, or disable Privacy Mode."
                )
                self.memory.update_task(task["id"], status="completed", result=reply)
                self.memory.add_message("assistant", reply, conversation_id=conversation_id)
                self._emit("task_update", self.memory.get_task(task["id"]) or {})
                self._emit("state", {"status": "idle", "task_id": None, "activity": ""})
                return {"ok": True, "reply": reply, "mood": self.current_mood_info, "task": self.memory.get_task(task["id"])}

            if not api_key and provider != "ollama":
                m_study = re.match(
                    r"^(?:explain|teach\s+me|study)\s+(.+)$", user_text.strip(), flags=re.IGNORECASE
                ) or re.match(r"^(.+?)\s+(?:samjhao|padhao|explain\s+karo)$", user_text.strip(), flags=re.IGNORECASE)
                if settings.get("study_mode") or m_study:
                    topic = m_study.group(1).strip() if m_study else user_text.strip()
                    st_res = explain_study_topic_offline(topic)
                    if st_res.get("ok"):
                        self.memory.update_task(
                            task["id"],
                            status="completed",
                            steps=[{"step": f"Study Mode: {st_res['topic']}", "status": "done"}],
                            result=st_res["explanation"],
                        )
                        self.memory.add_message("assistant", st_res["explanation"], conversation_id=conversation_id)
                        self._emit("task_update", self.memory.get_task(task["id"]) or {})
                        self._emit("state", {"status": "idle", "task_id": None, "activity": ""})
                        return {"ok": True, "reply": st_res["explanation"], "mood": self.current_mood_info, "task": self.memory.get_task(task["id"])}

                handled_conv, conv_reply = handle_conversational_and_general(
                    user_text,
                    user_name=str(settings.get("user_name", "Sir")),
                    personality_mode=str(settings.get("personality_mode", "charming")),
                    allow_web=True,
                )
                if handled_conv:
                    self.memory.update_task(
                        task["id"],
                        status="completed",
                        steps=[{"step": "Conversational & Live Knowledge Engine", "status": "done"}],
                        result=conv_reply,
                    )
                    self.memory.add_message("assistant", conv_reply, conversation_id=conversation_id)
                    self._emit("task_update", self.memory.get_task(task["id"]) or {})
                    self._emit("state", {"status": "idle", "task_id": None, "activity": ""})
                    return {"ok": True, "reply": conv_reply, "mood": self.current_mood_info, "task": self.memory.get_task(task["id"])}

                reply = (
                    f"Sir, itna deep conversation ya custom task samajhne ke liye '{provider}' API key add karni hogi "
                    f"(top bar mein 'Add AI Key' -> encrypted vault). Tab tak aap mujhse date/time, weather, math, jokes, "
                    f"general questions, playful flirting, aur desktop commands poochh sakte hain!"
                )
                self.memory.update_task(task["id"], status="needs_config", result=reply)
                self.memory.add_message("assistant", reply, conversation_id=conversation_id)
                self._emit("task_update", self.memory.get_task(task["id"]) or {})
                self._emit("state", {"status": "idle", "task_id": None, "activity": ""})
                return {"ok": False, "needs_api_key": True, "reply": reply, "mood": self.current_mood_info, "task": self.memory.get_task(task["id"])}

            # 3. Run multi-step LLM agent loop
            reply, steps = self._run_llm_loop(
                provider=provider,
                model=model,
                api_key=api_key or "ollama",
                base_url=base_url,
                settings=settings,
                conversation_id=conversation_id,
                task_id=task["id"],
                cancel_ev=cancel_ev,
            )

            status = "cancelled" if cancel_ev.is_set() else "completed"
            self.memory.update_task(task["id"], status=status, steps=steps, result=reply)
            self.memory.add_message("assistant", reply, conversation_id=conversation_id)
            self._emit("task_update", self.memory.get_task(task["id"]) or {})
            self._emit("state", {"status": "idle", "task_id": None, "activity": ""})
            return {"ok": True, "reply": reply, "task": self.memory.get_task(task["id"])}

        except Exception as exc:
            err = f"Error processing request: {exc}"
            self.memory.update_task(task["id"], status="failed", error=str(exc))
            self.memory.add_message("assistant", err, conversation_id=conversation_id)
            self._emit("task_update", self.memory.get_task(task["id"]) or {})
            self._emit("state", {"status": "idle", "task_id": None, "activity": ""})
            return {"ok": False, "reply": err, "error": str(exc), "task": self.memory.get_task(task["id"])}
        finally:
            with self._active_tasks_lock:
                self._cancel_events.pop(task["id"], None)

    def _maybe_capture_vision_frame(self, settings: dict[str, Any], user_text: str) -> dict[str, Any] | None:
        if not self.tools.skydive or settings.get("privacy_mode"):
            return None
        low = user_text.lower()
        wants_vision = bool(settings.get("skydive_enabled")) or any(
            k in low
            for k in (
                "screen",
                "skydive",
                "click",
                "guide",
                "highlight",
                "look at",
                "see my",
                "what is this",
                "ye kya",
                "fix this",
                "error on",
            )
        )
        if not wants_vision:
            return None
        frame = self.tools.skydive.capture_screen_frame()
        return frame if frame.get("ok") else None

    def _run_llm_loop(
        self,
        *,
        provider: str,
        model: str,
        api_key: str,
        base_url: str | None,
        settings: dict[str, Any],
        conversation_id: str,
        task_id: str,
        cancel_ev: threading.Event,
    ) -> tuple[str, list[dict[str, Any]]]:
        system_prompt = self._build_system_prompt(settings)
        history = self.memory.get_recent_messages(conversation_id=conversation_id, limit=16)
        steps: list[dict[str, Any]] = []
        last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
        vision_frame = self._maybe_capture_vision_frame(settings, last_user)
        max_tokens = 900 if settings.get("study_mode") else 420

        try:
            if provider == "gemini":
                return self._loop_gemini(api_key, model, system_prompt, history, task_id, cancel_ev, steps, vision_frame, max_tokens)
            if provider == "anthropic":
                return self._loop_anthropic(api_key, model, system_prompt, history, task_id, cancel_ev, steps, vision_frame, max_tokens)
            return self._loop_openai(api_key, model, base_url, system_prompt, history, task_id, cancel_ev, steps, vision_frame, max_tokens)
        finally:
            if self.tools.skydive:
                self.tools.skydive.overlay.clear()

    def _record_step(self, task_id: str, steps: list[dict[str, Any]], label: str, status: str) -> None:
        steps.append({"step": label, "status": status})
        self.memory.update_task(task_id, steps=steps)
        self._emit("task_update", self.memory.get_task(task_id) or {})

    def _loop_gemini(
        self,
        api_key: str,
        model: str,
        system_prompt: str,
        history: list[dict[str, Any]],
        task_id: str,
        cancel_ev: threading.Event,
        steps: list[dict[str, Any]],
        vision_frame: dict[str, Any] | None = None,
        max_tokens: int = 420,
    ) -> tuple[str, list[dict[str, Any]]]:
        from google import genai
        from google.genai import types

        cache_key = ("gemini", api_key, None)
        client = self._client_cache.get(cache_key)
        if client is None:
            client = genai.Client(api_key=api_key)
            self._client_cache[cache_key] = client

        contents: list[Any] = []
        for idx, msg in enumerate(history):
            role = "model" if msg["role"] == "assistant" else "user"
            parts = [types.Part.from_text(text=msg["content"])]
            if vision_frame and idx == len(history) - 1 and role == "user":
                parts.append(types.Part.from_bytes(data=vision_frame["jpeg_bytes"], mime_type="image/jpeg"))
            contents.append(types.Content(role=role, parts=parts))

        tool_decl = types.Tool(function_declarations=self.tools.get_gemini_declarations())

        def _make_config(target_model: str) -> types.GenerateContentConfig:
            thinking = (
                types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)
                if "gemini-3" in target_model
                else types.ThinkingConfig(thinking_budget=0)
            )
            return types.GenerateContentConfig(
                system_instruction=system_prompt,
                tools=[tool_decl],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                thinking_config=thinking,
                max_output_tokens=max_tokens,
            )

        candidate_models = [model] + [
            m for m in ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash") if m != model
        ]
        active_model = model

        for _ in range(14):
            if cancel_ev.is_set():
                return "Task stopped as requested.", steps
            resp = None
            last_exc: Exception | None = None
            for cand in candidate_models:
                try:
                    resp = client.models.generate_content(model=cand, contents=contents, config=_make_config(cand))
                    active_model = cand
                    candidate_models = [cand]
                    break
                except Exception as exc:
                    last_exc = exc
                    msg_err = str(exc)
                    if "thinking" in msg_err.lower() and "400" in msg_err:
                        # Retry once without thinking_config if an older/custom model rejects it
                        resp = client.models.generate_content(
                            model=cand,
                            contents=contents,
                            config=types.GenerateContentConfig(
                                system_instruction=system_prompt,
                                tools=[tool_decl],
                                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                                max_output_tokens=max_tokens,
                            ),
                        )
                        active_model = cand
                        candidate_models = [cand]
                        break
                    if "404" in msg_err or "NOT_FOUND" in msg_err:
                        continue
                    raise
            if resp is None:
                raise last_exc or RuntimeError(f"No supported Gemini model available (tried {model}).")
            if active_model != model:
                self.memory.update_settings({"llm_model": active_model})
                model = active_model
            fcalls = getattr(resp, "function_calls", None) or []
            if not fcalls:
                return (resp.text or "Done.").strip(), steps

            if resp.candidates and resp.candidates[0].content:
                contents.append(resp.candidates[0].content)

            fn_parts = []
            for fc in fcalls:
                if cancel_ev.is_set():
                    return "Task stopped as requested.", steps
                fname = fc.name
                fargs = dict(fc.args or {})
                self._emit("state", {"status": "thinking", "task_id": task_id, "activity": f"Running {fname}"})
                result = self.tools.execute(fname, fargs)
                self._record_step(task_id, steps, f"{fname}({json.dumps(fargs)[:80]})", "done" if result.get("ok") else "failed")
                fn_parts.append(types.Part.from_function_response(name=fname, response=result))
            contents.append(types.Content(role="user", parts=fn_parts))

        return "Completed multi-step execution.", steps

    def _loop_openai(
        self,
        api_key: str,
        model: str,
        base_url: str | None,
        system_prompt: str,
        history: list[dict[str, Any]],
        task_id: str,
        cancel_ev: threading.Event,
        steps: list[dict[str, Any]],
        vision_frame: dict[str, Any] | None = None,
        max_tokens: int = 420,
    ) -> tuple[str, list[dict[str, Any]]]:
        from openai import OpenAI

        cache_key = ("openai", api_key, base_url)
        client = self._client_cache.get(cache_key)
        if client is None:
            client = OpenAI(api_key=api_key, base_url=base_url) if base_url else OpenAI(api_key=api_key)
            self._client_cache[cache_key] = client
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for idx, msg in enumerate(history):
            if vision_frame and idx == len(history) - 1 and msg["role"] == "user":
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": msg["content"]},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{vision_frame['base64']}"}},
                        ],
                    }
                )
            else:
                messages.append({"role": msg["role"], "content": msg["content"]})

        tools = self.tools.get_openai_schemas()
        for _ in range(14):
            if cancel_ev.is_set():
                return "Task stopped as requested.", steps
            resp = client.chat.completions.create(model=model, messages=messages, tools=tools)
            choice = resp.choices[0].message
            if not choice.tool_calls:
                return (choice.content or "Done.").strip(), steps

            messages.append(choice.model_dump(exclude_none=True))
            for tc in choice.tool_calls:
                if cancel_ev.is_set():
                    return "Task stopped as requested.", steps
                fname = tc.function.name
                try:
                    fargs = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    fargs = {}
                self._emit("state", {"status": "thinking", "task_id": task_id, "activity": f"Running {fname}"})
                result = self.tools.execute(fname, fargs)
                self._record_step(task_id, steps, f"{fname}({json.dumps(fargs)[:80]})", "done" if result.get("ok") else "failed")
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result),
                    }
                )
        return "Completed multi-step execution.", steps

    def _loop_anthropic(
        self,
        api_key: str,
        model: str,
        system_prompt: str,
        history: list[dict[str, Any]],
        task_id: str,
        cancel_ev: threading.Event,
        steps: list[dict[str, Any]],
        vision_frame: dict[str, Any] | None = None,
        max_tokens: int = 420,
    ) -> tuple[str, list[dict[str, Any]]]:
        import anthropic

        cache_key = ("anthropic", api_key, None)
        client = self._client_cache.get(cache_key)
        if client is None:
            client = anthropic.Anthropic(api_key=api_key)
            self._client_cache[cache_key] = client
        messages: list[dict[str, Any]] = []
        for idx, m in enumerate(history):
            if vision_frame and idx == len(history) - 1 and m["role"] == "user":
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": m["content"]},
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/jpeg",
                                    "data": vision_frame["base64"],
                                },
                            },
                        ],
                    }
                )
            else:
                messages.append({"role": m["role"], "content": m["content"]})
        tools = self.tools.get_anthropic_schemas()

        for _ in range(14):
            if cancel_ev.is_set():
                return "Task stopped as requested.", steps
            resp = client.messages.create(
                model=model,
                max_tokens=1500,
                system=system_prompt,
                messages=messages,
                tools=tools,
            )
            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            if not tool_uses:
                texts = [b.text for b in resp.content if b.type == "text"]
                return ("\n".join(texts) or "Done.").strip(), steps

            messages.append({"role": "assistant", "content": resp.content})
            tool_results = []
            for tu in tool_uses:
                if cancel_ev.is_set():
                    return "Task stopped as requested.", steps
                self._emit("state", {"status": "thinking", "task_id": task_id, "activity": f"Running {tu.name}"})
                result = self.tools.execute(tu.name, dict(tu.input or {}))
                self._record_step(task_id, steps, f"{tu.name}", "done" if result.get("ok") else "failed")
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tu.id,
                        "content": json.dumps(result),
                    }
                )
            messages.append({"role": "user", "content": tool_results})
        return "Completed multi-step execution.", steps
