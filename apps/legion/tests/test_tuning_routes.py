# apps/legion/tests/test_tuning_routes.py
"""/agents/tuning: what portcullis's admin page reads and writes."""

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from src import server
from src.runtime import config_files, tuning_overrides


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "config_tuning.json"
    examples = Path(config_files.__file__).resolve().parents[2] / "configs"
    path.write_bytes((examples / "config_tuning.json").read_bytes())
    monkeypatch.setattr(config_files, "TUNING_PATH", path)
    monkeypatch.setattr(tuning_overrides, "PATH", tmp_path / "settings.db")
    monkeypatch.setattr(tuning_overrides, "_seen", None)
    return TestClient(server.mcp.streamable_http_app())


def test_get_returns_defaults_overrides_and_effective(client):
    body = client.get("/agents/tuning").json()
    assert body["overrides"] == {}
    assert body["defaults"]["token_limits"]["default"]["max_tool_rounds"] == 15
    assert body["effective"] == body["defaults"]
    assert "chains" not in body["defaults"]["classifier"]


def test_put_saves_and_returns_the_merged_view(client):
    response = client.put("/agents/tuning", json={"token_limits.default.max_tool_rounds": 20})
    assert response.status_code == 200
    body = response.json()
    assert body["overrides"] == {"token_limits.default.max_tool_rounds": 20}
    assert body["effective"]["token_limits"]["default"]["max_tool_rounds"] == 20
    assert body["defaults"]["token_limits"]["default"]["max_tool_rounds"] == 15


def test_put_null_resets_a_path(client):
    client.put("/agents/tuning", json={"token_limits.default.max_tool_rounds": 20})
    body = client.put("/agents/tuning", json={"token_limits.default.max_tool_rounds": None}).json()
    assert body["overrides"] == {}


def test_put_refuses_a_bad_change_and_saves_nothing(client):
    response = client.put("/agents/tuning", json={"token_limits.default.max_tool_rounds": 500, "classifier.auto_tier.min_confidence": 80})
    assert response.status_code == 400
    assert "max_tool_rounds" in response.json()["error"]
    assert client.get("/agents/tuning").json()["overrides"] == {}


def test_put_refuses_a_body_that_is_not_an_object(client):
    assert client.put("/agents/tuning", json=[1]).status_code == 400


def test_tool_call_settings_are_saved_with_the_other_tuning_edits(client):
    response = client.put("/agents/tuning", json={"tool_batch.max_parallel": 4, "token_limits.default.max_tool_rounds": 20})
    body = response.json()
    assert response.status_code == 200
    assert body["overrides"] == {"token_limits.default.max_tool_rounds": 20, "tool_batch.max_parallel": 4}
    assert body["effective"]["tool_batch"]["max_parallel"] == 4 and body["defaults"]["tool_batch"]["max_parallel"] == 8
    assert client.put("/agents/tuning", json={"tool_batch.max_parallel": None}).json()["overrides"] == {"token_limits.default.max_tool_rounds": 20}


def test_a_bad_tool_call_setting_saves_nothing_in_either_store(client):
    response = client.put("/agents/tuning", json={"token_limits.default.max_tool_rounds": 20, "tool_batch.max_parallel": 99})
    assert response.status_code == 400 and "max_parallel" in response.json()["error"]
    assert client.get("/agents/tuning").json()["overrides"] == {}


def test_budgets_are_tuning_edits_and_the_insights_route_lists_the_counters(client):
    from src.runtime import counters

    body = client.put("/agents/tuning", json={"budgets.daily_tokens_per_user": 5000, "budgets.turn_seconds": 120}).json()
    assert body["effective"]["budgets"] == {"turn_tokens": 100000, "turn_seconds": 120, "daily_tokens_per_user": 5000, "daily_tokens_per_agent": 0}
    assert client.put("/agents/tuning", json={"budgets.turn_seconds": 5}).status_code == 400
    counters.add("router.turns", 3)
    insight = client.get("/agents/insights?days=2").json()
    assert insight["days"] == 2 and insight["budgets"]["daily_tokens_per_user"] == 5000
    assert list(insight["history"].values())[0]["router.turns"] == 3
    assert client.get("/agents/insights?days=999").json()["days"] == 30
