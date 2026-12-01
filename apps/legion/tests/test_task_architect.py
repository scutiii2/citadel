"""TaskArchitect picks specialists from its workers list; canned completions, no network."""

import asyncio
import json
from dataclasses import replace

import pytest

from src.agents import agent_registry, agent_spec
from src.agents.roles.architect import pipeline, registry
from src.agents.roles.architect.task import TaskArchitect
from src.agents.roles.orchestrator import delegation
from src.providers.base_provider import ChatResult


def unit(id="a", agent="mathematician", **extra):
    return {"id": id, "agent": agent, "spec": f"Do {id}.", "depends_on": [], "effect": "read",
            "tier_hint": "light", **extra}


def plan(*units):
    return json.dumps({"units": list(units or [unit()])})


@pytest.fixture
def spec(monkeypatch):
    value = replace(agent_spec.current(), id="task-architect", role="architect", kind="task", entry=False,
                    workers=("mathematician", "researcher"), prefetch=(), plan_tool=False)
    monkeypatch.setattr(agent_spec, "_current", value)
    return value


def run(spec, responses, worker):
    responses, prompts = iter(responses), []
    def complete(prompt):
        prompts.append(prompt)
        return ChatResult(response=next(responses), total_tokens=15, input_tokens=10, output_tokens=5)
    delegation_call = delegation.call
    delegation.call = worker
    try:
        return asyncio.run(pipeline.run(spec, "brief", complete)), prompts
    finally:
        delegation.call = delegation_call


def test_registered_and_spec_accepts_the_kind():
    assert "task" in registry.KINDS and "task" in agent_spec.ARCHITECT_KINDS


def test_no_suitable_worker_returns_unavailable_without_dispatch(spec):
    def worker(*args, **kwargs):
        raise AssertionError("must not dispatch")
    result, prompts = run(spec, ['{"unavailable": true}'], worker)
    assert "ability is unavailable" in result.response
    assert "never substitute an unrelated worker" in prompts[0]


def test_one_unit_returns_the_specialist_answer_without_assembly(spec):
    calls = []
    def worker(agent_id, question, depth, model_tier=None, reasoning_effort=None):
        calls.append((agent_id, question))
        return "42"
    result, prompts = run(spec, [plan()], worker)
    assert result.response == "42" and result.status == "done"
    assert calls == [("mathematician", "Do a.")] and len(prompts) == 1


def test_chain_passes_results_on_and_assembles(spec):
    calls = []
    def worker(agent_id, question, depth, model_tier=None, reasoning_effort=None):
        calls.append((agent_id, question))
        return "first result" if agent_id == "researcher" else "second result"
    nodes = plan(unit("a", "researcher"), unit("b", depends_on=["a"]))
    result, prompts = run(spec, [nodes, "final reply"], worker)
    assert result.response == "final reply" and len(prompts) == 2
    assert calls[1][0] == "mathematician" and "first result" in calls[1][1]


@pytest.mark.parametrize("bad,message", [
    (plan(unit(agent="server-ops")), "must be one of"),
    (json.dumps({"units": [{**unit(), "extra": 1}]}), "unknown or missing field"),
    (plan(unit(effect="maybe")), "effect must be read or write"),
    (plan(unit(depends_on=["missing"])), "unknown dependency"),
    ("not json", "Invalid plan JSON"),
])
def test_invalid_plans_are_refused(spec, bad, message):
    with pytest.raises(ValueError, match=message):
        registry.KINDS["task"].parse_plan(bad, spec)


def test_units_limit_is_in_prompt_and_rejection_logs_only_shape(spec, caplog):
    handler = registry.KINDS["task"]
    prompt = handler.plan_prompt("brief", "", spec)
    assert f"1 to {spec.limits.max_units}" in prompt
    assert "group" in prompt.lower()
    with pytest.raises(ValueError, match="units must contain"):
        handler.parse_plan(json.dumps({"units": ["private data"] * (spec.limits.max_units + 1)}), spec)
    assert "list" in caplog.text and str(spec.limits.max_units + 1) in caplog.text
    assert "private data" not in caplog.text


def test_plan_prompt_lists_only_registered_workers(monkeypatch, spec):
    monkeypatch.setattr(agent_registry, "get_agent",
                        lambda key: {"focus": f"{key} focus"} if key == "mathematician" else None)
    prompt = registry.KINDS["task"].plan_prompt("2+2", "", spec)
    assert "mathematician focus" in prompt and "researcher" not in prompt


from src.agents.roles.architect.types import NodeResult


