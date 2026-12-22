"""Interruptible natural female Text-to-Speech using Edge Neural Voices with offline SAPI fallback."""

from __future__ import annotations

import asyncio
import re
import threading
from typing import Any, Callable

import miniaudio
import numpy as np
import sounddevice as sd


_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_HINGLISH_HINT_RE = re.compile(
    r"\b(?:main|tum|aap|hoon|hai|hain|kya|karo|karna|pyaar|dil|khush|subah|shaam|baat|"
    r"theek|nahi|haan|mera|meri|mere|tumhare|aapke|khaas|batao|suno|achha|bohot|bahut|"
    r"chalein|chalo|laga|khol|band|bhej|raha|rahi|liye|saath|yaad|udaas|muskur)\b",
    re.IGNORECASE,
)
_MARKDOWN_CLEAN_RE = re.compile(r"[`*#_~>|]")


class InterruptibleTTS:
    """Plays natural neural speech and supports instant mid-sentence interruption."""

    def __init__(
        self,
        on_state: Callable[[str, float], None] | None = None,
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        self.on_state = on_state
        self.on_finished = on_finished
        self._stop_event = threading.Event()
        self._speaking_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.is_speaking = False

    def _clean_text(self, text: str) -> str:
        clean = _MARKDOWN_CLEAN_RE.sub(" ", text)
        clean = re.sub(r"https?://\S+", "link", clean)
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean[:1200]

    def _choose_voice(self, text: str, voice_en: str, voice_hi: str) -> str:
        if _DEVANAGARI_RE.search(text) or _HINGLISH_HINT_RE.search(text):
            return voice_hi
        return voice_en

    def _detect_emotion_prosody(self, text: str, base_rate: str) -> tuple[str, str]:
        """Tune Edge TTS pitch and rate subtly to convey warmth, sweetness, empathy, or excitement."""
        low = text.lower()
        if any(w in low for w in ("sorry", "stress", "tired", "thak", "udaas", "sad", "take care", "breathe", "relax", "samajh sakti", "थक", "उदास", "परेशान")):
            return "-2%", "-2Hz"
        if any(w in low for w in ("ख़बरदार", "खबरदार", "डाँट", "चुपचाप", "khabardar", "daant")):
            return "+4%", "+2Hz"
        if any(w in low for w in ("!", "aww", "haha", "blush", "charm", "awesome", "great", "amazing", "ready", "chalein", "date")):
            return "+6%", "+3Hz"
        if any(w in low for w in ("pyaar", "khaas", "jaan", "sweet", "dil", "miss", "प्यार", "ख़ास", "खास", "दिल", "मुस्कान", "अच्छा लगा", "पसंद")):
            return "+2%", "+3Hz"
        return base_rate, "+2Hz"

    def stop(self) -> None:
        """Immediately halt active speech synthesis/playback."""
        self._stop_event.set()

    def speak(
        self,
        text: str,
        *,
        engine: str = "edge",
        voice_en: str = "en-IN-NeerjaNeural",
        voice_hi: str = "hi-IN-SwaraNeural",
        rate: str = "+4%",
    ) -> None:
        clean = self._clean_text(text)
        if not clean:
            return
        self.stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._speak_worker,
            args=(clean, engine, voice_en, voice_hi, rate),
            name="SRASTI-TTS",
            daemon=True,
        )
        self._thread.start()

    def _emit(self, state: str, level: float = 0.0) -> None:
        if self.on_state:
            self.on_state(state, level)

    def _speak_worker(
        self,
        text: str,
        engine: str,
        voice_en: str,
        voice_hi: str,
        rate: str,
    ) -> None:
        with self._speaking_lock:
            self.is_speaking = True
            self._emit("speaking", 0.25)
            try:
                if engine == "edge":
                    dyn_rate, dyn_pitch = self._detect_emotion_prosody(text, rate)
                    ok = self._play_edge_tts(
                        text, self._choose_voice(text, voice_en, voice_hi), dyn_rate, dyn_pitch
                    )
                    if ok:
                        return
                self._play_sapi_fallback(text)
            finally:
                self.is_speaking = False
                self._emit("idle", 0.0)
                if self.on_finished:
                    self.on_finished()

    def _play_edge_tts(self, text: str, voice: str, rate: str, pitch: str = "+0Hz") -> bool:
        try:
            import edge_tts

            async def _synth() -> bytes:
                comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
                chunks: list[bytes] = []
                async for item in comm.stream():
                    if self._stop_event.is_set():
                        break
                    if item["type"] == "audio":
                        chunks.append(item["data"])
                return b"".join(chunks)

            audio_bytes = asyncio.run(_synth())
            if self._stop_event.is_set() or not audio_bytes:
                return self._stop_event.is_set()

            decoded = miniaudio.decode(
                audio_bytes,
                output_format=miniaudio.SampleFormat.SIGNED16,
                nchannels=1,
                sample_rate=24000,
            )
            samples = np.frombuffer(decoded.samples, dtype=np.int16)
            chunk_size = 960  # 40ms at 24kHz

            with sd.OutputStream(samplerate=24000, channels=1, dtype="int16") as stream:
                for idx in range(0, len(samples), chunk_size):
                    if self._stop_event.is_set():
                        break
                    block = samples[idx : idx + chunk_size]
                    rms = float(np.sqrt(np.mean(block.astype(np.float32) ** 2)) / 32768.0)
                    self._emit("speaking", min(1.0, rms * 3.2))
                    stream.write(block.reshape(-1, 1))
            return True
        except Exception:
            return False

    def _play_sapi_fallback(self, text: str) -> None:
        try:
            import pyttsx3

            engine = pyttsx3.init()
            voices = engine.getProperty("voices")
            for v in voices:
                if "zira" in v.name.lower() or "female" in v.name.lower():
                    engine.setProperty("voice", v.id)
                    break
            engine.setProperty("rate", 178)
            engine.say(text)
            engine.runAndWait()
        except Exception:
            pass
