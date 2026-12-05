"""TMDB token setting stored encrypted in Stronghold's settings database."""

from __future__ import annotations

from pathlib import Path

from src.citadel_auth import settings_store
from src.secret_box import SecretBox


TABLE = "watch"
KEY = "tmdb"


class TmdbToken:
    """Read and write the TMDB API read access token.

    The token is stored encrypted with SecretBox. Only whether it is set
    is visible to the admin UI; the token itself is write-only.
    """

    def __init__(self, path: Path, box: SecretBox) -> None:
        self._path = path
        self._box = box

    def get(self) -> str:
        """Return the plain token, or empty string if not set."""
        saved = settings_store.read_all(self._path, TABLE)
        token_doc = saved.get(KEY)
        if not token_doc:
            return ""
        try:
            decrypted = self._box.decrypt_map(token_doc)
        except Exception:
            return ""
        return decrypted.get("token", "")

    def set(self, token: str) -> None:
        """Set the token. Blank deletes the stored value."""
        if not token:
            settings_store.delete(self._path, TABLE, KEY)
            return
        encrypted = self._box.encrypt_map({"token": token})
        settings_store.put(self._path, TABLE, KEY, encrypted)

    def is_set(self) -> bool:
        """Whether a token is stored."""
        saved = settings_store.read_all(self._path, TABLE)
        return KEY in saved