"""The model gets short results; the full one stays in Armory under a result_id that continuation accepts."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from src.capabilities.math.contract import ContinuationInput, SolveRequest, SolveResult
from src.capabilities.math.utils.replies import MathReplies, ResultStore
from src.capabilities.math.utils.solver import solve_request

HEAVY = ("structured_conditions", "timings", "resources", "execution", "engine", "provenance")


def solved(equation, data=None):
    return solve_request(SolveRequest(equation=equation, data=data or []))


def test_a_reply_keeps_the_answer_and_leaves_out_what_only_a_continuation_needs():
    full = solved({"expression": "y=x", "assumptions": {"x": {"positive": True}}})
    short = MathReplies(ResultStore()).reply(full, "alice")
    assert short["result_id"].startswith("r_")
    assert short["status"] == full.status and short["completeness"] == full.completeness
    assert short["verification"]["status"] == full.verification.status
    assert short["solutions"][0]["values"]["y"]["exact"] == full.solutions[0].values["y"].exact
    assert not set(HEAVY) & set(short) and "structured_conditions" not in short["solutions"][0]
    assert "expression" not in short["solutions"][0]["values"]["y"]
    assert len(json.dumps(short)) < len(full.model_dump_json()) / 2


def test_a_variable_named_like_a_dropped_field_is_kept():
    short = MathReplies(ResultStore()).reply(solved("engine = expression + 1", [
        {"type": "constant", "name": "expression", "value": 2}]), "alice")
    assert short["solutions"][0]["values"]["engine"]["exact"] == "3"
    assert short["solutions"][0]["values"]["expression"]["exact"] == "2"


def test_an_unidentified_caller_gets_the_full_result():
    full = solved("2 + 2")
    assert MathReplies(ResultStore()).reply(full, "") == full.model_dump(mode="json")


@pytest.mark.parametrize("wrap", [
    lambda short: short["result_id"], lambda short: short, json.dumps, lambda short: {"result_id": short["result_id"]},
])
def test_a_result_id_or_the_short_result_restores_the_full_one_for_its_owner_only(wrap):
    replies = MathReplies(ResultStore())
    full = solved({"expression": "y=x", "assumptions": {"x": {"positive": True}}})
    data = ContinuationInput.model_validate({"previous": wrap(replies.reply(full, "alice"))})
    assert replies.restore(data, "alice").previous == full  # restrictions included
    for stranger in ("bob", ""):
        refused = replies.restore(data, stranger)
        assert isinstance(refused, SolveResult) and refused.status == "invalid" and "result_id" in refused.message


def test_a_short_result_without_its_id_is_refused_because_restrictions_would_be_lost():
    short = MathReplies(ResultStore()).reply(solved("y=1/x", [{"type": "constant", "name": "x", "value": 2}]), "alice")
    del short["result_id"]
    with pytest.raises(ValidationError, match="result_id"):
        ContinuationInput.model_validate({"previous": short})


def test_a_result_with_nothing_to_reuse_gets_no_id():
    short = MathReplies(ResultStore()).reply(SolveResult(status="invalid", message="No."), "alice")
    assert short == {"status": "invalid", "completeness": "unknown", "verification": short["verification"], "message": "No."}


def test_the_store_forgets_results_by_age_count_and_size():
    now = [0.0]
    store = ResultStore(ttl_seconds=10, per_owner=2, clock=lambda: now[0])
    result = SolveResult(status="unique", message="m")
    first, second, third = (store.put("a", result) for _ in range(3))
    other = store.put("b", result)
    assert store.get(first, "a") is None and store.get(second, "a") and store.get(third, "a") and store.get(other, "b")
    now[0] = 11
    assert store.get(third, "a") is None
    small = ResultStore(max_bytes=len(result.model_dump_json()) + 1)
    old, new = small.put("a", result), small.put("b", result)
    assert small.get(old, "a") is None and small.get(new, "b")


@pytest.mark.asyncio
async def test_the_tools_reply_short_and_continue_from_the_id_alone():
    from src.capabilities.math import tool  # noqa: F401 - registers the tools
    from src.server import mcp
    from src.services import identity_context

    token = identity_context._uid.set("u-1")
    try:
        first = (await mcp.call_tool("tool_math_solve", {"equation": "y=1/2", "data": []}))[1]
        assert "structured_conditions" not in first and first["result_id"]
        following = (await mcp.call_tool("tool_math_continue", {
            "equation": "z=y+1", "data": {"previous": first["result_id"]}}))[1]
        assert following["solutions"][0]["values"]["z"]["exact"] == "3/2"
        batch = (await mcp.call_tool("tool_math_batch", {"equation": "y = n + 1", "data": [
            {"id": "a", "data": [{"type": "constant", "name": "n", "value": 1}]}, None]}))[1]
        assert batch["records"][1]["result"]["status"] == "invalid"
        row = batch["records"][0]
        assert set(row) == {"id", "values", "result_id"}
        assert row["id"] == "a" and row["values"]["y"]["exact"] == "2"
        from_row = (await mcp.call_tool("tool_math_continue", {
            "equation": "z=y*3", "data": {"previous": row["result_id"]}}))[1]
        assert from_row["solutions"][0]["values"]["z"]["exact"] == "6"
    finally:
        identity_context._uid.reset(token)
