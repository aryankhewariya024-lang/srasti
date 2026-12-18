# SRASTI — Personal AI Desktop Agent

**SRASTI** is a modular, voice-enabled, JARVIS-inspired personal AI desktop agent for Windows 11.

## Features Implemented
- **JARVIS HUD Desktop Application**: Native Windows Edge WebView2 desktop window (`pywebview`) + React 18 frontend + 60fps reactive Canvas AI Core Orb + System Tray (`pystray`).
- **Voice & Conversation (English, Hindi, Hinglish)**:
  - Wake word (`"Hey SRASTI"`) & continuous VAD listening (`sounddevice` + `SpeechRecognition`).
  - Global Push-to-Talk hotkey (`Ctrl+Shift+Space`) and UI Push-to-Talk button.
  - Natural female neural TTS (`edge-tts` `en-IN-NeerjaNeural` / `hi-IN-SwaraNeural`) with offline Windows SAPI fallback (`Microsoft Zira Desktop`) and instant mid-sentence speech interruption.
- **Windows Desktop Control**:
  - Open/close apps (`chrome`, `edge`, `notepad`, `vscode`, Start Menu shortcuts), open websites, web search & page fetching.
  - Volume (`pycaw`), Brightness (WMI), Media Playback, Screenshots (`mss`), Screen OCR (`rapidocr-onnxruntime`), Document reading (`.txt`, `.md`, code, `.pdf`), File search, and Downloads folder organizer.
  - Confirmation Gate for sensitive/destructive operations (deleting files, closing apps, typing text, sending messages).
- **AI Brain & Autonomous Agent**:
  - Multi-provider LLM tool-calling engine (`Gemini`, `OpenAI`, `Groq`, `Anthropic`, or local offline `Ollama`) + instant deterministic local command parser.
  - Background autonomous scheduler (reminders, morning notification briefing, periodic Downloads organizer, unfinished task reminders, low battery & high CPU monitor).
- **Persistent SQLite Memory & Encrypted Vault**:
  - View, add, search, delete, and export long-term memories.
  - Secrets encrypted on disk via `Fernet` + Windows Credential Manager (`keyring`) + Windows DPAPI (`CryptProtectData`). Never stores plain-text keys or passwords.
- **Optional Integrations**:
  - Gmail & Google Calendar (Google OAuth 2.0), Telegram (Bot API), WhatsApp & Instagram (Authorized Browser Session or official Meta API).

## Quick Start
1. Double-click `launch_srasti.bat`, or run in PowerShell:
   ```powershell
   cd C:\Users\Aryan\.gemini\antigravity\scratch\srasti
   .venv\Scripts\python.exe main.py
   ```
2. Open **Settings & Vault** inside the HUD to add your **Gemini / OpenAI / Groq / Anthropic API key** (stored encrypted), or select **Ollama** for local offline models.
3. Optional: Enable **Start Automatically with Windows** in Settings.
