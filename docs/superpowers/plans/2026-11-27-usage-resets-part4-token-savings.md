# Usage resets, Part 4: token savings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task, in one
> session. Steps use checkbox (`- [ ]`) syntax for tracking. No subagent review, no commit per task.

**Goal:** The Analyst, the Reviewer and every agent offered `tool_math_solve` send fewer tool definition characters on
each model round.

**Architecture:** One schema annotation in Armory describes the solve equation's controls in text while Pydantic still
validates them in full. Two Legion agent files get narrower tool lists. Legion stops warning about a private-extension
glob, which the Reviewer's new list uses.

**Tech Stack:** Python, Pydantic, pytest; Legion agent JSON files.

**Spec:** `docs/superpowers/specs/2026-11-27-usage-resets-and-savings-design.md` (section "Token savings", items 2 to 4;
item 1 shipped in Part 1).

## Global Constraints

- `tool_math_solve` definition: at most 4,500 characters, counted as compact JSON of
  `{"name": "main__tool_math_solve", "description", "input_schema"}`. Today it is 7,406.
- The binding schema stays in the definition; the equation's controls are still validated in full.
- Analyst math tools: `tool_math_solve`, `tool_math_batch`, `tool_math_table` only.
- Reviewer allow list, exactly: `tool_math_*`, `tool_tables_*`, `tool_files_list`, `tool_files_inspect`,
  `tool_web_search`, `tool_web_readPage`, `tool_repo_*`, `tool_email_*`, `tool_gen_*`, `u_*`,
  `stronghold__tool_ticket_createTicket`.
- The Reviewer keeps image viewing. Legion attaches images and PDF pages itself to every delegable agent
  (`runtime/images.py`), whatever its tool list says. `tool_files_view` is hidden from tool lists and refused to models,
  so it does not belong in an allow list: there it would match nothing and log a startup warning.
- Tests run per task only: `cd apps/<service> && UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q <files>`
  (Armory math tests also need `-m ""`).
- `apps/armory/tests/math/test_tool.py` and `test_coverage_tool.py` already fail with `sqlite3.DatabaseError`; leave them
  and mention it once.

## Files

| File (under `apps/`) | Responsibility |
|---|---|
| `armory/src/capabilities/math/contract.py` | `DescribedEquation`: the short schema of the solve equation |
| `armory/src/capabilities/math/tool.py` | `tool_math_solve` uses it |
| `armory/tests/math/test_continuation.py` | size, shape and validation |
| `legion/agents/data-analyst.json`, `legion/agents/reviewer.json` | tool lists |
| `legion/src/tools/mcp_client/mcp_upstream.py` | no startup warning for `u_*` |
| `legion/tests/test_agent_spec.py`, `legion/tests/test_tool_scope.py` | the lists and the warning |
| `legion/README.md`, `legion/agents/README.md` | docs |

---

### Task 1: A shorter solve definition

**Files:** Modify `armory/src/capabilities/math/contract.py`, `tool.py`, `armory/tests/math/test_continuation.py`.

**Interfaces — Produces:** `DescribedEquation`, an `Annotated[RootEquation, ...]` for tool parameters.

- [ ] **Step 1: Add the failing test** at the end of `tests/math/test_continuation.py`:

