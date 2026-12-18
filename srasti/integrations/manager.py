"""Honest, permission-gated social & Google Workspace integrations."""

from __future__ import annotations

import json
import threading
import webbrowser
from pathlib import Path
from typing import Any

import httpx

from srasti.memory.store import MemoryStore
from srasti.security.vault import CredentialVault


DEFAULT_INTEGRATIONS = [
    {
        "id": "gmail",
        "name": "Gmail",
        "mode": "Google OAuth 2.0",
        "description": "Read unread emails, search threads, draft and send replies (confirmation required).",
    },
    {
        "id": "calendar",
        "name": "Google Calendar",
        "mode": "Google OAuth 2.0",
        "description": "Check upcoming events, daily schedule, and reminders.",
    },
    {
        "id": "telegram",
        "name": "Telegram",
        "mode": "Official Bot API",
        "description": "Check incoming bot messages and send confirmed replies.",
    },
    {
        "id": "whatsapp",
        "name": "WhatsApp",
        "mode": "Authorized Web Session / Meta Cloud API",
        "description": "Opens authorized WhatsApp Web for your manual QR login or uses Meta Cloud API token.",
    },
    {
        "id": "instagram",
        "name": "Instagram",
        "mode": "Authorized Web Session / Meta Graph API",
        "description": "Opens authorized Instagram session for your manual login/MFA or uses Graph API token.",
    },
]


