"""The Bard, Scribe and Lens connections Stronghold holds: Treasury origin ids, a parent token and per-origin overrides."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from src.citadel_auth import secret_storage, settings_store
from src.tool_services import builtin

REQUIRED = {"bard": "Bard", "scribe": "Scribe", "reader": "Lens"}
TABLE = "tool_services"
_INTERNAL = frozenset({"builtin", "builtin_url", "builtin_token"})


def _empty() -> dict:
    return {"enabled": True, "service_id": None, "origins": [], "token": ""}


def _is_builtin(record: dict) -> bool:
    origins = record.get("origins", [])
    return bool(record.get("builtin")) or (bool(origins) and all(
        builtin.is_builtin_origin(origin.get("origin_id")) for origin in origins))


class ToolStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def _credentials(self, record: dict, *, encrypt: bool) -> dict:
        key_path = self._path.with_name("tool-services.key")

        def transform(value: str) -> str:
            if not value:
                return ""
            if encrypt:
                return secret_storage.seal(key_path, value)
            return secret_storage.unseal(key_path, value) if value.startswith(secret_storage.PREFIX) else value

        return {**record, "token": transform(record.get("token", "")),
                "origins": [{**origin, "header_value": transform(origin["header_value"])}
                            if origin.get("header_value") else origin for origin in record.get("origins", [])]}

    def _effective(self, name: str, saved: dict) -> dict:
        record = {**_empty(), **self._credentials(saved, encrypt=False)}
        configured = builtin.configuration(name) if not record["origins"] else None
        if configured is not None:
            url, token_file = configured
            record = {**record, "origins": [{"origin_id": builtin.origin_id(name)}], "builtin": True,
                      "builtin_url": url, "builtin_token": builtin.read_token(token_file)}
        return record

    def get(self, name: str) -> dict:
        saved = settings_store.read_all(self._path, TABLE).get(name, {})
        return self._effective(name, saved)

    def records(self) -> dict[str, dict]:
        saved = settings_store.read_all(self._path, TABLE)
        return {name: self._effective(name, saved.get(name, {})) for name in REQUIRED}

    def put(self, name: str, record: dict) -> None:
        saved = {key: value for key, value in record.items() if key not in _INTERNAL}
        saved["origins"] = [origin for origin in record.get("origins", [])
                            if not builtin.is_builtin_origin(origin.get("origin_id"))]
        settings_store.put(self._path, TABLE, name, self._credentials(saved, encrypt=True))

    def clear(self, name: str) -> None:
        settings_store.delete(self._path, TABLE, name)


def token_for(record: dict, origin: dict) -> str:
    """The origin's own token, else the connection's."""
    if builtin.is_builtin_origin(origin.get("origin_id")):
        return record.get("builtin_token", "")
    return origin.get("header_value") or record["token"]


def ready_status(name: str, record: dict, resolve: Callable[[str], str | None] | None = None) -> dict:
    label = REQUIRED[name]
    if not record["enabled"]:
        return {"ready": False, "reason": f"{label} is disabled in Stronghold Admin."}
    if _is_builtin(record):
        if not record.get("builtin_token"):
            return {"ready": False, "reason": f"{label}'s internal token file is missing or unreadable. Check the tool service."}
        return {"ready": True, "reason": None}
    if not record["origins"] or (resolve is not None and not any(resolve(origin["origin_id"]) for origin in record["origins"])):
        return {"ready": False, "reason": f"Configure {label} in Stronghold Admin."}
    if not all(token_for(record, origin) for origin in record["origins"]):
        return {"ready": False, "reason": f"Set the {label} token in Stronghold Admin."}
    return {"ready": True, "reason": None}


def view(name: str, record: dict, resolve: Callable[[str], str | None]) -> dict:
    """What the admin page may see: no token, only whether one is set."""
    is_builtin = _is_builtin(record)
    if is_builtin:
        origin_id = builtin.origin_id(name)
        origins = [{"origin_id": origin_id,
                    "origin": record.get("builtin_url") or builtin.origin_url(origin_id), "has_override": False}]
    else:
        origins = [{"origin_id": o["origin_id"], "origin": resolve(o["origin_id"]), "has_override": bool(o.get("header_value"))}
                   for o in record["origins"]]
    return {
        "name": name, "label": REQUIRED[name], "enabled": record["enabled"], "service_id": record["service_id"],
        "builtin": is_builtin,
        "has_token": bool(record.get("builtin_token")) if is_builtin else bool(record["token"]),
        "origins": origins,
        **ready_status(name, record, resolve),
    }
