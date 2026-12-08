"""Fernet/AES-authenticated Credential Vault keeping secrets workspace-confined and masked."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from backend.app.config import get_settings


def _normalize_fernet_key(raw: str) -> bytes:
    cleaned = raw.strip()
    try:
        decoded = base64.urlsafe_b64decode(cleaned.encode("utf-8"))
        if len(decoded) == 32:
            return cleaned.encode("utf-8")
    except Exception:
        pass
    digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def mask_secret(secret: str) -> str:
    """Return a clean masked secret preview like '•••• 3k9z' without exposing plaintext."""
    cleaned = (secret or "").strip()
    if not cleaned:
        return "•••• none"
    tail = cleaned[-4:] if len(cleaned) >= 4 else cleaned[-2:]
    return f"•••• {tail}"


class CredentialVault:
    """Encrypts integration credentials at rest using workspace-local Fernet key."""

    def __init__(self, key_bytes: bytes | None = None) -> None:
        self._explicit_key = key_bytes

    def _resolve_key(self) -> bytes:
        if self._explicit_key:
            return self._explicit_key
        settings = get_settings()
        if settings.vault_secret_key.strip():
            return _normalize_fernet_key(settings.vault_secret_key)

        key_file: Path = settings.runtime_dir / ".vault.key"
        if key_file.exists():
            raw = key_file.read_text(encoding="utf-8").strip()
            if raw:
                return _normalize_fernet_key(raw)
        generated = Fernet.generate_key()
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(generated.decode("utf-8"), encoding="utf-8")
        return generated

    def _fernet(self) -> Fernet:
        return Fernet(self._resolve_key())

    def encrypt_secret(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        token = self._fernet().encrypt(plaintext.encode("utf-8"))
        return token.decode("utf-8")

    def decrypt_secret(self, ciphertext: str) -> str:
        if not ciphertext:
            return ""
        try:
            raw = self._fernet().decrypt(ciphertext.encode("utf-8"))
            return raw.decode("utf-8")
        except InvalidToken:
            return ""

    def encrypt_json(self, payload: dict[str, Any]) -> str:
        return self.encrypt_secret(json.dumps(payload))

    def decrypt_json(self, ciphertext: str) -> dict[str, Any]:
        text = self.decrypt_secret(ciphertext)
        if not text:
            return {}
        try:
            obj = json.loads(text)
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}


vault = CredentialVault()