```python
async def test_the_solve_definition_is_short_but_the_controls_are_validated_in_full():
    import json

    import pytest
    from mcp.server.fastmcp import FastMCP
    from src.capabilities.math.contract import EquationSpec, NumericalOptions, VariableAssumptions
    from src.capabilities.math.tool import tool_math_solve

    server = FastMCP("math-definition")
    server.add_tool(tool_math_solve)
    tool = (await server.list_tools())[0]
    schema = tool.inputSchema
    definition = {"name": f"main__{tool.name}", "description": tool.description, "input_schema": schema}
    described = schema["properties"]["equation"]["description"]

    assert len(json.dumps(definition, separators=(",", ":"))) <= 4500
    assert schema["properties"]["equation"]["anyOf"] == [{"type": "string"}, {"type": "object"}]
    assert set(schema["$defs"]) == {"ConstantBinding", "VariableBinding", "EquationBinding", "EquationValue"}
    # The model learns the controls from the text alone, so every one has to be named there.
    for model in (EquationSpec, NumericalOptions, VariableAssumptions):
        assert [name for name in model.model_fields if name not in described] == []

    controls = {"expression": "x^2 = 4", "domain": "real", "assumptions": {"x": {"positive": True}}}
    result = (await server.call_tool("tool_math_solve", {"equation": controls, "data": []}))[1]
    assert [s["values"]["x"]["exact"] for s in result["solutions"]] == ["2"]
    with pytest.raises(Exception, match="unknown"):
        await server.call_tool("tool_math_solve", {"equation": {"expression": "x=1", "unknown": True}, "data": []})
```

- [ ] **Step 2:** Run `pytest -q -m "" tests/math/test_continuation.py` in `apps/armory`. Expected: FAIL (length 7406).
- [ ] **Step 3: Implement.**

`contract.py`, directly after the `SharedEquation = ...` statement:

```python
# tool_math_solve's own equation: the controls are listed in text, which costs far less than their schemas.
DescribedEquation = Annotated[RootEquation, WithJsonSchema({
    "anyOf": [{"type": "string"}, {"type": "object"}],
    "description": (
        "Expression or equality string, e.g. y = m * b / 2 + x. Or an object {expression: string or list of "
        "equalities, ...controls}, controls:\n"
        "solve_for: [names]. domain: complex|real. precision: 15-100. syntax: math|latex. trace: bool.\n"
        "method: symbolic|auto|numeric|certified (certified: exact real rational-polynomial roots).\n"
        "numerical: {initial_guesses: [{x: 1}], bounds: {x: [0, 2]}}, with method auto or numeric (certified takes "
        "bounds only); roots are partial and approximate.\n"
        "assumptions: {x: {real, positive, nonnegative, nonzero, integer: bool, min, max: number}}.\n"
        "split_cases: bool. case_limit: 2-8. units, output_units: {name: unit}. result_unit: unit.\n"
        "Use explicit multiplication; complex numbers use i/I."
    ),
})]
```

Change the comment above `SharedEquation` to:

```python
# Tool definitions are sent to the model on every round, so only tool_math_solve lists the controls and the binding
# shapes. Both are still validated in full.
```

`tool.py`: in the contract import replace `RootEquation, SharedEquation` with `DescribedEquation, SharedEquation`, and
replace the whole `equation: Annotated[RootEquation, Field(...)],` parameter of `tool_math_solve` with:

```python
    equation: DescribedEquation,
```

- [ ] **Step 4:** Run `pytest -q -m "" tests/math/test_continuation.py tests/math/test_replies.py tests/math/test_workflows.py`.
  Expected: PASS.

---

### Task 2: Narrower tool lists

**Files:** Modify `legion/agents/data-analyst.json`, `legion/agents/reviewer.json`,
`legion/src/tools/mcp_client/mcp_upstream.py`, `legion/tests/test_agent_spec.py`, `legion/tests/test_tool_scope.py`.

- [ ] **Step 1: Write the failing tests.**

In `tests/test_agent_spec.py`, replace the whole function `test_reviewer_has_no_leftover_deny_for_removed_armory_tools`
with:

```python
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
```

In `tests/test_tool_scope.py`, after `test_warn_unmatched_tool_globs`:

```python
def test_a_private_extension_glob_is_not_reported_at_startup(monkeypatch, caplog):
    spec = AgentSpec(id="calc", label="Calculator", port=9103, llm=LlmSpec(provider="anthropic"),
                     tools=ToolScope(allow=("calc_*", "u_*")))
    monkeypatch.setattr(agent_spec, "_current", spec)
    with patch.object(mcp_upstream.client, "list_tools", return_value=[_tool("main__calc_add")]), \
         caplog.at_level(logging.WARNING, logger="src.tools.mcp_client.mcp_upstream"):
        mcp_upstream.warn_unmatched_tool_globs()
    assert "u_*" not in caplog.text
```