def kind_spec(spec, kind, *workers):
    return replace(spec, kind=kind, workers=workers)


@pytest.mark.parametrize("kind,workers,good,bad", [
    ("review", ("mathematician", "researcher", "reviewer"),
     [unit("a", "researcher"), unit("b", "researcher"), unit("c", "reviewer", depends_on=["a", "b"])],
     [unit("a", "researcher")]),
    ("review", ("mathematician", "reviewer"),
     [unit("a"), unit("b", "reviewer", depends_on=["a"])],
     [unit("a", "reviewer")]),
    ("writing", ("researcher", "mathematician"),
     [unit("o"), unit("s1", depends_on=["o"]), unit("s2", depends_on=["o"])],
     [unit("o"), unit("s1", depends_on=["o"]), unit("s2")]),
    ("operations", ("researcher", "mathematician"),
     [unit("r"), unit("w", effect="write", depends_on=["r"]), unit("v", depends_on=["w"])],
     [unit("r"), unit("w", effect="write", depends_on=["r"])]),
])
def test_kind_rules_accept_a_good_plan_and_refuse_a_bad_one(spec, kind, workers, good, bad):
    handler, current = registry.KINDS[kind], kind_spec(spec, kind, *workers)
    assert len(handler.parse_plan(plan(*good), current).units) == len(good)
    with pytest.raises(ValueError):
        handler.parse_plan(plan(*bad), current)


def test_a_rejected_plan_logs_its_reason(spec, caplog):
    current = kind_spec(spec, "writing", "mathematician")
    bad = plan(unit("o"), unit("s", depends_on=["o"]), unit("email", depends_on=["s"]))
    good = plan(unit("o"), unit("s", depends_on=["o"]))
    result, prompts = run(current, [bad, good, "Joined"], lambda *a, **k: "text")
    assert result.response == "Joined" and "Plan no other units" in prompts[0]
    assert "task-architect plan rejected on attempt 1: a long text needs one outline unit" in caplog.text


def test_review_architect_accepts_answer_without_reserved_reviewer(spec):
    from src.runtime import tool_filter
    current = kind_spec(spec, "review", "mathematician")
    handler = registry.KINDS["review"]
    token = tool_filter.bind({tool_filter.REVIEW_RESERVED, "agent:reviewer"})
    try:
        assert len(handler.parse_plan(plan(unit()), current).units) == 1
        assert "review follows automatically" in handler.plan_prompt("brief", "", current)
        with pytest.raises(ValueError):
            handler.parse_plan(plan(unit(agent="reviewer")), current)
    finally:
        tool_filter.reset(token)
    with pytest.raises(ValueError, match="review plan needs"):
        handler.parse_plan(plan(unit()), current)


def test_operations_refuses_a_write_with_no_read_before_it(spec):
    current = kind_spec(spec, "operations", "mathematician")
    with pytest.raises(ValueError, match="depend on a read unit"):
        registry.KINDS["operations"].parse_plan(plan(unit("w", effect="write")), current)


def test_data_flags_figures_no_specialist_produced(spec):
    handler = registry.KINDS["task"]
    results = {"a": NodeResult("done", output="The total is 1,250 across 8 rows.")}
    kept, _ = handler.review_assembly("Total 1250 over 8 rows.", None, "sum the table", results)
    assert "Figures not found" not in kept
    flagged, _ = handler.review_assembly("Total 9999 over 8 rows.", None, "sum the table", results)
    assert "Figures not found in any specialist result" in flagged and "9999" in flagged and "1250" not in flagged.split("result")[-1]


def test_plan_prompt_keeps_table_arithmetic_with_the_analyst():
    from types import SimpleNamespace

    from src.agents.roles.architect.task import TaskArchitect

    def prompt(*workers):
        spec = SimpleNamespace(kind="task", workers=workers, limits=SimpleNamespace(max_units=6))
        return TaskArchitect().plan_prompt("brief", "", spec)

    assert "belongs to data-analyst" in prompt("data-analyst", "mathematician")
    assert "belongs to data-analyst" not in prompt("mathematician")


def _registered_elsewhere(*ids):
    """Another process's registrations: written to the shared file, this process's copy untouched."""
    agent_registry._CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    agent_registry._write(agent_registry._CONFIG_PATH, [
        {"id": key, "label": key, "url": f"http://{key}/mcp", "role": "specialist", "focus": f"{key} focus"}
        for key in ids])


def test_a_worker_that_started_after_the_architect_is_planned_with(spec):
    _registered_elsewhere("mathematician")
    result, prompts = run(spec, [plan()], lambda *a, **k: "42")
    assert "mathematician focus" in prompts[0] and result.response == "42"


