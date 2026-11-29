"""Remove internal download credentials from model-facing tool results."""
from typing import Any

from pydantic import BaseModel


def model_file_result(result: BaseModel) -> dict[str, Any]:
    """Return a detached result without signed download URLs at any depth."""
    def clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if key != "download_url"}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    return clean(result.model_dump())