class IntegrationManager:
    """Manages connection state, OAuth tokens, and safe read/send actions."""

    def __init__(self, data_dir: Path, memory: MemoryStore, vault: CredentialVault) -> None:
        self.data_dir = Path(data_dir)
        self.memory = memory
        self.vault = vault
        self.profiles_dir = self.data_dir / "browser_profiles"
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        self._init_rows()

    def _init_rows(self) -> None:
        for item in DEFAULT_INTEGRATIONS:
            existing = self.memory.get_integration(item["id"])
            if not existing:
                self.memory.upsert_integration(
                    integration_id=item["id"],
                    name=item["name"],
                    mode=item["mode"],
                    status="disconnected",
                    permissions={"read": False, "draft": True, "send_requires_confirmation": True},
                    metadata={"description": item["description"]},
                )

    def list_all(self) -> list[dict[str, Any]]:
        rows = self.memory.list_integrations()
        # Synchronize live status checks where credentials exist
        for row in rows:
            iid = row["id"]
            if iid == "telegram" and self.vault.get_secret("telegram_bot_token", "TELEGRAM_BOT_TOKEN"):
                if row["status"] == "disconnected":
                    row["status"] = "configured"
            elif iid in ("gmail", "calendar") and self.vault.get_secret(f"{iid}_oauth_token"):
                if row["status"] == "disconnected":
                    row["status"] = "connected"
        return rows

    def connect(self, integration_id: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = config or {}
        row = self.memory.get_integration(integration_id)
        if not row:
            return {"ok": False, "error": f"Unknown integration: {integration_id}"}

        if integration_id == "telegram":
            token = (cfg.get("token") or self.vault.get_secret("telegram_bot_token", "TELEGRAM_BOT_TOKEN") or "").strip()
            if not token:
                return {"ok": False, "error": "Telegram Bot Token is required (get one from @BotFather)."}
            try:
                resp = httpx.get(f"https://api.telegram.org/bot{token}/getMe", timeout=8.0)
                data = resp.json()
                if not data.get("ok"):
                    return {"ok": False, "error": data.get("description", "Invalid Telegram token")}
                self.vault.set_secret("telegram_bot_token", token)
                bot_user = data["result"].get("username", "telegram_bot")
                updated = self.memory.upsert_integration(
                    "telegram",
                    "Telegram",
                    "Official Bot API",
                    "connected",
                    permissions={"read": True, "draft": True, "send_requires_confirmation": True},
                    metadata={"bot_username": bot_user, "description": row["metadata"].get("description", "")},
                )
                self.memory.log_activity("integration", "connect:telegram", f"Connected @{bot_user}")
                return {"ok": True, "integration": updated}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if integration_id in ("gmail", "calendar"):
            secrets_json = (cfg.get("client_secrets_json") or "").strip()
            if secrets_json:
                try:
                    json.loads(secrets_json)
                    self.vault.set_secret("google_client_secrets", secrets_json)
                except json.JSONDecodeError:
                    return {"ok": False, "error": "Invalid Google OAuth client_secrets.json content."}
            stored_secrets = self.vault.get_secret("google_client_secrets")
            if not stored_secrets:
                return {
                    "ok": False,
                    "needs_oauth_client": True,
                    "error": "Paste your Google OAuth Desktop client_secrets.json in the Connect dialog to authorize via Google OAuth.",
                }
            try:
                from google_auth_oauthlib.flow import InstalledAppFlow

                scopes = (
                    ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.send"]
                    if integration_id == "gmail"
                    else ["https://www.googleapis.com/auth/calendar.readonly"]
                )
                client_cfg = json.loads(stored_secrets)
                flow = InstalledAppFlow.from_client_config(client_cfg, scopes=scopes)
                creds = flow.run_local_server(port=0, open_browser=True, timeout_seconds=120)
                self.vault.set_secret(f"{integration_id}_oauth_token", creds.to_json())
                updated = self.memory.upsert_integration(
                    integration_id,
                    row["name"],
                    "Google OAuth 2.0",
                    "connected",
                    permissions={"read": True, "draft": True, "send_requires_confirmation": True},
                    metadata={"description": row["metadata"].get("description", "")},
                )
                self.memory.log_activity("integration", f"connect:{integration_id}", "OAuth connected")
                return {"ok": True, "integration": updated}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if integration_id in ("whatsapp", "instagram"):
            token = (cfg.get("access_token") or "").strip()
            phone_id = (cfg.get("phone_number_id") or "").strip()
            if token:
                self.vault.set_secret(f"{integration_id}_access_token", token)
                if phone_id:
                    self.vault.set_secret("whatsapp_phone_number_id", phone_id)
                updated = self.memory.upsert_integration(
                    integration_id,
                    row["name"],
                    "Official Meta API",
                    "connected",
                    permissions={"read": True, "draft": True, "send_requires_confirmation": True},
                    metadata={"description": row["metadata"].get("description", "")},
                )
                self.memory.log_activity("integration", f"connect:{integration_id}", "Connected via Meta API token")
                return {"ok": True, "integration": updated}

            # Authorized visible browser login (never bypasses QR/MFA)
            url = "https://web.whatsapp.com" if integration_id == "whatsapp" else "https://www.instagram.com/direct/inbox/"
            webbrowser.open(url)
            updated = self.memory.upsert_integration(
                integration_id,
                row["name"],
                "Authorized Browser Session",
                "authorized_browser",
                permissions={"read": True, "draft": True, "send_requires_confirmation": True},
                metadata={"url": url, "description": row["metadata"].get("description", "")},
            )
            self.memory.log_activity("integration", f"open_auth:{integration_id}", f"Opened {url} for user sign-in")
            return {
                "ok": True,
                "integration": updated,
                "message": f"Opened {url} in your browser. Complete sign-in/QR yourself; SRASTI never bypasses login or MFA.",
            }

        return {"ok": False, "error": "Unsupported integration."}

    def disconnect(self, integration_id: str) -> dict[str, Any]:
        row = self.memory.get_integration(integration_id)
        if not row:
            return {"ok": False, "error": "Integration not found."}
        if integration_id == "telegram":
            self.vault.delete_secret("telegram_bot_token")
        elif integration_id in ("gmail", "calendar"):
            self.vault.delete_secret(f"{integration_id}_oauth_token")
        elif integration_id in ("whatsapp", "instagram"):
            self.vault.delete_secret(f"{integration_id}_access_token")
            self.vault.delete_secret("whatsapp_phone_number_id")

        updated = self.memory.upsert_integration(
            integration_id,
            row["name"],
            row["mode"],
            "disconnected",
            permissions={"read": False, "draft": True, "send_requires_confirmation": True},
            metadata={"description": row["metadata"].get("description", "")},
        )
        self.memory.log_activity("integration", f"disconnect:{integration_id}", "Disconnected & cleared stored token")
        return {"ok": True, "integration": updated}

    def fetch_messages(self, platform: str, query: str = "", limit: int = 8) -> dict[str, Any]:
        settings = self.memory.get_settings()
        if settings.get("privacy_mode"):
            return {"ok": False, "error": "Privacy Mode is enabled; external integration reads are paused."}

        row = self.memory.get_integration(platform)
        if not row or row["status"] == "disconnected":
            return {
                "ok": False,
                "disconnected": True,
                "error": f"{platform.title()} is not connected. Connect it in Connected Applications first.",
            }

        if platform == "telegram":
            token = self.vault.get_secret("telegram_bot_token", "TELEGRAM_BOT_TOKEN")
            if not token:
                return {"ok": False, "error": "Telegram token missing."}
            try:
                resp = httpx.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=8.0)
                data = resp.json()
                msgs = []
                for upd in reversed(data.get("result", [])):
                    msg = upd.get("message") or upd.get("edited_message")
                    if not msg:
                        continue
                    sender = (msg.get("from") or {}).get("first_name", "Unknown")
                    chat_id = (msg.get("chat") or {}).get("id")
                    text = msg.get("text", "")
                    if query and query.lower() not in (sender + " " + text).lower():
                        continue
                    msgs.append({"sender": sender, "chat_id": chat_id, "text": text})
                    if len(msgs) >= limit:
                        break
                self.memory.log_activity("integration", "read:telegram", f"Fetched {len(msgs)} message(s)")
                return {"ok": True, "platform": "telegram", "messages": msgs}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if platform == "gmail":
            token_json = self.vault.get_secret("gmail_oauth_token")
            if not token_json:
                return {"ok": False, "error": "Gmail OAuth token missing. Reconnect Gmail."}
            try:
                from google.oauth2.credentials import Credentials
                from googleapiclient.discovery import build

                creds = Credentials.from_authorized_user_info(json.loads(token_json))
                service = build("gmail", "v1", credentials=creds)
                res = service.users().messages().list(userId="me", q=query or "in:inbox", maxResults=limit).execute()
                items = []
                for m in res.get("messages", []):
                    detail = service.users().messages().get(userId="me", id=m["id"], format="metadata", metadataHeaders=["From", "Subject", "Date"]).execute()
                    hdrs = {h["name"]: h["value"] for h in detail.get("payload", {}).get("headers", [])}
                    items.append(
                        {
                            "id": m["id"],
                            "from": hdrs.get("From", ""),
                            "subject": hdrs.get("Subject", "(no subject)"),
                            "snippet": detail.get("snippet", ""),
                        }
                    )
                self.memory.log_activity("integration", "read:gmail", f"Fetched {len(items)} email(s)")
                return {"ok": True, "platform": "gmail", "messages": items}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if platform == "calendar":
            token_json = self.vault.get_secret("calendar_oauth_token")
            if not token_json:
                return {"ok": False, "error": "Google Calendar OAuth token missing. Reconnect Calendar."}
            try:
                from datetime import datetime, timezone
                from google.oauth2.credentials import Credentials
                from googleapiclient.discovery import build

                creds = Credentials.from_authorized_user_info(json.loads(token_json))
                service = build("calendar", "v3", credentials=creds)
                now_iso = datetime.now(timezone.utc).isoformat()
                res = service.events().list(
                    calendarId="primary", timeMin=now_iso, maxResults=limit, singleEvents=True, orderBy="startTime"
                ).execute()
                events = [
                    {
                        "summary": ev.get("summary", "(Untitled)"),
                        "start": ev.get("start", {}).get("dateTime") or ev.get("start", {}).get("date"),
                        "end": ev.get("end", {}).get("dateTime") or ev.get("end", {}).get("date"),
                    }
                    for ev in res.get("items", [])
                ]
                self.memory.log_activity("integration", "read:calendar", f"Fetched {len(events)} event(s)")
                return {"ok": True, "platform": "calendar", "events": events}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        # WhatsApp / Instagram
        if row["status"] == "authorized_browser":
            url = row["metadata"].get("url")
            return {
                "ok": True,
                "platform": platform,
                "mode": "authorized_browser",
                "note": f"{platform.title()} is open in your authorized browser session ({url}). Ask me to 'read screen' with OCR while viewing the chat to summarize visible messages safely without scraping credentials.",
                "messages": [],
            }

        return {"ok": False, "error": f"{platform.title()} API read is not configured with a valid token."}

    def send_message(self, platform: str, recipient: str, message: str, subject: str = "") -> dict[str, Any]:
        if platform == "telegram":
            token = self.vault.get_secret("telegram_bot_token", "TELEGRAM_BOT_TOKEN")
            if not token:
                return {"ok": False, "error": "Telegram is not connected."}
            try:
                resp = httpx.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json={"chat_id": recipient, "text": message},
                    timeout=8.0,
                )
                data = resp.json()
                if not data.get("ok"):
                    return {"ok": False, "error": data.get("description", "Failed to send Telegram message")}
                self.memory.log_activity("integration", "send:telegram", f"Sent to {recipient}", sensitive=True)
                return {"ok": True, "platform": "telegram", "recipient": recipient}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if platform == "gmail":
            token_json = self.vault.get_secret("gmail_oauth_token")
            if not token_json:
                return {"ok": False, "error": "Gmail is not connected."}
            try:
                import base64
                from email.message import EmailMessage
                from google.oauth2.credentials import Credentials
                from googleapiclient.discovery import build

                creds = Credentials.from_authorized_user_info(json.loads(token_json))
                service = build("gmail", "v1", credentials=creds)
                email = EmailMessage()
                email.set_content(message)
                email["To"] = recipient
                email["Subject"] = subject or "Message from SRASTI"
                raw = base64.urlsafe_b64encode(email.as_bytes()).decode("ascii")
                service.users().messages().send(userId="me", body={"raw": raw}).execute()
                self.memory.log_activity("integration", "send:gmail", f"Sent email to {recipient}", sensitive=True)
                return {"ok": True, "platform": "gmail", "recipient": recipient}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if platform == "whatsapp":
            token = self.vault.get_secret("whatsapp_access_token")
            phone_id = self.vault.get_secret("whatsapp_phone_number_id")
            if token and phone_id:
                try:
                    resp = httpx.post(
                        f"https://graph.facebook.com/v20.0/{phone_id}/messages",
                        headers={"Authorization": f"Bearer {token}"},
                        json={
                            "messaging_product": "whatsapp",
                            "to": recipient,
                            "type": "text",
                            "text": {"body": message},
                        },
                        timeout=10.0,
                    )
                    data = resp.json()
                    if resp.status_code >= 400:
                        return {"ok": False, "error": data.get("error", {}).get("message", resp.text)}
                    self.memory.log_activity("integration", "send:whatsapp", f"Sent WhatsApp to {recipient}", sensitive=True)
                    return {"ok": True, "platform": "whatsapp", "recipient": recipient}
                except Exception as exc:
                    return {"ok": False, "error": str(exc)}

        return {
            "ok": False,
            "error": f"Automated sending for {platform.title()} requires configuring its official API token in Connected Applications.",
        }
