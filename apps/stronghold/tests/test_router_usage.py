from types import SimpleNamespace

from src.turns.engine import _trace_parts, _usage_fields
from src.usage.rows import usage_rows


def test_router_attempt_trace_keeps_outcomes_without_prompt_or_keys():
    rows = [{"agent_id": "router", "provider_id": "laya", "model": "typed-decisions",
        "total_tokens": 10, "routing": {"ok": True, "reason": "", "duration_ms": 2,
            "agent_choice": "ops", "agent_uncertain": False, "policy_revision": "revision",
            "api_key": "must-not-appear", "subject": "private question"}} for _ in range(24)]
    agents, prompts = _trace_parts({"agent_usage": rows}, SimpleNamespace(steps=[]))
    assert len(agents) == 24
    assert agents[0]["routing"]["agent_choice"] == "ops"
    assert "api_key" not in agents[0]["routing"] and "subject" not in agents[0]["routing"]
    assert prompts == []
    assert sum(row["total_tokens"] for row in usage_rows({"agent_usage": rows})) == 240


def test_routed_answer_reports_the_whole_total_and_the_specialist_context():
    router = {"agent_id": "router", "model": "typed-decisions", "total_tokens": 10}
    analyst = {"agent_id": "data-analyst", "model": "claude-test", "total_tokens": 500,
        "context_tokens": 400, "context_window": 200000}
    fields = _usage_fields({"total_tokens": 0, "agent_usage": [router] * 24 + [analyst]})
    assert fields["turn_tokens"] == 740
    assert fields["agent_usage"][0]["context_tokens"] == 400
    assert fields["agent_usage"][0]["context_window"] == 200000
    assert _usage_fields({"total_tokens": 0, "agent_usage": [analyst]})["turn_tokens"] == 500
    assert _usage_fields({"total_tokens": 500, "agent_usage": [analyst]}) == {}
