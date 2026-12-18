"""Wake-word, Push-to-Talk, 1-click Talk Now, and Hindi/English/Hinglish Speech-to-Text listener."""

from __future__ import annotations

import io
import re
import threading
import time
import wave
from typing import Any, Callable

import numpy as np
import sounddevice as sd
import speech_recognition as sr


_WAKE_VARIANTS = (
    "hey srasti",
    "hi srasti",
    "ok srasti",
    "a srasti",
    "hey srishti",
    "hey shrishti",
    "hey swasti",
    "hey sasti",
    "hey shasti",
    "hey saraswati",
    "srasti",
    "srishti",
    "shrishti",
    "swasti",
    "sasti",
    "saraswati",
)


class VoiceListener:
    """Captures microphone audio with adaptive VAD, gain normalization, and STT dispatch."""

    def __init__(
        self,
        on_transcript: Callable[[str], None],
        on_mic_level: Callable[[float, str], None] | None = None,
        on_voice_status: Callable[[str], None] | None = None,
        get_settings: Callable[[], dict[str, Any]] | None = None,
        on_interrupt_tts: Callable[[], None] | None = None,
        is_tts_speaking: Callable[[], bool] | None = None,
    ) -> None:
        self.on_transcript = on_transcript
        self.on_mic_level = on_mic_level
        self.on_voice_status = on_voice_status
        self.get_settings = get_settings
        self.on_interrupt_tts = on_interrupt_tts
        self.is_tts_speaking = is_tts_speaking

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._recognizer = sr.Recognizer()
        self._sample_rate = 16000
        self._paused = False
        self._ptt_active = False
        self._listen_once_until = 0.0
        self._ptt_frames: list[np.ndarray] = []
        self._followup_until = 0.0
        self._last_level_emit = 0.0
        self.last_status = "Initializing microphone..."
        self.available = self._check_mic_available()

    def _set_status(self, msg: str) -> None:
        self.last_status = msg
        if self.on_voice_status:
            self.on_voice_status(msg)

    def _check_mic_available(self) -> bool:
        try:
            devices = sd.query_devices()
            return any(d.get("max_input_channels", 0) > 0 for d in devices)
        except Exception:
            return False

    def is_paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self._set_status("Microphone paused" if paused else "Ready — say 'Hey SRASTI' or click Talk Now")

    def open_followup_window(self, seconds: float = 45.0) -> None:
        self._followup_until = time.monotonic() + seconds

    def trigger_listen_once(self, seconds: float = 10.0) -> None:
        """Listen for one command immediately without requiring the wake word."""
        if self.on_interrupt_tts:
            self.on_interrupt_tts()
        self._paused = False
        self._listen_once_until = time.monotonic() + seconds
        self._set_status("Listening for your command...")

    def start_ptt(self) -> None:
        if self.on_interrupt_tts:
            self.on_interrupt_tts()
        self._paused = False
        self._ptt_frames = []
        self._ptt_active = True
        self._set_status("Recording (Push-to-Talk)...")

    def stop_ptt(self) -> None:
        if not self._ptt_active:
            return
        self._ptt_active = False
        frames = list(self._ptt_frames)
        self._ptt_frames = []
        if frames:
            audio = np.concatenate(frames, axis=0)
            self._set_status("Transcribing...")
            threading.Thread(
                target=self._transcribe_and_dispatch,
                args=(audio, True),
                daemon=True,
            ).start()
        else:
            self._set_status("No audio captured — hold button or click 'Talk Now'")

    def start(self) -> None:
        if not self.available:
            self._set_status("No microphone input device found")
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._capture_loop, name="SRASTI-Voice", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _capture_loop(self) -> None:
        block_size = 1600  # 100ms at 16kHz
        speech_frames: list[np.ndarray] = []
        in_speech = False
        silence_blocks = 0
        noise_floor = 0.002
        was_tts_speaking = False
        echo_cooldown_until = 0.0
        barge_in_streak = 0

        while not self._stop_event.is_set():
            try:
                with sd.InputStream(
                    samplerate=self._sample_rate,
                    channels=1,
                    dtype="int16",
                    blocksize=block_size,
                ) as stream:
                    self.available = True
                    self._set_status("Ready — say 'Hey SRASTI' or click Talk Now")
                    while not self._stop_event.is_set():
                        data, _ = stream.read(block_size)
                        mono = data[:, 0].copy()
                        rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)) / 32768.0)

                        settings = self.get_settings() if self.get_settings else {}
                        voice_on = bool(settings.get("voice_enabled", True))
                        privacy_on = bool(settings.get("privacy_mode", False))
                        barge_in_enabled = bool(settings.get("voice_barge_in", False))
                        tts_speaking = bool(self.is_tts_speaking()) if self.is_tts_speaking else False
                        listen_once_active = time.monotonic() <= self._listen_once_until

                        now = time.monotonic()
                        if was_tts_speaking and not tts_speaking:
                            echo_cooldown_until = now + 0.5
                        was_tts_speaking = tts_speaking

                        if now - self._last_level_emit >= 0.08 and self.on_mic_level:
                            self._last_level_emit = now
                            mode = (
                                "ptt"
                                if (self._ptt_active or listen_once_active)
                                else ("paused" if (self._paused or not voice_on or privacy_on) else "listening")
                            )
                            self.on_mic_level(min(1.0, rms * 18.0), mode)

                        if self._ptt_active:
                            self._ptt_frames.append(mono)
                            continue

                        if self._paused or not voice_on or privacy_on:
                            speech_frames.clear()
                            in_speech = False
                            silence_blocks = 0
                            barge_in_streak = 0
                            continue

                        # Guard against speaker-to-mic acoustic echo while SRASTI is speaking
                        if tts_speaking or now < echo_cooldown_until:
                            speech_frames.clear()
                            in_speech = False
                            silence_blocks = 0
                            if tts_speaking and barge_in_enabled and rms >= 0.09:
                                barge_in_streak += 1
                                if barge_in_streak >= 3 and self.on_interrupt_tts:
                                    barge_in_streak = 0
                                    self.on_interrupt_tts()
                            else:
                                barge_in_streak = 0
                            continue

                        # Adaptive speech threshold clamped so noisy apps never lock out the mic
                        speech_threshold = max(0.0045, min(0.012, noise_floor * 2.6))
                        if not in_speech:
                            noise_floor = max(0.001, noise_floor * 0.94 + min(rms, 0.007) * 0.06)

                        if rms >= speech_threshold:
                            if not in_speech:
                                in_speech = True
                                silence_blocks = 0
                                self._set_status("Hearing speech...")
                            speech_frames.append(mono)
                            if len(speech_frames) > 120:
                                segment = np.concatenate(speech_frames, axis=0)
                                speech_frames.clear()
                                in_speech = False
                                bypass = time.monotonic() <= self._listen_once_until
                                self._listen_once_until = 0.0
                                self._set_status("Transcribing...")
                                threading.Thread(
                                    target=self._transcribe_and_dispatch,
                                    args=(segment, bypass),
                                    daemon=True,
                                ).start()
                        elif in_speech:
                            speech_frames.append(mono)
                            silence_blocks += 1
                            if silence_blocks >= 6:  # ~0.6s silence for snappy turnaround
                                if len(speech_frames) >= 4:  # >= 0.4s audio
                                    segment = np.concatenate(speech_frames, axis=0)
                                    bypass = time.monotonic() <= self._listen_once_until
                                    self._listen_once_until = 0.0
                                    self._set_status("Transcribing...")
                                    threading.Thread(
                                        target=self._transcribe_and_dispatch,
                                        args=(segment, bypass),
                                        daemon=True,
                                    ).start()
                                else:
                                    self._set_status("Ready — say 'Hey SRASTI' or click Talk Now")
                                speech_frames.clear()
                                in_speech = False
                                silence_blocks = 0
            except Exception as exc:
                speech_frames.clear()
                in_speech = False
                silence_blocks = 0
                self._set_status(f"Reconnecting microphone... ({exc})")
                self._stop_event.wait(1.2)

    def _normalize_audio(self, samples: np.ndarray) -> np.ndarray:
        """Boost quiet microphone recordings for cleaner STT accuracy."""
        arr = samples.astype(np.float32)
        peak = float(np.max(np.abs(arr))) if arr.size else 0.0
        if 50.0 < peak < 16000.0:
            gain = min(12.0, 18000.0 / peak)
            arr = np.clip(arr * gain, -32767.0, 32767.0)
        return arr.astype(np.int16)

    def _pcm_to_wav_bytes(self, samples: np.ndarray) -> bytes:
        normalized = self._normalize_audio(samples)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self._sample_rate)
            wf.writeframes(normalized.tobytes())
        return buf.getvalue()

    def _transcribe_and_dispatch(self, samples: np.ndarray, bypass_wake_word: bool) -> None:
        settings = self.get_settings() if self.get_settings else {}
        lang = str(settings.get("stt_language", "en-IN"))
        wav_bytes = self._pcm_to_wav_bytes(samples)
        audio_data = sr.AudioData(wav_bytes, self._sample_rate, 2)

        text = ""
        try:
            text = self._recognizer.recognize_google(audio_data, language=lang).strip()
        except sr.UnknownValueError:
            self._set_status("Didn't catch that — try speaking closer or click Talk Now")
            return
        except sr.RequestError as exc:
            self._set_status(f"Speech recognition network error: {exc}")
            return
        except Exception as exc:
            self._set_status(f"STT error: {exc}")
            return

        if not text:
            self._set_status("Ready — say 'Hey SRASTI' or click Talk Now")
            return

        wake_enabled = bool(settings.get("wake_word_enabled", True))
        in_followup = time.monotonic() <= self._followup_until
        if not bypass_wake_word and wake_enabled and not in_followup:
            low = text.lower()
            matched = next((w for w in _WAKE_VARIANTS if w in low), None)
            if not matched:
                self._set_status(f"Heard \"{text}\" (say 'Hey SRASTI' first or click Talk Now)")
                return
            cleaned = re.sub(
                r"^(?:hey\s+|hi\s+|ok\s+|a\s+)?(?:srasti|srishti|shrishti|swasti|sasti|shasti|saraswati)[,\s:]*",
                "",
                text,
                flags=re.IGNORECASE,
            ).strip()
            if not cleaned:
                self.open_followup_window(45.0)
                self._set_status("Active follow-up window (45s)")
                self.on_transcript("Hey SRASTI")
                return
            text = cleaned

        self.open_followup_window(45.0)
        self._set_status(f"Heard: \"{text}\"")
        self.on_transcript(text)
