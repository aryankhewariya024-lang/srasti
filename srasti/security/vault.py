"""Encrypted credential vault using Windows DPAPI + Fernet + Keyring."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import json
import os
import re
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_protect(raw: bytes) -> bytes:
    """Encrypt bytes using the current Windows user's DPAPI key."""
    if os.name != "nt":
        return raw
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_in = _DataBlob(len(raw), ctypes.create_string_buffer(raw, len(raw)))
    blob_out = _DataBlob()
    if not crypt32.CryptProtectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("CryptProtectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(cipher: bytes) -> bytes:
    """Decrypt bytes protected by Windows DPAPI."""
    if os.name != "nt":
        return cipher
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_in = _DataBlob(len(cipher), ctypes.create_string_buffer(cipher, len(cipher)))
    blob_out = _DataBlob()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("CryptUnprotectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


class CredentialVault:
    """Never stores secrets in plain text; encrypts secrets on disk with Fernet.

    The Fernet master key is stored in Windows Credential Manager (via `keyring`)
    when available and also backed up encrypted with Windows DPAPI.
    """

    SERVICE_NAME = "SRASTI_AI_VAULT"
    KEY_USERNAME = "master_fernet_key"

    def __init__(self, vault_dir: Path) -> None:
        self.vault_dir = Path(vault_dir)
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        self.vault_file = self.vault_dir / "vault.enc"
        self.key_backup_file = self.vault_dir / "vault.key.dpapi"
        self._fernet = Fernet(self._load_or_create_master_key())

    def _load_or_create_master_key(self) -> bytes:
        # 1. Try Windows Credential Manager via keyring
        try:
            import keyring

            stored = keyring.get_password(self.SERVICE_NAME, self.KEY_USERNAME)
            if stored:
                return stored.encode("ascii")
        except Exception:
            pass

        # 2. Try DPAPI-protected backup file
        if self.key_backup_file.exists():
            raw = base64.b64decode(self.key_backup_file.read_bytes())
            return _dpapi_unprotect(raw)

        # 3. Generate new Fernet key and store securely
        key = Fernet.generate_key()
        try:
            import keyring

            keyring.set_password(self.SERVICE_NAME, self.KEY_USERNAME, key.decode("ascii"))
        except Exception:
            pass
        protected = _dpapi_protect(key)
        self.key_backup_file.write_bytes(base64.b64encode(protected))
        return key

    def _read_all(self) -> dict[str, str]:
        if not self.vault_file.exists():
            return {}
        encrypted = self.vault_file.read_bytes()
        try:
            plaintext = self._fernet.decrypt(encrypted)
            data = json.loads(plaintext.decode("utf-8"))
            return {str(k): str(v) for k, v in data.items()}
        except (InvalidToken, json.JSONDecodeError):
            return {}

    def _write_all(self, data: dict[str, str]) -> None:
        payload = json.dumps(data).encode("utf-8")
        encrypted = self._fernet.encrypt(payload)
        self.vault_file.write_bytes(encrypted)

    def set_secret(self, name: str, value: str) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Secret name cannot be empty")
        data = self._read_all()
        if not value:
            data.pop(clean_name, None)
        else:
            data[clean_name] = value
        self._write_all(data)

    def get_secret(self, name: str, env_fallback: str | None = None) -> str | None:
        data = self._read_all()
        if name in data and data[name]:
            return data[name]
        if env_fallback:
            env_val = os.environ.get(env_fallback)
            if env_val:
                return env_val
        return None

    def delete_secret(self, name: str) -> bool:
        data = self._read_all()
        existed = name in data
        data.pop(name, None)
        self._write_all(data)
        return existed

    def list_configured_keys(self) -> list[dict[str, Any]]:
        """Return key names and masked previews — never raw secret values."""
        known_env = {
            "gemini_api_key": "GEMINI_API_KEY",
            "openai_api_key": "OPENAI_API_KEY",
            "anthropic_api_key": "ANTHROPIC_API_KEY",
            "groq_api_key": "GROQ_API_KEY",
            "telegram_bot_token": "TELEGRAM_BOT_TOKEN",
            "telegram_api_id": "TELEGRAM_API_ID",
            "telegram_api_hash": "TELEGRAM_API_HASH",
            "whatsapp_access_token": "WHATSAPP_ACCESS_TOKEN",
            "whatsapp_phone_number_id": "WHATSAPP_PHONE_NUMBER_ID",
            "instagram_access_token": "INSTAGRAM_ACCESS_TOKEN",
        }
        vault_data = self._read_all()
        all_names = sorted(set(known_env.keys()) | set(vault_data.keys()))
        items: list[dict[str, Any]] = []
        for key in all_names:
            val = vault_data.get(key)
            source = "vault" if val else None
            if not val and key in known_env:
                env_val = os.environ.get(known_env[key])
                if env_val:
                    val = env_val
                    source = "env"
            items.append(
                {
                    "name": key,
                    "configured": bool(val),
                    "source": source,
                    "masked": mask_secret(val) if val else None,
                }
            )
        return items


def mask_secret(secret: str | None) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "*" * len(secret)
    return f"{secret[:4]}...{secret[-4:]}"


_SECRET_PATTERN = re.compile(
    r"(AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z\-_]{16,}|gsk_[0-9A-Za-z\-_]{16,}|ghp_[0-9A-Za-z]{20,})"
)


def redact_secrets(text: str) -> str:
    """Redact common API token patterns before logging."""
    return _SECRET_PATTERN.sub("[REDACTED_SECRET]", text)