def test_no_running_worker_is_reported_without_asking_the_model(spec):
    _registered_elsewhere("task-architect")

    def never(*args, **kwargs):
        raise AssertionError("must not dispatch")

    with pytest.raises(pipeline.ArchitectError, match="running yet"):
        run(spec, [], never)


def test_a_chain_of_analyst_units_runs_as_one_turn(spec):
    calls = []
    def worker(agent_id, question, depth, model_tier=None, reasoning_effort=None):
        calls.append((question, model_tier))
        return "figures"
    nodes = plan(unit("a", "data-analyst"), unit("b", "data-analyst", depends_on=["a"], tier_hint="standard"))
    result, prompts = run(replace(spec, workers=("data-analyst",)), [nodes], worker)
    assert result.response == "figures" and len(prompts) == 1
    (question, tier), = calls
    assert "Do a." in question and "Do b." in question and tier == "standard"


@pytest.mark.parametrize("units,expected", [
    # Independent Analyst units merge too.
    ([unit("a", "data-analyst"), unit("b", "data-analyst")], {"a": ()}),
    # A unit that depended on the merged one now waits for the one that stays.
    ([unit("a", "data-analyst"), unit("b", "data-analyst", depends_on=["a"]),
      unit("c", "researcher", depends_on=["b"])], {"a": (), "c": ("a",)}),
    # Another specialist's result comes between them, so both stay.
    ([unit("a", "data-analyst"), unit("r", "researcher", depends_on=["a"]),
      unit("b", "data-analyst", depends_on=["r"])], {"a": (), "r": ("a",), "b": ("r",)}),
    # Merging here would make a cycle (b -> r -> x -> a).
    ([unit("b", "data-analyst"), unit("r", "researcher", depends_on=["b"]),
      unit("x", "researcher", depends_on=["r"]), unit("a", "data-analyst", depends_on=["x"])],
     {"b": (), "r": ("b",), "x": ("r",), "a": ("x",)}),
    # Other specialists keep the plan as written.
    ([unit("a", "researcher"), unit("b", "researcher", depends_on=["a"])], {"a": (), "b": ("a",)}),
])
def test_only_analyst_units_with_nothing_between_them_merge(spec, units, expected):
    planned = TaskArchitect().parse_plan(plan(*units), replace(spec, workers=("data-analyst", "researcher")))
    assert {u.id: u.depends_on for u in planned.units} == expected
    assert all(u.needs_body_of == u.depends_on for u in planned.units)


QUESTION = {"text": "App crashes on login",
            "questions": {"urgency": {"type": "score", "instructions": "How urgent?", "criteria": ["low", "high"]}}}


@pytest.fixture
def triage(spec, monkeypatch):
    entries = {"triage-assistant": {"focus": "Send the question as JSON.", "provider": "decision"},
               "mathematician": {"focus": "math"}}
    monkeypatch.setattr(agent_registry, "get_agent", entries.get)
    monkeypatch.setattr(agent_registry, "reload", lambda: None)
    return replace(spec, workers=("mathematician", "triage-assistant"))


@pytest.mark.parametrize("written", [QUESTION, json.dumps(QUESTION)], ids=["object", "text"])
def test_a_decision_step_reaches_the_worker_as_json_text(triage, written):
    received = []
    def worker(agent_id, question, depth, model_tier=None, reasoning_effort=None):
        received.append(question)
        return "urgency: high"
    result, prompts = run(triage, [plan(unit(agent="triage-assistant", spec=written))], worker)
    assert result.status == "done"
    assert [json.loads(question) for question in received] == [QUESTION]
    assert "Decision workers (triage-assistant) read only JSON" in prompts[0]


def test_a_prose_decision_step_is_rejected_and_rewritten_before_anything_runs(triage):
    received = []
    def worker(agent_id, question, depth, model_tier=None, reasoning_effort=None):
        received.append(question)
        return "urgency: high"
    prose = unit(agent="triage-assistant", spec="Classify: App crashes on login")
    result, prompts = run(triage, [plan(prose), plan(unit(agent="triage-assistant", spec=QUESTION))], worker)
    assert result.status == "done" and len(received) == 1
    assert "units[0].spec: Invalid decision request: the question must be JSON" in prompts[1]


def test_an_object_spec_stays_invalid_for_other_workers(triage):
    with pytest.raises(ValueError, match=r"units\[0\].spec must be a non-empty string"):
        TaskArchitect().parse_plan(plan(unit(spec=QUESTION)), triage)
