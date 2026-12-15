"""Encrypting the header values of private extensions at rest.

Header values are secrets (a token the user's own MCP server wants). They are
stored as one Fernet token per extension, made with the key in the persistent
Portcullis data directory. The key is generated on first start. If it is later
lost or replaced, the stored headers cannot be read; the extensions that need
them report an error until their headers are entered again. The key is never
printed or logged.
"""

from __future__ import annotations

import json
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from src.citadel_auth.secret_storage import ensure_key


class SecretBoxError(Exception):
    """A key that is not valid, or a token that cannot be read. The message is safe to show."""


def ensure_secrets_key(key_path: Path) -> str:
    """Read the persistent key or publish a complete new key without overwriting one."""
    try:
        return ensure_key(key_path).decode("ascii")
    except UnicodeDecodeError:
        raise SecretBoxError("ember-secrets.key is invalid. Restore the original key from a backup.") from None


class SecretBox:
    def __init__(self, key: str) -> None:
        try:
            self._fernet = Fernet(key.encode("ascii"))
        except (ValueError, TypeError, UnicodeEncodeError):
            raise SecretBoxError(
                "ember-secrets.key is invalid. Restore the original key from a backup."
            ) from None

    def encrypt_map(self, values: dict[str, str]) -> str:
        payload = json.dumps(values, separators=(",", ":")).encode("utf-8")
        return self._fernet.encrypt(payload).decode("ascii")

    def decrypt_map(self, token: str) -> dict[str, str]:
        try:
            loaded = json.loads(self._fernet.decrypt(token.encode("ascii")))
        except (InvalidToken, ValueError, UnicodeError):
            raise SecretBoxError("The stored headers can't be read") from None
        if not isinstance(loaded, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in loaded.items()
        ):
            raise SecretBoxError("The stored headers can't be read")
        return loaded
