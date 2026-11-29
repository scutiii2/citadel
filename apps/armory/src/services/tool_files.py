"""Remove internal download credentials from model-facing tool results."""
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel


def model_file_result(result: BaseModel) -> dict[str, Any]:
    """Return a detached result without signed download URLs at any depth."""
    def clean(value: Any) -> Any:
        if isinstance(value, dict):
            result = {key: clean(item) for key, item in value.items() if key != "download_url"}
            expires = value.get("expires_at")
            if isinstance(expires, (int, float)) and not isinstance(expires, bool):
                try:
                    result["expires_at_utc"] = datetime.fromtimestamp(expires, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                except (ValueError, OverflowError, OSError):
                    pass
            return result
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    return clean(result.model_dump())
