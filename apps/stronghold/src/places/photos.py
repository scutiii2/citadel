"""Photo files of the places record, one folder per account on the data volume."""

from __future__ import annotations

import asyncio
import re
import shutil
from pathlib import Path
from uuid import uuid4

from src.places import rules

_UID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_ID = re.compile(r"^[0-9a-f]{32}$")


def content_type(data: bytes) -> str:
    """The type by leading bytes; anything else is refused."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise rules.PlaceError(422, "Only JPEG, PNG and WebP photos are accepted.")


class PhotoFiles:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _folder(self, owner: str) -> Path:
        if not _UID.fullmatch(owner):
            raise rules.PlaceError(404, "No such photo.")
        return self._root / owner

    def _path(self, owner: str, photo_id: str) -> Path:
        if not _ID.fullmatch(photo_id):
            raise rules.PlaceError(404, "No such photo.")
        return self._folder(owner) / photo_id

    async def write(self, owner: str, data: bytes) -> str:
        photo_id = uuid4().hex
        path = self._path(owner, photo_id)

        def work() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        await asyncio.to_thread(work)
        return photo_id

    async def read(self, owner: str, photo_id: str) -> bytes:
        try:
            return await asyncio.to_thread(self._path(owner, photo_id).read_bytes)
        except FileNotFoundError:
            raise rules.PlaceError(404, "No such photo.") from None

    async def delete(self, owner: str, photo_id: str) -> None:
        await asyncio.to_thread(self._path(owner, photo_id).unlink, True)

    async def purge(self, owner: str) -> None:
        await asyncio.to_thread(shutil.rmtree, self._folder(owner), True)
