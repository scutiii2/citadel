"""The Bard, Scribe and Lens containers in Citadel's own compose stack, configured by startup variables."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from src.citadel_auth import checked_address

PREFIX = "builtin:"
_VARIABLES = {
    "bard": ("STRONGHOLD_BARD_URL", "STRONGHOLD_BARD_TOKEN_FILE"),
    "scribe": ("STRONGHOLD_SCRIBE_URL", "STRONGHOLD_SCRIBE_TOKEN_FILE"),
    "reader": ("STRONGHOLD_LENS_URL", "STRONGHOLD_LENS_TOKEN_FILE"),
}


def origin_id(name: str) -> str:
    return PREFIX + ("lens" if name == "reader" else name)


def is_builtin_origin(value: object) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def configuration(name: str) -> tuple[str, str] | None:
    """(url, token file) when both variables are set for this service."""
    names = _VARIABLES.get(name)
    if names is None:
        return None
    token_file = os.getenv(names[1], "").strip()
    try:
        url = checked_address(os.getenv(names[0]))
    except ValueError:
        return None
    return (url, token_file) if token_file else None


def origin_url(value: str) -> str | None:
    if not is_builtin_origin(value):
        return None
    name = value[len(PREFIX):]
    configured = configuration("reader" if name == "lens" else name)
    return configured[0] if configured else None


def read_token(token_file: str) -> str:
    """Read the token when needed; a missing or empty file means the tool has not started yet."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        with os.fdopen(os.open(Path(token_file), flags), encoding="ascii") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                return ""
            raw = handle.read(4097)
    except (OSError, ValueError):
        return ""
    token = raw.strip()
    return token if len(raw) <= 4096 and all(" " <= char <= "~" for char in token) else ""
