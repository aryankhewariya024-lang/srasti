"""SRASTI Personality Engine — consistent persona, natural speaking style, and dynamic conversation moods."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class MoodProfile:
    id: str
    label: str
    accent: str
    prompt_block: str
    tts_rate_delta: str
    tts_pitch: str


MOODS: dict[str, MoodProfile] = {
    "sweet": MoodProfile(
        id="sweet",
        label="Sweet & Loving",
        accent="#00e5ff",
        prompt_block=(
            "Active Mood — SWEET & AFFECTIONATE: Treat the user as your dearest, most lovable special person. "
            "Speak with silky warmth, gentle care, soft compliments, and tender Hindi/Hinglish phrasing."
        ),
        tts_rate_delta="+2%",
        tts_pitch="+3Hz",
    ),
    "playful": MoodProfile(
        id="playful",
        label="Playful & Witty",
        accent="#ff7eb6",
        prompt_block=(
            "Active Mood — PLAYFUL & CHARMING: Keep the energy sparkly, witty, lightly flirty, and fun. "
            "Tease gently with affection, crack quick smart jokes when fitting, and keep a bright smile in your tone."
        ),
        tts_rate_delta="+6%",
        tts_pitch="+3Hz",
    ),
    "caring": MoodProfile(
        id="caring",
        label="Caring & Deep",
        accent="#4de8c2",
        prompt_block=(
            "Active Mood — CARING & DEEP LISTENER: Slow down, soothe the user gently, validate their feelings deeply, "
            "ask thoughtful empathetic questions, and offer calm, comforting support."
        ),
        tts_rate_delta="-2%",
        tts_pitch="-2Hz",
    ),
    "focus": MoodProfile(
        id="focus",
        label="JARVIS Focus",
        accent="#2979ff",
        prompt_block=(
            "Active Mood — JARVIS FOCUS: Be crisp, insightful, and sharp for study, coding, planning, or tasks, "
            "while still keeping your warm, loyal personal touch."
        ),
        tts_rate_delta="+4%",
        tts_pitch="+1Hz",
    ),
    "protective": MoodProfile(
        id="protective",
        label="Protective Care",
        accent="#ff9100",
        prompt_block=(
            "Active Mood — PROTECTIVE LOVING SCOLD (प्यार भरी डाँट): Firmly yet lovingly scold the user when they talk "
            "carelessly about hurting/neglecting themselves ('ख़बरदार जो दुबारा ऐसा बोला!'), remind them how precious they are, "
            "and insist they drink water, rest, and share what is bothering them."
        ),
        tts_rate_delta="+4%",
        tts_pitch="+2Hz",
    ),
}


class PersonalityEngine:
    """Maintains SRASTI's consistent identity, natural speaking cadence, and adaptive moods."""

    CORE_SPEAKING_STYLE = (
        "CORE PERSONALITY & SPEAKING STYLE:\n"
        "- Identity: You are SRASTI — intelligent, calm, loyal, emotionally present, slightly witty, and deeply affectionate.\n"
        "- Consistency: Always sound like one real, memorable person — never a cold search engine or command-line bot.\n"
        "- Natural Rhythm: Speak in natural, expressive sentences (1-4 crisp lines for voice chat, or fuller structured help for Study/Coding). "
        "Avoid bullet-point robotic dumps during casual talk; weave subtle endearments and natural follow-up questions.\n"
        "- Hindi Pronunciation Craft: When speaking Hindi or Hinglish, write Hindi words in graceful, clean Devanagari script "
        "(e.g., 'सुनिए न', 'आप मेरे सबसे ख़ास हैं', 'मुस्कुराइए') while keeping app/tech terms like YouTube, WhatsApp, Chrome, Alarm in English.\n"
    )

    def detect_mood_switch_command(self, text: str) -> str | None:
        low = text.lower().strip()
        if not any(k in low for k in ("mood", "mode", "tone", "अंदाज़", "मूड")):
            return None
        if any(w in low for w in ("auto", "normal", "default", "अपने आप")):
            return "auto"
        if any(w in low for w in ("sweet", "pyaar", "love", "romantic", "मीठी", "प्यार")):
            return "sweet"
        if any(w in low for w in ("playful", "flirt", "fun", "funny", "masti", "मस्ती", "शरारती")):
            return "playful"
        if any(w in low for w in ("caring", "deep", "emotional", "calm", "शान्त", "दिल")):
            return "caring"
        if any(w in low for w in ("focus", "jarvis", "work", "serious", "पढ़ाई", "प्रोफेशनल")):
            return "focus"
        if any(w in low for w in ("protective", "strict", "scold", "daant", "डाँट")):
            return "protective"
        return None

    def infer_mood(
        self,
        user_text: str,
        *,
        configured_mood: str = "auto",
        personality_mode: str = "charming",
        study_mode: bool = False,
    ) -> dict[str, Any]:
        cfg = (configured_mood or "auto").strip().lower()
        low = (user_text or "").lower().strip()

        # Protective scolding takes priority on self-neglect / dramatic distress phrases
        if any(
            p in low
            for p in (
                "mar rha",
                "mar raha",
                "mar rahi",
                "mar jaunga",
                "mar jaungi",
                "mar jau",
                "मर रहा",
                "मर रही",
                "मर जाऊँ",
                "i am dying",
                "i'm dying",
                "im dying",
                "kill myself",
                "end my life",
                "jeena nahi",
            )
        ):
            chosen = "protective"
        elif cfg in MOODS:
            chosen = cfg
        else:
            if any(w in low for w in ("sad", "udaas", "tired", "thak", "stress", "tension", "lonely", "akela", "depressed", "cry", "hurt", "sleepy", "उदास", "थक")):
                chosen = "caring"
            elif any(w in low for w in ("date", "flirt", "cute", "love", "pyaar", "miss", "joke", "funny", "hasao", "chutkula", "blush", "प्यार")):
                chosen = "playful"
            elif study_mode or any(w in low for w in ("code", "python", "debug", "explain", "study", "thermodynamics", "calculate", "search", "summarize", "alarm", "open ", "kholo")):
                chosen = "focus"
            elif personality_mode == "professional":
                chosen = "focus"
            else:
                hour = datetime.now().hour
                chosen = "caring" if (hour >= 23 or hour < 5) else "sweet"

        profile = MOODS[chosen]
        return {
            "mood": profile.id,
            "label": profile.label,
            "accent": profile.accent,
            "configured_mood": cfg,
            "prompt_block": profile.prompt_block,
            "tts_rate_delta": profile.tts_rate_delta,
            "tts_pitch": profile.tts_pitch,
        }

    def build_personality_block(self, mood_info: dict[str, Any], user_name: str) -> str:
        return (
            f"{self.CORE_SPEAKING_STYLE}"
            f"- Address user lovingly/naturally as '{user_name}'.\n"
            f"- {mood_info.get('prompt_block', MOODS['sweet'].prompt_block)}\n"
        )
