"""Prior result reuse keeps exact values, units, conditions, and approximation scope."""

from __future__ import annotations

from src.capabilities.math.contract import SolveRequest
from src.capabilities.math.utils.continuation import build_continuation
from src.capabilities.math.utils.solver import solve_request


def previous(equation, data=None):
    return solve_request(SolveRequest(equation=equation, data=data or []))


def test_exact_fraction_result_can_feed_next_equation():
    old = previous("y=1/x", [{"type": "constant", "name": "x", "value": 2}])
    request = build_continuation("z=y+1", {"previous": old.model_dump()})
    result = solve_request(request)
    assert result.solutions[0].values["z"].exact == "3/2"


def test_reuse_preserves_assumed_positive_family_and_rejects_conflict():
    old = previous({"expression": "y=x", "assumptions": {"x": {"positive": True}}})
    request = build_continuation("z=y+1", {"previous": old.model_dump(), "bindings": [
        {"type": "constant", "name": "x", "value": -1},
    ]})
    assert solve_request(request).status == "inconsistent"


def test_numeric_result_requires_opt_in_and_never_becomes_exact():
    old = previous({"expression": "cos(x)=x", "method": "numeric", "numerical": {"initial_guesses": [{"x": 0.5}]}})
    from src.capabilities.math.utils.parser import MathInputError
    import pytest

    with pytest.raises(MathInputError):
        build_continuation("z=x+1", {"previous": old.model_dump()})
    result = solve_request(build_continuation("z=x+1", {"previous": old.model_dump(), "allow_approximate": True}))
    assert result.completeness == "partial"
    assert result.solutions[0].values["z"].exact is None
    assert result.provenance["approximate_inputs"] is True


def test_the_prior_result_stays_out_of_the_definition_sent_to_the_model():
    from src.capabilities.math.contract import ContinuationInput

    schema = ContinuationInput.model_json_schema()
    assert schema["properties"]["previous"]["anyOf"] == [{"type": "string"}, {"type": "object"}]
    assert not {"SolveResult", "Solution", "ParameterCase"} & set(schema.get("$defs", {}))


def test_shared_shapes_are_described_briefly_but_validated_in_full():
    import pytest
    from pydantic import TypeAdapter, ValidationError
    from src.capabilities.math.contract import ContinuationInput, EquationSpec, SharedEquation, TableFormulaInput

    equation = TypeAdapter(SharedEquation)
    assert "$defs" not in equation.json_schema()
    assert isinstance(equation.validate_python({"expression": "x=1"}), EquationSpec)
    with pytest.raises(ValidationError):
        equation.validate_python({"expression": "x=1", "unknown": True})
    for model in (ContinuationInput, TableFormulaInput):
        assert not {"ConstantBinding", "EquationValue"} & set(model.model_json_schema().get("$defs", {}))
    with pytest.raises(ValidationError):
        TableFormulaInput.model_validate({"table_id": "t", "columns": {"x": "x"}, "bindings": [{"type": "constant"}]})


def test_unitful_outputs_are_converted_back_before_reuse():
    old = previous({"expression": "v=d/t", "output_units": {"v": "km/h"}}, [
        {"type": "constant", "name": "d", "value": 100, "unit": "m"},
        {"type": "constant", "name": "t", "value": 5, "unit": "s"},
    ])
    result = solve_request(build_continuation("distance=v*duration", {"previous": old.model_dump(), "bindings": [
        {"type": "constant", "name": "duration", "value": 2, "unit": "s"},
    ]}))
    assert result.solutions[0].values["distance"].exact == "40"
    assert result.solutions[0].values["distance"].unit == "m"


def test_certified_exact_algebraic_root_is_reusable():
    old = previous({"expression": "x^2=2", "method": "certified", "domain": "real"})
    result = solve_request(build_continuation("z=x^2", {"previous": old.model_dump()}))
    assert result.solutions[0].values["z"].exact == "2"


def test_a_prior_result_passed_as_json_text_continues():
    old = previous({"expression": "x^2=4", "method": "certified"})  # no domain: certified means real
    assert old.status == "certified"
    result = solve_request(build_continuation("z=x^2", {"previous": old.model_dump_json()}))
    assert result.solutions[0].values["z"].exact == "4"


def test_unreadable_prior_text_is_refused():
    import pytest
    from src.capabilities.math.utils.parser import MathInputError

    with pytest.raises(MathInputError):
        build_continuation("z=1", {"previous": "not a result"})


def test_prior_verification_constraints_cannot_be_discarded_by_override():
    old = previous("y=x+1", [{"type": "constant", "name": "x", "value": 2}])
    result = solve_request(build_continuation("z=y", {"previous": old.model_dump(), "bindings": [
        {"type": "constant", "name": "y", "value": 999},
    ]}))
    assert result.status == "inconsistent"


def test_selected_root_cannot_be_overridden_with_another_valid_root():
    old = previous("x^2=1")
    selected = old.solutions[0].values["x"].exact
    other = 1 if selected == "-1" else -1
    result = solve_request(build_continuation("z=x", {"previous": old.model_dump(), "bindings": [
        {"type": "constant", "name": "x", "value": other},
    ]}))
    assert result.status == "inconsistent"


def test_real_family_cannot_be_reused_at_complex_parameter():
    old = previous({"expression": "y=x", "domain": "real"})
    result = solve_request(build_continuation("z=y", {"previous": old.model_dump(), "bindings": [
        {"type": "constant", "name": "x", "value": "I"},
    ]}))
    assert result.status == "inconsistent"


def test_approximate_symbolic_scalar_never_regains_exact_verification():
    old = previous("x+a", [{"type": "constant", "name": "a", "value": 0.1, "approximate": True}])
    result = solve_request(build_continuation("z=value", {"previous": old.model_dump(), "slot": "value", "allow_approximate": True,
        "bindings": [{"type": "constant", "name": "x", "value": 1}]}))
    assert result.status == "approximate" and result.completeness == "partial"
    assert result.verification.status == "numeric"
    assert result.solutions[0].values["z"].exact is None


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
