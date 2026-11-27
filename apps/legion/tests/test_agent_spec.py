"""agent_spec.py tests: defaults, every validation error, the set-level
checks (ports, exactly one entry), the AI_AGENT_FILE requirement, and the
env-var hand-off a child does before importing agent_config."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from src.agents import agent_spec
from src.agents.agent_spec import AgentSpecError, ToolScope
from tests.roster import write_extras


def _write(directory, name, data):
    path = directory / f"{name}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_load_file_applies_defaults(tmp_path):
    spec = agent_spec.load_file(_write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}))

    assert spec.id == "calc"
    assert spec.label == "calc"
    assert spec.port == 9103
    assert spec.enabled is True
    assert spec.entry is False
    assert spec.persona == ""
    assert spec.focus == ""
    assert spec.orchestrator is False
    assert spec.tools == ToolScope()
    assert spec.llm.provider == "anthropic"
    assert spec.llm.reasoning_effort == "off"
    assert spec.source == tmp_path / "calc.json"
    assert spec.llm.fallback_gateways == ()


def test_fallback_gateways_preserve_order_and_primary_environ(tmp_path, monkeypatch):
    spec = agent_spec.load_file(_write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {
        "provider": "anthropic", "fallback_gateways": [
            {"gateway": "openrouter", "model": "mapped"}, "bedrock"],
    }}))
    assert spec.llm.fallback_gateways == (
        agent_spec.GatewayChoice("openrouter", "mapped"), agent_spec.GatewayChoice("bedrock"))
    for key in ("AI_AGENT_PROVIDER", "AI_AGENT_GATEWAY", "AI_AGENT_MODEL", "AI_AGENT_PORT"):
        monkeypatch.setenv(key, "previous")
    agent_spec.apply_to_environ(spec)
    assert os.environ["AI_AGENT_GATEWAY"] == "claude"
    assert os.environ["AI_AGENT_MODEL"] == ""


def test_an_agent_holds_at_most_twenty_gateways(tmp_path):
    def spec(count):
        names = [f"backup{n}" for n in range(count)]
        return agent_spec.load_file(_write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {
            "provider": "anthropic", "fallback_gateways": names}}))
    assert len(spec(19).llm.fallback_gateways) == 19  # plus the primary: 20
    with pytest.raises(AgentSpecError, match=r"calc.json: llm.fallback_gateways allows at most 19"):
        spec(20)


@pytest.mark.parametrize("provider,value", [
    ("anthropic", "openrouter"), ("anthropic", None), ("anthropic", [{}]),
    ("anthropic", [{"gateway": ""}]), ("anthropic", [{"gateway": 3}]),
    ("anthropic", [{"gateway": "backup", "typo": True}]),
    ("anthropic", ["backup", "backup"]), ("anthropic", ["claude"]),
    ("anthropic", [True]), ("anthropic", [{"gateway": "backup", "model": 3}]),
    ("decision", ["backup"]),
])
def test_invalid_fallback_gateways_name_file_and_field(tmp_path, provider, value):
    path = _write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {
        "provider": provider, "fallback_gateways": value}})
    with pytest.raises(AgentSpecError, match=r"calc.json: llm.fallback_gateways"):
        agent_spec.load_file(path)


def test_laya_specialist_is_local_and_needs_no_generation_settings(tmp_path, monkeypatch):
    for key in ("AI_AGENT_PROVIDER", "AI_AGENT_GATEWAY", "AI_AGENT_MODEL", "AI_AGENT_PORT"):
        monkeypatch.setenv(key, os.getenv(key, ""))
    spec = agent_spec.load_file(_write(tmp_path, "triage-assistant", {"role": "specialist",
        "port": 9110, "llm": {"provider": "decision"}, "tools": {"deny": ["*"]},
    }))
    agent_spec.apply_to_environ(spec)
    assert os.environ["AI_AGENT_PROVIDER"] == "decision"
    assert os.environ["AI_AGENT_GATEWAY"] == "laya"
    assert not spec.tools.allows("any_tool")


@pytest.mark.parametrize("extra", [
    {"entry": True}, {"role": 'orchestrator'},
    {"role": "specialist", "llm": {"provider": "decision", "gateway": "openrouter"}},
    {"role": "specialist", "llm": {"provider": "decision", "model": "gpt-x"}},
    {"role": "specialist", "llm": {"provider": "decision", "max_tokens": 100}},
    {"role": "specialist", "llm": {"provider": "decision", "reasoning_effort": "high"}},
])
def test_laya_rejects_cloud_or_generation_configuration(tmp_path, extra):
    data = {"role": "specialist", "port": 9110, "llm": {"provider": "decision"}, **extra}
    with pytest.raises(AgentSpecError, match="decision"):
        agent_spec.load_file(_write(tmp_path, "triage-assistant", data))


def test_load_file_reads_every_field(tmp_path):
    data = {
        "label": "Ember",
        "port": 9100,
        "enabled": True,
        "entry": True,
        "llm": {
            "provider": "openai", "gateway": "azure", "model": "gpt-x", "temperature": 0.2,
            "reasoning_effort": "high", "max_tokens": 4096, "max_tool_rounds": 8,
        },
        "persona": "You coordinate.",
        "focus": "Everything.",
        "tools": {"allow": ["calc_*"], "deny": ["calc_secret"]},
        "role": 'orchestrator',
    }
    spec = agent_spec.load_file(_write(tmp_path, "orchestrator", data))

    assert spec.label == "Ember"
    assert spec.llm.gateway == "azure"
    assert spec.llm.temperature == 0.2
    assert spec.llm.max_tool_rounds == 8
    assert spec.tools == ToolScope(allow=("calc_*",), deny=("calc_secret",))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"role": "specialist", "llm": {"provider": "anthropic"}}, "port"),
        ({"role": "specialist", "port": 9100}, "llm"),
        ({"role": "specialist", "port": 9100, "llm": {}}, "llm.provider"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "gemini"}}, "llm.provider"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic"}, "colour": "red"}, "colour"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic", "temp": 1}}, "llm.temp"),
        ({"role": "specialist", "port": "9100", "llm": {"provider": "anthropic"}}, "port"),
        ({"role": "specialist", "port": 0, "llm": {"provider": "anthropic"}}, "port"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic", "temperature": 3}}, "llm.temperature"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic", "reasoning_effort": "max"}}, "llm.reasoning_effort"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic", "max_tokens": 0}}, "llm.max_tokens"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic"}, "tools": {"allow": "calc_*"}}, "tools.allow"),
        ({"port": 9100, "llm": {"provider": "anthropic"}, "role": 'orchestrator', "routing": {"laya": True}}, "routing"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic"}, "entry": "yes"}, "entry"),
        ({"role": "specialist", "port": None, "llm": {"provider": "anthropic"}}, "port"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic"}, "enabled": None}, "enabled"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic"}, "entry": None}, "entry"),
        ({"port": 9100, "llm": {"provider": "anthropic"}, "orchestrator": None}, "orchestrator"),
        ({"role": "specialist", "port": 9100, "llm": {"provider": "anthropic", "reasoning_effort": None}}, "llm.reasoning_effort"),
    ],
)
def test_load_file_rejects_bad_fields(tmp_path, data, message):
    with pytest.raises(AgentSpecError) as error:
        agent_spec.load_file(_write(tmp_path, "calc", data))
    assert "calc.json" in str(error.value)
    assert message in str(error.value)


def test_load_file_rejects_bad_json(tmp_path):
    path = tmp_path / "calc.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(AgentSpecError, match="calc.json"):
        agent_spec.load_file(path)


def test_load_file_rejects_a_bad_id(tmp_path):
    with pytest.raises(AgentSpecError, match="id"):
        agent_spec.load_file(_write(tmp_path, "Calc_Agent", {"role": "specialist", "port": 9100, "llm": {"provider": "anthropic"}}))


def test_load_dir_requires_exactly_one_entry(tmp_path):
    _write(tmp_path, "a", {"role": "specialist", "port": 9100, "llm": {"provider": "anthropic"}})
    _write(tmp_path, "b", {"role": "specialist", "port": 9101, "llm": {"provider": "anthropic"}})
    with pytest.raises(AgentSpecError, match="entry"):
        agent_spec.load_dir(tmp_path)

    _write(tmp_path, "a", {"role": "specialist", "port": 9100, "entry": True, "llm": {"provider": "anthropic"}})
    _write(tmp_path, "b", {"role": "specialist", "port": 9101, "entry": True, "llm": {"provider": "anthropic"}})
    with pytest.raises(AgentSpecError, match="a.json, b.json"):
        agent_spec.load_dir(tmp_path)


def test_load_dir_ignores_disabled_files_for_set_checks(tmp_path):
    _write(tmp_path, "a", {"role": "orchestrator", "port": 9100, "entry": True, "llm": {"provider": "anthropic"}})
    _write(tmp_path, "b", {"role": "specialist", "port": 9100, "entry": True, "enabled": False, "llm": {"provider": "anthropic"}})
    write_extras(tmp_path)

    specs = agent_spec.load_dir(tmp_path)

    assert [s.id for s in specs] == ["a", "architect", "b", "router", "worker"]


def test_load_dir_rejects_duplicate_ports(tmp_path):
    _write(tmp_path, "a", {"role": "specialist", "port": 9100, "entry": True, "llm": {"provider": "anthropic"}})
    _write(tmp_path, "b", {"role": "specialist", "port": 9100, "llm": {"provider": "anthropic"}})
    with pytest.raises(AgentSpecError, match="9100"):
        agent_spec.load_dir(tmp_path)


def test_load_dir_rejects_an_empty_directory(tmp_path):
    with pytest.raises(AgentSpecError, match="no agent files"):
        agent_spec.load_dir(tmp_path)


def test_tool_scope_allow_deny_and_unmatched():
    everything = ToolScope()
    assert everything.allows("anything") is True

    scope = ToolScope(allow=("calc_*", "convert_*"), deny=("calc_secret",))
    assert scope.allows("calc_add") is True
    assert scope.allows("calc_secret") is False
    assert scope.allows("weather_now") is False
    assert scope.unmatched(["calc_add", "calc_secret"]) == ["convert_*"]


def test_current_requires_ai_agent_file(monkeypatch):
    monkeypatch.delenv("AI_AGENT_FILE", raising=False)
    monkeypatch.setattr(agent_spec, "_current", None)
    with pytest.raises(AgentSpecError, match="AI_AGENT_FILE is not set"):
        agent_spec.current()


def test_effective_gateway_for_a_file_spec_ignores_the_env(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_AGENT_GATEWAY", "openrouter")
    spec = agent_spec.load_file(_write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}))
    assert spec.effective_gateway() is None


def test_current_reads_ai_agent_file_and_caches(tmp_path, monkeypatch):
    path = _write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}})
    monkeypatch.setenv("AI_AGENT_FILE", str(path))
    monkeypatch.setattr(agent_spec, "_current", None)

    first = agent_spec.current()
    path.write_text("{broken", encoding="utf-8")

    assert first.id == "calc"
    assert agent_spec.current() is first


def test_apply_to_environ_sets_provider_gateway_model_and_port(tmp_path, monkeypatch):
    for name in ("AI_AGENT_PROVIDER", "AI_AGENT_GATEWAY", "AI_AGENT_MODEL", "AI_AGENT_PORT"):
        monkeypatch.delenv(name, raising=False)
    spec = agent_spec.load_file(_write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {"provider": "openai"}}))

    agent_spec.apply_to_environ(spec)

    assert os.environ["AI_AGENT_PROVIDER"] == "openai"
    # No gateway in the file: pin the provider default so .env's
    # AI_AGENT_GATEWAY (loaded later with setdefault) cannot override it.
    assert os.environ["AI_AGENT_GATEWAY"] == "gpt"
    assert os.environ["AI_AGENT_MODEL"] == ""
    assert os.environ["AI_AGENT_PORT"] == "9103"


def test_llm_min_and_max_tier_are_read(tmp_path):
    spec = agent_spec.load_file(_write(tmp_path, "calc", {"role": "specialist",
        "port": 9103, "llm": {"provider": "anthropic", "min_tier": "light", "max_tier": "standard"},
    }))
    assert (spec.llm.min_tier, spec.llm.max_tier) == ("light", "standard")


def test_llm_tiers_default_to_unbounded(tmp_path):
    spec = agent_spec.load_file(_write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}))
    assert (spec.llm.min_tier, spec.llm.max_tier) == (None, None)


@pytest.mark.parametrize("key", ["min_tier", "max_tier"])
def test_unknown_tier_name_is_rejected(tmp_path, key):
    path = _write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic", key: "giant"}})
    with pytest.raises(AgentSpecError, match=f"llm.{key} must be one of: light, standard, heavy, extreme"):
        agent_spec.load_file(path)


def test_min_tier_above_max_tier_is_rejected(tmp_path):
    path = _write(tmp_path, "calc", {"role": "specialist",
        "port": 9103, "llm": {"provider": "anthropic", "min_tier": "heavy", "max_tier": "light"},
    })
    with pytest.raises(AgentSpecError, match="llm.min_tier 'heavy' is stronger than llm.max_tier 'light'"):
        agent_spec.load_file(path)


@pytest.mark.parametrize("key", ["min_tier", "max_tier"])
def test_laya_rejects_tier_bounds(tmp_path, key):
    path = _write(tmp_path, "triage", {"role": "specialist", "port": 9110, "llm": {"provider": "decision", key: "light"}})
    with pytest.raises(AgentSpecError, match="the decision provider does not accept"):
        agent_spec.load_file(path)


def test_default_gateway_per_provider():
    assert agent_spec.default_gateway("anthropic") == "claude"
    assert agent_spec.default_gateway("openai") == "gpt"
    assert agent_spec.default_gateway("decision") == "laya"
    assert agent_spec.default_gateway("unknown") is None


def test_roster_entry_tiers_default_to_empty():
    assert agent_spec.RosterEntry("calc", "Calculator", "Math.").tiers == ()
    tier = agent_spec.TierInfo("light", "haiku", "quick")
    assert agent_spec.RosterEntry("calc", "Calculator", "Math.", (tier,)).tiers == (tier,)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (None, None),
        ("http://10.0.0.5:9103", "http://10.0.0.5:9103/mcp"),
        ("https://agents.example.com/calc/mcp/", "https://agents.example.com/calc/mcp"),
    ],
)
def test_url_is_normalised(tmp_path, given, expected):
    data = {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}
    if given is not None:
        data["url"] = given
    assert agent_spec.load_file(_write(tmp_path, "calc", data)).url == expected


@pytest.mark.parametrize("bad", ["10.0.0.5:9103", "ftp://host/mcp", "http://host/mcp?x=1", "http://host:99999/mcp"])
def test_bad_url_is_refused(tmp_path, bad):
    with pytest.raises(AgentSpecError, match="url"):
        agent_spec.load_file(_write(tmp_path, "calc", {"role": "specialist", "port": 9103, "url": bad, "llm": {"provider": "anthropic"}}))


def test_repository_agent_roster_is_valid():
    specs = agent_spec.load_dir(agent_spec.AGENTS_DIR)
    assert any(spec.entry and spec.enabled for spec in specs)


def test_retired_agents_are_gone_and_merged_tools_are_covered():
    app_dir = Path(__file__).resolve().parents[1]
    for retired in ("scheduler", "planner", "usage-analyst"):
        assert not (app_dir / "agents" / f"{retired}.json").exists()
    analyst = agent_spec.load_file(app_dir / "agents" / "data-analyst.json")
    ops = agent_spec.load_file(app_dir / "agents" / "server-ops.json")
    assert analyst.tools.allows("stronghold__tool_usage_summary")
    assert ops.tools.allows("tool_srv_startApp") and ops.tools.allows("tool_srv_listApps")


def _tracked(agent_id):
    """An agent's tracked file and its tool scope: a machine's override may replace what load_file returns."""
    path = Path(__file__).resolve().parents[1] / "agents" / f"{agent_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    tools = data.get("tools", {})
    return data, agent_spec.ToolScope(allow=tuple(tools.get("allow", ())), deny=tuple(tools.get("deny", ())))


def test_reviewer_is_offered_only_what_it_checks_answers_with():
    data, scope = _tracked("reviewer")
    kept = ["tool_math_matrix", "tool_tables_rows", "tool_files_list", "tool_files_inspect", "tool_web_search",
            "tool_web_readPage", "tool_repo_grep", "tool_email_sendEmail", "tool_gen_getTotpCode", "u_notes__search",
            "stronghold__tool_ticket_createTicket"]
    dropped = ["tool_web_crawl", "tool_web_map", "tool_srv_listApps", "tool_pdf_merge", "tool_media_download",
               "extension__anything", "stronghold__tool_brain_write"]

    assert [name for name in kept if not scope.allows(name)] == []
    assert [name for name in dropped if scope.allows(name)] == []
    assert data.get("delegable", True)  # attached images and PDF pages reach delegable agents only


def test_analyst_is_offered_three_math_tools():
    data, scope = _tracked("data-analyst")
    math_tools = [f"tool_math_{name}" for name in ("solve", "batch", "continue", "table", "matrix", "calculus")]

    assert [name for name in math_tools if scope.allows(name)] == ["tool_math_solve", "tool_math_batch", "tool_math_table"]
    assert "tool_math_continue" not in data["instructions"]


def test_reviewer_cannot_use_skill_tools_and_ember_can():
    app_dir = Path(__file__).resolve().parents[1]
    skill_tools = ["tool_skill_propose", "tool_skill_search", "tool_skill_mark"]

    # The tracked JSON text: a machine's agent_overrides.json may replace either agent.
    reviewer = json.loads((app_dir / "agents" / "reviewer.json").read_text(encoding="utf-8"))
    ember = json.loads((app_dir / "agents" / "ember.json").read_text(encoding="utf-8"))
    scope = lambda data: agent_spec.ToolScope(allow=tuple(data["tools"].get("allow", ())), deny=tuple(data["tools"].get("deny", ())))
    stronghold = [f"stronghold__{name}" for name in skill_tools]
    assert not any(scope(reviewer).allows_explicitly(name) for name in stronghold)
    assert all(scope(ember).allows_explicitly(name) for name in stronghold)
    assert not any(scope(ember).allows(name) for name in skill_tools)  # Armory's copies are no longer offered to Ember
    brain = ["stronghold__tool_brain_search", "stronghold__tool_brain_read", "stronghold__tool_brain_list",
             "stronghold__tool_brain_write", "stronghold__tool_brain_update", "stronghold__tool_brain_propose",
             "stronghold__tool_stack_add"]
    assert "stronghold__tool_brain_propose" in ember["instructions"]
    assert all(scope(ember).allows_explicitly(name) for name in brain)
    assert not any(scope(reviewer).allows_explicitly(name) for name in brain)


def test_memory_recall_defaults_to_false_and_loads_true(tmp_path):
    base = {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}
    assert agent_spec.load_file(_write(tmp_path, "calc", base)).memory_recall is False
    assert agent_spec.load_file(_write(tmp_path, "calc", {**base, "memory_recall": True})).memory_recall is True


@pytest.mark.parametrize("flag, bad", [("memory_recall", "yes"), ("skill_recall", "yes"), ("delegable", "no"), ("plan_tool", "no")])
def test_a_flag_must_be_a_boolean(tmp_path, flag, bad):
    path = _write(tmp_path, "calc", {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}, flag: bad})
    with pytest.raises(AgentSpecError, match=flag):
        agent_spec.load_file(path)


@pytest.mark.parametrize("flag", ["memory_recall", "skill_recall", "skill_learning"])
def test_laya_cannot_recall_memory_or_use_skills(tmp_path, flag):
    path = _write(tmp_path, "triage", {"role": "specialist", "port": 9110, "llm": {"provider": "decision"}, "tools": {"deny": ["*"]}, flag: True})
    with pytest.raises(AgentSpecError, match=flag):
        agent_spec.load_file(path)


def test_skill_recall_defaults_to_false_and_loads_true(tmp_path):
    base = {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}
    assert agent_spec.load_file(_write(tmp_path, "calc", base)).skill_recall is False
    assert agent_spec.load_file(_write(tmp_path, "calc", {**base, "skill_recall": True})).skill_recall is True


def test_skill_learning_defaults_to_false_loads_true_and_must_be_a_boolean(tmp_path):
    base = {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}
    assert agent_spec.load_file(_write(tmp_path, "calc", base)).skill_learning is False
    assert agent_spec.load_file(_write(tmp_path, "calc", {**base, "skill_learning": True})).skill_learning is True
    with pytest.raises(AgentSpecError, match="skill_learning"):
        agent_spec.load_file(_write(tmp_path, "calc", {**base, "skill_learning": "yes"}))


def test_only_the_entry_agent_recalls_skills_and_nobody_learns_them_by_default():
    # The tracked JSON text, not load_dir or load_file: a machine's agent_overrides.json may replace any agent.
    files = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in agent_spec.AGENTS_DIR.glob("*.json")}
    assert [name for name, data in sorted(files.items()) if data.get("skill_recall")] == ["ember"]
    # Learning bills an extra model call per qualifying turn: an operator switches it on per agent.
    assert [name for name, data in files.items() if data.get("skill_learning")] == []


def test_only_the_entry_agent_has_memory_recall_on():
    specs = {spec.id: spec for spec in agent_spec.load_dir(agent_spec.AGENTS_DIR)}
    assert specs["ember"].entry and specs["ember"].memory_recall is True
    assert [agent_id for agent_id, spec in specs.items() if spec.memory_recall] == ["ember"]


def test_an_override_replaces_the_tracked_file_and_can_add_an_agent(tmp_path):
    (tmp_path / "ember.json").write_text(json.dumps(
        {"role": "orchestrator", "port": 9100, "entry": True, "llm": {"provider": "anthropic"}}), encoding="utf-8")
    write_extras(tmp_path)
    overrides = tmp_path / ".overrides"
    overrides.mkdir()
    (overrides / "agent_overrides.json").write_text(json.dumps({
        "ember": {"role": "orchestrator", "port": 9100, "entry": True, "llm": {"provider": "anthropic", "max_tier": "light"}},
        "calc": {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}},
    }), encoding="utf-8")
    specs = {spec.id: spec for spec in agent_spec.load_dir(tmp_path)}
    assert specs["ember"].llm.max_tier == "light"
    assert "calc" in specs
    assert agent_spec.load_file(tmp_path / "calc.json").port == 9103


def test_delegable_defaults_to_true_and_loads_false(tmp_path):
    base = {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}
    assert agent_spec.load_file(_write(tmp_path, "calc", base)).delegable is True
    assert agent_spec.load_file(_write(tmp_path, "calc", {**base, "delegable": False})).delegable is False


def test_plan_tool_defaults_to_true_and_loads_false(tmp_path):
    base = {"role": "specialist", "port": 9103, "llm": {"provider": "anthropic"}}
    assert agent_spec.load_file(_write(tmp_path, "calc", base)).plan_tool is True
    assert agent_spec.load_file(_write(tmp_path, "calc", {**base, "plan_tool": False})).plan_tool is False


