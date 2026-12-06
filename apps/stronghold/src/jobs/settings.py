"""JSearch API key and monthly request budget, stored in Stronghold's settings database."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from src.citadel_auth import settings_store
from src.secret_box import SecretBox

TABLE = "jobs"
KEY = "jsearch"


class JobsKey:
    """Read and write the JSearch API key.

    The key is stored encrypted with SecretBox. Only whether it is set
    is visible to the admin UI; the key itself is write-only.
    """

    def __init__(self, path: Path, box: SecretBox) -> None:
        self._path = path
        self._box = box

    def get(self) -> str:
        """Return the plain key, or empty string if not set."""
        saved = settings_store.read_all(self._path, TABLE)
        key_doc = saved.get(KEY)
        if not key_doc:
            return ""
        try:
            decrypted = self._box.decrypt_map(key_doc)
        except Exception:
            return ""
        return decrypted.get("key", "")

    def set(self, key: str) -> None:
        """Set the key. Blank deletes the stored value."""
        if not key:
            settings_store.delete(self._path, TABLE, KEY)
            return
        encrypted = self._box.encrypt_map({"key": key})
        settings_store.put(self._path, TABLE, KEY, encrypted)

    def is_set(self) -> bool:
        """Whether a key is stored."""
        saved = settings_store.read_all(self._path, TABLE)
        return KEY in saved


class Budget:
    """JSearch requests per calendar month (UTC), with a limit the admin sets."""

    def __init__(self, path: Path, *, clock=datetime.now) -> None:
        self._path, self._clock = path, clock

    def _month(self) -> str:
        return self._clock().strftime("%Y-%m")

    def limit(self) -> int:
        return int(settings_store.read_all(self._path, TABLE).get("limit", {}).get("n", 150))

    def set_limit(self, n: int) -> None:
        settings_store.put(self._path, TABLE, "limit", {"n": max(0, n)})

    def used(self) -> int:
        doc = settings_store.read_all(self._path, TABLE).get("usage", {})
        return int(doc.get("n", 0)) if doc.get("month") == self._month() else 0

    def take(self) -> bool:
        used = self.used()
        if used >= self.limit():
            return False
        settings_store.put(self._path, TABLE, "usage", {"month": self._month(), "n": used + 1})
        return True