- [ ] **Step 2:** Run `pytest -q tests/test_agent_spec.py tests/test_tool_scope.py` in `apps/legion`. Expected: the three
  new tests FAIL.
- [ ] **Step 3: Implement.**

`agents/data-analyst.json`: in `tools.allow` replace the line `"tool_math_*",` with

```json
      "tool_math_solve",
      "tool_math_batch",
      "tool_math_table",
```

and in `instructions` replace

```text
Use tool_math_solve or tool_math_batch for other calculations and tool_math_continue for exact selected-result reuse, passing the earlier result_id as data.previous.
```

with

```text
Use tool_math_solve or tool_math_batch for other calculations.
```

`agents/reviewer.json`: replace `"tools": {},` with

```json
  "tools": {
    "allow": [
      "tool_math_*",
      "tool_tables_*",
      "tool_files_list",
      "tool_files_inspect",
      "tool_web_search",
      "tool_web_readPage",
      "tool_repo_*",
      "tool_email_*",
      "tool_gen_*",
      "u_*",
      "stronghold__tool_ticket_createTicket"
    ],
    "deny": []
  },
```

`mcp_upstream.py`, replace the loop at the end of `warn_unmatched_tool_globs` with:

```python
    for glob in dict.fromkeys(agent.tools.unmatched(names)):
        if glob.startswith(private_turn.TOOL_PREFIX):
            continue  # a private extension joins per turn, so none is listed at startup
        _log.warning("agent %s: tools glob %r matches no tool on any MCP connection", agent.id, glob)
```

- [ ] **Step 4:** Run `pytest -q tests/test_agent_spec.py tests/test_agent_files.py tests/test_tool_scope.py tests/test_private_upstream.py`.
  Expected: PASS.

---

### Task 3: Docs and the one commit

- [ ] **Step 1:** In `apps/legion/README.md` replace

```text
derived formulas over owned numeric table pages; it retains table discovery and
token-usage tools. Reviewer already permits math tools and now receives explicit
instructions for independent mathematical checks from the original problem.
```

with

```text
derived formulas over owned numeric table pages with `tool_math_solve`,
`tool_math_batch` and `tool_math_table`; it retains table discovery and
token-usage tools. Reviewer checks mathematics independently from the original
problem. Its tools are limited to mathematics, tables, file listing and
inspection, web search and page reading, repositories, email, generators,
private extensions and ticket filing. Attached images and PDF pages still reach it.
```

  In `apps/legion/agents/README.md` replace

```text
Data Analyst also permits math tools for attached-table formulas and reads the
requester’s token usage with `stronghold__tool_usage_summary`. Ember routes using the live
roster; Reviewer independently checks math through its existing permitted tools.
```

with

```text
Data Analyst also permits `tool_math_solve`, `tool_math_batch` and `tool_math_table` for
attached-table formulas and reads the requester’s token usage with
`stronghold__tool_usage_summary`. Ember routes using the live roster; Reviewer checks math
independently and is offered only the tools listed in `reviewer.json`.
```

- [ ] **Step 2:** Commit everything once:

```bash
git add apps/armory apps/legion
git commit -m "perf(agents): shorter solve definition and narrower Analyst and Reviewer tool lists"
```

  End the commit message with the attribution line the session gives.

- [ ] **Step 3:** Measure with a scratchpad script (import the Armory capability modules, then `os._exit(0)` after
  flushing output) the new definition size of `tool_math_solve` and the total definition characters offered to Analyst,
  Reviewer and Mathematician. Report them beside the earlier figures: Analyst 22,666, Reviewer 48,909, Mathematician
  15,392 (measured before Parts 1 to 3).
- [ ] **Step 4:** Report what changed, what was run and what was not, and that an agent override saved in Legion Admin
  hides the new tool list of that agent. Ask before publishing.
