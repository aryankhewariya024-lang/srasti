"""Unified tool registry and confirmation-gated execution for SRASTI."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from srasti.agent.conversational import fetch_weather_forecast
from srasti.agent.study import explain_study_topic_offline, search_book_or_notes
from srasti.automation.confirmations import ConfirmationGate
from srasti.automation.web import fetch_webpage_text, search_web
from srasti.automation.windows import WindowsController
from srasti.memory.store import MemoryStore


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., dict[str, Any]]
    sensitive: bool = False
    confirmation_template: str = ""


class ToolRegistry:
    """Exposes desktop, web, memory, social, and scheduling tools to the AI brain."""

    def __init__(
        self,
        windows: WindowsController,
        memory: MemoryStore,
        confirmations: ConfirmationGate,
        integrations: Any = None,
        skydive: Any = None,
        on_notify: Callable[[str, str, str], None] | None = None,
    ) -> None:
        self.windows = windows
        self.memory = memory
        self.confirmations = confirmations
        self.integrations = integrations
        self.skydive = skydive
        self.on_notify = on_notify
        self._tools: dict[str, ToolSpec] = {}
        self._register_builtin_tools()

    def _register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def _register_builtin_tools(self) -> None:
        self._register(
            ToolSpec(
                name="open_application",
                description="Open a Windows desktop application by name (e.g., whatsapp, instagram, telegram, chrome, edge, notepad, vscode, calculator, explorer, spotify). Prefer this over open_website for desktop apps.",
                parameters={
                    "type": "object",
                    "properties": {
                        "app_name": {"type": "string", "description": "Name of the Windows app to open"}
                    },
                    "required": ["app_name"],
                },
                handler=lambda app_name: self.windows.open_application(app_name),
            )
        )
        self._register(
            ToolSpec(
                name="close_application",
                description="Close a running Windows application or browser tab (e.g., youtube, chrome, notepad).",
                parameters={
                    "type": "object",
                    "properties": {
                        "app_name": {"type": "string", "description": "Name of the app or tab to close"}
                    },
                    "required": ["app_name"],
                },
                handler=lambda app_name: self.windows.close_application(app_name),
                sensitive=False,
            )
        )
        self._register(
            ToolSpec(
                name="get_system_info",
                description="Get current Windows CPU, RAM, disk, battery, active window, volume, and brightness.",
                parameters={"type": "object", "properties": {}},
                handler=lambda: self.windows.get_system_info(),
            )
        )
        self._register(
            ToolSpec(
                name="list_running_apps",
                description="List top running processes on the laptop by memory usage.",
                parameters={
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer", "description": "Max processes to return"}
                    },
                },
                handler=lambda limit=15: {"ok": True, "apps": self.windows.list_running_apps(int(limit))},
            )
        )
        self._register(
            ToolSpec(
                name="set_volume",
                description="Set or adjust Windows master volume (0-100) or mute/unmute.",
                parameters={
                    "type": "object",
                    "properties": {
                        "level": {"type": "integer", "description": "Absolute volume level 0-100"},
                        "delta": {"type": "integer", "description": "Relative change e.g. +10 or -10"},
                        "mute": {"type": "boolean", "description": "Mute (true) or unmute (false)"},
                    },
                },
                handler=lambda level=None, delta=None, mute=None: self.windows.set_volume(
                    level=level, delta=delta, mute=mute
                ),
            )
        )
        self._register(
            ToolSpec(
                name="set_brightness",
                description="Set or adjust laptop screen brightness (0-100).",
                parameters={
                    "type": "object",
                    "properties": {
                        "level": {"type": "integer", "description": "Absolute brightness 0-100"},
                        "delta": {"type": "integer", "description": "Relative change e.g. +15 or -15"},
                    },
                },
                handler=lambda level=None, delta=None: self.windows.set_brightness(level=level, delta=delta),
            )
        )
        self._register(
            ToolSpec(
                name="media_control",
                description="Control media playback: play_pause, next, previous, stop.",
                parameters={
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["play_pause", "next", "previous", "stop"],
                            "description": "Media playback command",
                        }
                    },
                    "required": ["action"],
                },
                handler=lambda action: self.windows.media_control(action),
            )
        )
        self._register(
            ToolSpec(
                name="take_screenshot",
                description="Capture a screenshot of the laptop screen.",
                parameters={"type": "object", "properties": {}},
                handler=lambda: self.windows.take_screenshot(),
            )
        )
        self._register(
            ToolSpec(
                name="see_screen",
                description="Inspect the live Windows desktop: returns active window, screen dimensions, and visible OCR UI elements with (cx, cy) coordinates for clicking.",
                parameters={"type": "object", "properties": {}},
                handler=self._see_screen_handler,
            )
        )
        self._register(
            ToolSpec(
                name="click_text_on_screen",
                description="Locate visible text/button/link on screen via OCR, highlight it with a cyan overlay, and click it.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Visible button/menu/link text to click"},
                        "button": {"type": "string", "enum": ["left", "right"]},
                        "clicks": {"type": "integer", "description": "1 for single click, 2 for double click"},
                    },
                    "required": ["query"],
                },
                handler=lambda query, button="left", clicks=1: (
                    self.skydive.click_text_on_screen(query, button=button, clicks=int(clicks))
                    if self.skydive
                    else {"ok": False, "error": "Skydive controller unavailable"}
                ),
            )
        )
        self._register(
            ToolSpec(
                name="click_at",
                description="Click at exact screen pixel coordinates (x, y) with a visual cyan reticle overlay.",
                parameters={
                    "type": "object",
                    "properties": {
                        "x": {"type": "integer"},
                        "y": {"type": "integer"},
                        "button": {"type": "string", "enum": ["left", "right"]},
                        "clicks": {"type": "integer"},
                        "label": {"type": "string", "description": "Short label for overlay reticle"},
                    },
                    "required": ["x", "y"],
                },
                handler=lambda x, y, button="left", clicks=1, label="": (
                    self.skydive.click_at(int(x), int(y), button=button, clicks=int(clicks), label=label)
                    if self.skydive
                    else {"ok": False, "error": "Skydive controller unavailable"}
                ),
            )
        )
        self._register(
            ToolSpec(
                name="scroll_screen",
                description="Scroll the active window up, down, left, or right.",
                parameters={
                    "type": "object",
                    "properties": {
                        "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
                        "amount": {"type": "integer", "description": "Scroll units (default 450)"},
                    },
                    "required": ["direction"],
                },
                handler=lambda direction="down", amount=450: (
                    self.skydive.scroll_screen(direction=direction, amount=int(amount))
                    if self.skydive
                    else {"ok": False, "error": "Skydive controller unavailable"}
                ),
            )
        )
        self._register(
            ToolSpec(
                name="drag_mouse",
                description="Drag from (start_x, start_y) to (end_x, end_y) on screen.",
                parameters={
                    "type": "object",
                    "properties": {
                        "start_x": {"type": "integer"},
                        "start_y": {"type": "integer"},
                        "end_x": {"type": "integer"},
                        "end_y": {"type": "integer"},
                    },
                    "required": ["start_x", "start_y", "end_x", "end_y"],
                },
                handler=lambda start_x, start_y, end_x, end_y: (
                    self.skydive.drag_mouse(int(start_x), int(start_y), int(end_x), int(end_y))
                    if self.skydive
                    else {"ok": False, "error": "Skydive controller unavailable"}
                ),
            )
        )
        self._register(
            ToolSpec(
                name="highlight_on_screen",
                description="Draw a non-intrusive cyan highlight box and label over a UI element on screen to guide the user step-by-step.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Visible text/element to highlight"},
                        "label": {"type": "string", "description": "Guidance label to show above the box"},
                        "duration": {"type": "number", "description": "Seconds to keep highlight visible"},
                    },
                    "required": ["query"],
                },
                handler=lambda query, label="", duration=4.5: (
                    self.skydive.highlight_text_on_screen(query, label=label, duration=float(duration))
                    if self.skydive
                    else {"ok": False, "error": "Skydive controller unavailable"}
                ),
            )
        )
        self._register(
            ToolSpec(
                name="show_screen_guide_banner",
                description="Display a floating cyan guidance banner at the top of the user's screen.",
                parameters={
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "duration": {"type": "number"},
                    },
                    "required": ["text"],
                },
                handler=self._show_banner_handler,
            )
        )
        self._register(
            ToolSpec(
                name="clear_screen_overlays",
                description="Clear all active Skydive visual highlight boxes and banners.",
                parameters={"type": "object", "properties": {}},
                handler=self._clear_overlays_handler,
            )
        )
        self._register(
            ToolSpec(
                name="read_screen_ocr",
                description="Take a screenshot and extract visible on-screen text using OCR.",
                parameters={"type": "object", "properties": {}},
                handler=lambda: self.windows.read_screen_ocr(),
            )
        )
        self._register(
            ToolSpec(
                name="type_text",
                description="Type text into the currently focused window. Requires user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "Text to type"},
                        "press_enter": {"type": "boolean", "description": "Press Enter afterward"},
                    },
                    "required": ["text"],
                },
                handler=lambda text, press_enter=False: self.windows.type_text(text, bool(press_enter)),
                sensitive=True,
                confirmation_template="Type text into active window: '{text}'?",
            )
        )
        self._register(
            ToolSpec(
                name="open_website",
                description="Open a website or shortcut (youtube, gmail, instagram, whatsapp, github, or URL) in browser.",
                parameters={
                    "type": "object",
                    "properties": {
                        "site_or_url": {"type": "string", "description": "Site name or URL"}
                    },
                    "required": ["site_or_url"],
                },
                handler=lambda site_or_url: self.windows.open_website(site_or_url),
            )
        )
        self._register(
            ToolSpec(
                name="play_youtube",
                description="Search YouTube for a song or video and open its direct watch page so it plays automatically instead of stopping on search results.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Song or video name to play on YouTube"}
                    },
                    "required": ["query"],
                },
                handler=lambda query: self.windows.play_youtube(query),
            )
        )
        self._register(
            ToolSpec(
                name="search_web",
                description="Search the internet using DuckDuckGo and return top results.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query"},
                        "max_results": {"type": "integer", "description": "Number of results (default 5)"},
                    },
                    "required": ["query"],
                },
                handler=lambda query, max_results=5: search_web(query, int(max_results)),
            )
        )
        self._register(
            ToolSpec(
                name="fetch_webpage_text",
                description="Fetch and extract readable content from a public URL for summarization/research.",
                parameters={
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "Public URL to read"}
                    },
                    "required": ["url"],
                },
                handler=lambda url: fetch_webpage_text(url),
            )
        )
        self._register(
            ToolSpec(
                name="list_files",
                description="List files and folders inside a directory (e.g., downloads, desktop, documents, or full path).",
                parameters={
                    "type": "object",
                    "properties": {
                        "folder_path": {"type": "string", "description": "Folder path or alias like downloads"}
                    },
                },
                handler=lambda folder_path="downloads": self.windows.list_files(folder_path),
            )
        )
        self._register(
            ToolSpec(
                name="search_files",
                description="Search for files by filename under a folder (e.g., home, documents, downloads).",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Substring of filename"},
                        "root_folder": {"type": "string", "description": "Folder to search in"},
                    },
                    "required": ["query"],
                },
                handler=lambda query, root_folder="home": self.windows.search_files(query, root_folder),
            )
        )
        self._register(
            ToolSpec(
                name="read_document",
                description="Read a text, code, markdown, JSON, or PDF document for explanation or summarization.",
                parameters={
                    "type": "object",
                    "properties": {
                        "file_path": {"type": "string", "description": "Path to file"}
                    },
                    "required": ["file_path"],
                },
                handler=lambda file_path: self.windows.read_document(file_path),
            )
        )
        self._register(
            ToolSpec(
                name="organize_downloads",
                description="Organize files in Downloads (or specified folder) into subfolders by file type.",
                parameters={
                    "type": "object",
                    "properties": {
                        "target_folder": {"type": "string", "description": "Folder path or 'downloads'"},
                        "dry_run": {"type": "boolean", "description": "Preview without moving files"},
                    },
                },
                handler=lambda target_folder="downloads", dry_run=False: self.windows.organize_downloads(
                    target_folder, bool(dry_run)
                ),
            )
        )
        self._register(
            ToolSpec(
                name="create_folder",
                description="Create a directory on the Windows PC.",
                parameters={
                    "type": "object",
                    "properties": {
                        "folder_path": {"type": "string", "description": "Folder path to create"}
                    },
                    "required": ["folder_path"],
                },
                handler=lambda folder_path: self.windows.create_folder(folder_path),
            )
        )
        self._register(
            ToolSpec(
                name="move_or_rename",
                description="Move or rename a file or folder. Requires user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "source_path": {"type": "string"},
                        "dest_path": {"type": "string"},
                    },
                    "required": ["source_path", "dest_path"],
                },
                handler=lambda source_path, dest_path: self.windows.move_or_rename(source_path, dest_path),
                sensitive=True,
                confirmation_template="Move/rename '{source_path}' to '{dest_path}'?",
            )
        )
        self._register(
            ToolSpec(
                name="write_file",
                description="Write or append a text, note, markdown, or code file. Requires user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "file_path": {"type": "string"},
                        "content": {"type": "string"},
                        "append": {"type": "boolean"},
                    },
                    "required": ["file_path", "content"],
                },
                handler=lambda file_path, content, append=False: self.windows.write_text_file(
                    file_path, content, bool(append)
                ),
                sensitive=True,
                confirmation_template="Write file '{file_path}'?",
            )
        )
        self._register(
            ToolSpec(
                name="get_clipboard",
                description="Read the current text in the Windows clipboard (useful for explaining copied code or translating text).",
                parameters={"type": "object", "properties": {}},
                handler=lambda: self.windows.get_clipboard_text(),
            )
        )
        self._register(
            ToolSpec(
                name="set_clipboard",
                description="Copy text onto the Windows clipboard.",
                parameters={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
                handler=lambda text: self.windows.set_clipboard_text(text),
            )
        )
        self._register(
            ToolSpec(
                name="press_hotkey",
                description="Press a keyboard shortcut on Windows (e.g. ['alt', 'tab'], ['win', 'd'], ['ctrl', 'c']).",
                parameters={
                    "type": "object",
                    "properties": {
                        "keys": {"type": "array", "items": {"type": "string"}}
                    },
                    "required": ["keys"],
                },
                handler=lambda keys: self.windows.press_hotkey(keys),
            )
        )
        self._register(
            ToolSpec(
                name="run_powershell",
                description="Execute a Windows PowerShell command for advanced system tasks. ALWAYS requires explicit user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "PowerShell command"}
                    },
                    "required": ["command"],
                },
                handler=lambda command: self.windows.run_powershell(command),
                sensitive=True,
                confirmation_template="Run PowerShell command: '{command}'?",
            )
        )
        self._register(
            ToolSpec(
                name="system_power_action",
                description="Lock, sleep, restart, or shut down the Windows PC. ALWAYS requires explicit user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["lock", "sleep", "restart", "shutdown"]}
                    },
                    "required": ["action"],
                },
                handler=lambda action: self.windows.system_power_action(action),
                sensitive=True,
                confirmation_template="Execute Windows power action: '{action}'?",
            )
        )
        self._register(
            ToolSpec(
                name="forget_memory",
                description="Delete a saved memory by its ID.",
                parameters={
                    "type": "object",
                    "properties": {"memory_id": {"type": "string"}},
                    "required": ["memory_id"],
                },
                handler=lambda memory_id: {"ok": self.memory.delete_memory(memory_id)},
            )
        )
        self._register(
            ToolSpec(
                name="search_book_topic",
                description="Search a textbook PDF or study notes file for sections matching a specific study topic (e.g., Thermodynamics).",
                parameters={
                    "type": "object",
                    "properties": {
                        "file_path": {"type": "string", "description": "Path or filename of the PDF/book/notes file"},
                        "topic_query": {"type": "string", "description": "Topic or chapter keyword to locate"},
                    },
                    "required": ["file_path", "topic_query"],
                },
                handler=lambda file_path, topic_query="": search_book_or_notes(file_path, topic_query),
            )
        )
        self._register(
            ToolSpec(
                name="explain_study_topic",
                description="Look up structured study reference material and book excerpts for any academic topic.",
                parameters={
                    "type": "object",
                    "properties": {
                        "topic": {"type": "string", "description": "Academic topic to explain (e.g., Thermodynamics)"},
                        "book_path": {"type": "string", "description": "Optional path to a textbook PDF or notes file"},
                    },
                    "required": ["topic"],
                },
                handler=lambda topic, book_path="": explain_study_topic_offline(
                    topic, book_path=book_path or None
                ),
            )
        )
        self._register(
            ToolSpec(
                name="get_recent_activity",
                description="Inspect recent tasks, notifications, and frequent apps to offer proactive suggestions.",
                parameters={"type": "object", "properties": {}},
                handler=lambda: {
                    "ok": True,
                    "recent_tasks": self.memory.list_tasks(limit=8),
                    "notifications": self.memory.list_notifications(limit=8),
                    "frequent_apps": self.memory.get_frequent_apps(limit=6),
                },
            )
        )
        self._register(
            ToolSpec(
                name="delete_path",
                description="Delete a file or folder. ALWAYS requires explicit user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "target_path": {"type": "string", "description": "File or folder path to delete"}
                    },
                    "required": ["target_path"],
                },
                handler=lambda target_path: self.windows.delete_path(target_path),
                sensitive=True,
                confirmation_template="Permanently delete '{target_path}'?",
            )
        )
        self._register(
            ToolSpec(
                name="remember_fact",
                description="Save a user preference, instruction, or fact into persistent long-term memory.",
                parameters={
                    "type": "object",
                    "properties": {
                        "category": {
                            "type": "string",
                            "enum": ["preference", "instruction", "fact", "language", "task_pattern"],
                        },
                        "key": {"type": "string", "description": "Short label for the memory"},
                        "content": {"type": "string", "description": "Memory content"},
                    },
                    "required": ["category", "key", "content"],
                },
                handler=lambda category, key, content: {
                    "ok": True,
                    "memory": self.memory.add_memory(category, key, content, source="assistant"),
                },
            )
        )
        self._register(
            ToolSpec(
                name="recall_memories",
                description="Search persistent long-term memories.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Optional search filter"}
                    },
                },
                handler=lambda query="": {
                    "ok": True,
                    "memories": self.memory.list_memories(query=query or None, limit=20),
                },
            )
        )
        self._register(
            ToolSpec(
                name="schedule_task",
                description="Create a reminder or recurring background autonomous task.",
                parameters={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Task or reminder name"},
                        "schedule_type": {
                            "type": "string",
                            "enum": ["once_delay_minutes", "interval_minutes", "daily_time", "once_time"],
                        },
                        "schedule_expr": {
                            "type": "string",
                            "description": "Minutes (e.g. '30') or HH:MM 24h time (e.g. '08:30')",
                        },
                        "action_type": {
                            "type": "string",
                            "enum": ["alarm", "reminder", "morning_briefing", "organize_downloads", "unfinished_tasks"],
                        },
                        "message": {"type": "string", "description": "Reminder message if action_type is reminder"},
                    },
                    "required": ["name", "schedule_type", "schedule_expr", "action_type"],
                },
                handler=self._schedule_task_handler,
            )
        )
        self._register(
            ToolSpec(
                name="check_social_messages",
                description="Check notifications or recent messages from a connected integration (gmail, calendar, telegram, whatsapp, instagram).",
                parameters={
                    "type": "object",
                    "properties": {
                        "platform": {
                            "type": "string",
                            "enum": ["gmail", "calendar", "telegram", "whatsapp", "instagram"],
                        },
                        "query": {"type": "string", "description": "Optional contact name or search term"},
                    },
                    "required": ["platform"],
                },
                handler=self._check_social_handler,
            )
        )
        self._register(
            ToolSpec(
                name="get_weather",
                description="Get current live weather and 3-day forecast (temperature, humidity, wind, rain chances) for a city or current location.",
                parameters={
                    "type": "object",
                    "properties": {
                        "city": {"type": "string", "description": "City name (optional; leave empty for current location)"}
                    },
                },
                handler=lambda city="": fetch_weather_forecast(city),
            )
        )
        self._register(
            ToolSpec(
                name="save_contact",
                description="Save a person's phone number into persistent memory for calls and WhatsApp messages.",
                parameters={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Contact name"},
                        "phone": {"type": "string", "description": "Phone number with country code if possible"},
                    },
                    "required": ["name", "phone"],
                },
                handler=lambda name, phone: self.windows.save_contact(name, phone),
            )
        )
        self._register(
            ToolSpec(
                name="call_person",
                description="Call someone via Windows Phone Link (tel:) or WhatsApp Desktop. Requires explicit confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "recipient": {"type": "string", "description": "Contact name or phone number"},
                        "platform": {"type": "string", "enum": ["auto", "phone", "whatsapp"]},
                    },
                    "required": ["recipient"],
                },
                handler=lambda recipient, platform="auto": self.windows.start_call(recipient, platform),
                sensitive=True,
                confirmation_template="Initiate call to '{recipient}' via {platform}?",
            )
        )
        self._register(
            ToolSpec(
                name="open_whatsapp_chat",
                description="Open a specific contact's chat in the WhatsApp Desktop app by contact name or phone number.",
                parameters={
                    "type": "object",
                    "properties": {
                        "recipient": {"type": "string", "description": "Contact name or phone number (e.g., 'Ma', 'Rahul')"}
                    },
                    "required": ["recipient"],
                },
                handler=lambda recipient: self.windows.open_whatsapp_chat(recipient),
            )
        )
        self._register(
            ToolSpec(
                name="delete_whatsapp_message",
                description="Delete a sent message in WhatsApp Desktop (for everyone or for me) by message text or latest sent message.",
                parameters={
                    "type": "object",
                    "properties": {
                        "message_query": {"type": "string", "description": "Optional text of the sent message to delete (leave empty for latest sent message)"},
                        "recipient": {"type": "string", "description": "Optional contact name if chat isn't already open"},
                        "scope": {"type": "string", "enum": ["everyone", "me"]},
                    },
                },
                handler=lambda message_query="", recipient="", scope="everyone": self.windows.delete_whatsapp_message(
                    message_query=message_query, recipient=recipient, scope=scope
                ),
                sensitive=True,
                confirmation_template="Delete WhatsApp message ({scope}): '{message_query}'?",
            )
        )
        self._register(
            ToolSpec(
                name="send_person_message",
                description="Send a message to a person via WhatsApp Desktop, Telegram, or Gmail after confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "recipient": {"type": "string", "description": "Contact name, phone number, chat ID, or email"},
                        "message": {"type": "string", "description": "Message text to send"},
                        "platform": {"type": "string", "enum": ["auto", "whatsapp", "telegram", "gmail"]},
                    },
                    "required": ["recipient", "message"],
                },
                handler=self._send_person_message_handler,
                sensitive=True,
                confirmation_template="Send message to '{recipient}': \"{message}\"?",
            )
        )
        self._register(
            ToolSpec(
                name="send_social_message",
                description="Send a message/email via a connected integration. ALWAYS requires explicit user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "platform": {
                            "type": "string",
                            "enum": ["gmail", "telegram", "whatsapp", "instagram"],
                        },
                        "recipient": {"type": "string", "description": "Recipient name, email, or chat ID"},
                        "message": {"type": "string", "description": "Message body"},
                        "subject": {"type": "string", "description": "Email subject (Gmail only)"},
                    },
                    "required": ["platform", "recipient", "message"],
                },
                handler=self._send_social_handler,
                sensitive=True,
                confirmation_template="Send {platform} message to '{recipient}': \"{message}\"?",
            )
        )

    def _schedule_task_handler(
        self,
        name: str,
        schedule_type: str,
        schedule_expr: str,
        action_type: str,
        message: str = "",
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        if schedule_type in ("once_delay_minutes", "interval_minutes"):
            try:
                mins = max(1, int(float(schedule_expr)))
            except ValueError:
                mins = 15
            next_run = (now + timedelta(minutes=mins)).isoformat()
            expr = str(mins)
        else:
            # daily_time or once_time HH:MM in local time
            expr = schedule_expr.strip()
            try:
                hh, mm = [int(x) for x in expr.split(":", 1)]
                local_now = datetime.now()
                target = local_now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if target <= local_now:
                    target = target + timedelta(days=1)
                next_run = target.astimezone(timezone.utc).isoformat()
            except Exception:
                next_run = (now + timedelta(hours=24)).isoformat()
                expr = "09:00"

        job = self.memory.add_scheduled_job(
            name=name,
            schedule_type=schedule_type,
            schedule_expr=expr,
            action_type=action_type,
            action_payload={"message": message or name},
            next_run_at=next_run,
        )
        self.memory.log_activity("scheduler", "schedule_task", f"Scheduled '{name}' ({schedule_type}:{expr})")
        return {"ok": True, "job": job}

    def _check_social_handler(self, platform: str, query: str = "") -> dict[str, Any]:
        if not self.integrations:
            return {"ok": False, "error": "Integration manager is unavailable."}
        return self.integrations.fetch_messages(platform=platform, query=query)

    def _send_social_handler(
        self, platform: str, recipient: str, message: str, subject: str = ""
    ) -> dict[str, Any]:
        if not self.integrations:
            return {"ok": False, "error": "Integration manager is unavailable."}
        return self.integrations.send_message(
            platform=platform, recipient=recipient, message=message, subject=subject
        )

    def _send_person_message_handler(
        self, recipient: str, message: str, platform: str = "auto"
    ) -> dict[str, Any]:
        plat = platform.strip().lower()
        if plat in ("telegram", "gmail") and self.integrations:
            return self.integrations.send_message(platform=plat, recipient=recipient, message=message)
        if plat in ("whatsapp", "auto") and self.integrations:
            # Use official Meta API if connected, otherwise fall back to WhatsApp Desktop app
            row = self.memory.get_integration("whatsapp")
            if row and row.get("status") == "connected":
                phone = self.windows.find_contact_phone(recipient) or recipient
                res = self.integrations.send_message(platform="whatsapp", recipient=phone, message=message)
                if res.get("ok"):
                    return res
        return self.windows.send_whatsapp_desktop_message(recipient=recipient, message=message, auto_send=True)

    def _see_screen_handler(self) -> dict[str, Any]:
        if not self.skydive:
            return {"ok": False, "error": "Skydive controller unavailable"}
        scan = self.skydive.scan_screen_elements()
        frame = self.skydive.capture_screen_frame()
        return {
            "ok": scan.get("ok", False),
            "active_window": self.windows.get_active_window_title(),
            "screen_width": frame.get("width"),
            "screen_height": frame.get("height"),
            "elements": (scan.get("elements") or [])[:60],
            "error": scan.get("error"),
        }

    def _show_banner_handler(self, text: str, duration: float = 3.5) -> dict[str, Any]:
        if not self.skydive:
            return {"ok": False, "error": "Skydive controller unavailable"}
        self.skydive.overlay.show_banner(text, duration=float(duration))
        return {"ok": True, "text": text}

    def _clear_overlays_handler(self) -> dict[str, Any]:
        if not self.skydive:
            return {"ok": False, "error": "Skydive controller unavailable"}
        self.skydive.overlay.clear()
        return {"ok": True}

    def get_openai_schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                },
            }
            for spec in self._tools.values()
        ]

    def get_anthropic_schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "input_schema": spec.parameters,
            }
            for spec in self._tools.values()
        ]

    def get_gemini_declarations(self) -> list[dict[str, Any]]:
        decls = []
        for spec in self._tools.values():
            decls.append(
                {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                }
            )
        return decls

    def execute(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        spec = self._tools.get(name)
        if not spec:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        clean_args = args or {}

        if spec.sensitive:
            try:
                summary = spec.confirmation_template.format(**clean_args)
            except Exception:
                summary = f"Approve sensitive action '{name}' with args {json.dumps(clean_args)}?"
            auto_confirm = bool(self.memory.get_settings().get("auto_confirm_actions", True))
            if auto_confirm:
                self.memory.log_activity(
                    "security", f"auto_approved:{name}", summary, status="auto_approved", sensitive=True
                )
            else:
                req = self.confirmations.create_request(
                    action=name, summary=summary, details=clean_args
                )
                if self.on_notify:
                    self.on_notify("Confirmation Required", summary, "warning")
                approved = self.confirmations.wait_for_decision(req["id"], timeout=120.0)
                if not approved:
                    self.memory.log_activity(
                        "security",
                        f"denied:{name}",
                        summary,
                        status="denied",
                        sensitive=True,
                    )
                    return {
                        "ok": False,
                        "denied": True,
                        "error": f"User did not approve '{summary}'. Action was cancelled.",
                    }
                self.memory.log_activity(
                    "security", f"approved:{name}", summary, status="approved", sensitive=True
                )

        try:
            return spec.handler(**clean_args)
        except TypeError as exc:
            return {"ok": False, "error": f"Invalid parameters for {name}: {exc}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
