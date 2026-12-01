"""The shipped focus texts: the only thing a planner sees when it picks a worker."""

import json
from pathlib import Path

from src.agents.roles.orchestrator import catalog

AGENTS = Path(__file__).resolve().parents[1] / "agents"


def _shipped() -> list[dict]:
    rows = [{**json.loads(path.read_text(encoding="utf-8")), "id": path.stem} for path in AGENTS.glob("*.json")]
    return [row for row in rows if row.get("enabled", True)]


def test_focus_names_the_abilities_planners_must_find():
    focus = {row["id"]: row.get("focus", "") for row in _shipped()}
    assert "voices" in focus["shared-extensions"] and "probe" in focus["shared-extensions"]
    assert "crawl" in focus["researcher"]
    assert "password" in focus["mail-secrets"].lower()
    assert "email" in focus["mail-secrets"].lower()


def test_shipped_catalog_fits_without_dropping_a_line():
    rows = _shipped()
    assert catalog.build(rows).text == catalog.build(rows, 10**7).text
