"""Read-only MCP and slash-command entry for isolated mathematics."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import Context
from mcp.types import ToolAnnotations
from pydantic import Field

from src.capabilities.math import domain
from src.capabilities.math.contract import (Binding, CalculusOptions, ContinuationInput, MatrixOptions,
                                            DescribedEquation, SharedEquation, SolveResult, TableFormulaInput)
from src.capabilities.math.utils.replies import replies
from src.commands import command
from src.server import mcp
from src.services.identity_context import current_uid


@command(name="solve", description="Calculate an expression or solve recursive equation constraints")
@mcp.tool(
    meta={
        "keywords": ["math", "mathematics", "calculate", "equation", "solve", "algebra", "arithmetic", "complex", "formula"],
        "display_label": "Solving equations",
        "ai_explain_result": True,
    },
    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
)
async def tool_math_solve(
    equation: DescribedEquation,
    data: Annotated[list[Binding], Field(
        description=(
            "Bindings; use [] when none. Constant: {type:'constant',name:'m',value:5}. "
            "Reference: {type:'variable',name:'x',value:'m'}. "
            "Nested equation: {type:'equation',name:'b',value:{equation:'b = (p + 4) / q',data:[...]}}. "
            "Nested data inherits parent bindings and may shadow helper names. Unknowns and circular equations are solved together."
        ),
        max_length=64,
    )],
) -> dict[str, Any]:
    """Evaluate arithmetic or solve equations over complex numbers, preserving all
    solution branches and free parameters. Supported syntax: + - * / ^ **,
    parentheses, sin/cos/tan, inverse/hyperbolic variants, exp/log/sqrt/abs,
    constants pi, E, i/I. Return exact values and numeric approximations.
    Optional structured equation controls targets, domain, precision, numerical
    search, and calculation trace. Verification describes candidate checks;
    completeness separately states whether additional solutions may exist.
    Report verification.status. exact/certified are already verified.
    Recheck only unverified/conditional results or as specifically requested.
    On invalid, correct the input (write 5*x, not 5x) and call again once.
    Parametric results retain conditions; unresolved or timeout results do not
    establish absence of solutions. No input is executed as code. Replies leave
    out empty fields and internal evidence, and carry a result_id (kept 30
    minutes) that tool_math_continue accepts.
    """
    return replies.reply(await domain.desk.solve(equation, data), current_uid())


@command(name="batch", description="Evaluate the same formula over independent records")
@mcp.tool(
    meta={"keywords": ["math", "batch", "formula", "records", "calculate", "table", "equation"],
          "display_label": "Calculating formula records", "ai_explain_result": True},
    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
)
async def tool_math_batch(
    equation: SharedEquation,
    data: Annotated[list[Any], Field(min_length=1, max_length=32, description=(
        "Independent records: [{id:'row1',data:[{type:'constant',name:'x',value:5}]}]. "
        "Each record has its own recursive data bindings; id is optional. Errors stay local and order is preserved."
    ))],
    ctx: Context,
) -> dict[str, Any]:
    """Evaluate a formula or system for up to 32 records with two active workers.
    Clean final records contain id, values and result_id; other records retain
    status, conditions, verification and diagnostics under result. A 60-second batch deadline and
    aggregate input/output caps apply; retry unfinished records in smaller batches.
    Report clean rows as exact and other rows' verification.status. exact/certified are already verified.
    Recheck only unverified/conditional results or as specifically requested.
    On invalid, correct the input (write 5*x, not 5x) and call again once.
    """
    async def progress(event):
        await ctx.report_progress(event.completed, event.total, event.model_dump_json())
    return replies.reply(await domain.desk.batch(equation, data, progress=progress), current_uid())


@command(name="continue", description="Continue from one prior result with its conditions and units")
@mcp.tool(meta={"keywords": ["math", "continue", "previous", "result", "reuse", "substitute", "equation"],
                "display_label": "Continuing from a result"},
          annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def tool_math_continue(equation: SharedEquation, data: ContinuationInput) -> dict[str, Any]:
    """Reuse a selected prior solution or scalar value. Pass the earlier result's
    result_id in data.previous, select solution_index or slot:value and optional value_name.
    Extra bindings resolve parameters without dropping original restrictions.
    Approximate reuse needs allow_approximate:true and remains partial.
    Opaque conditions cannot be safely reused; supply original problem instead.
    """
    owner = current_uid()
    restored = replies.restore(data, owner)
    if isinstance(restored, SolveResult):
        return replies.reply(restored, owner)
    return replies.reply(await domain.desk.continue_from(equation, restored), owner)


@command(name="table", description="Apply a formula to an owned attached table page")
@mcp.tool(meta={"keywords": ["math", "table", "formula", "columns", "rows", "csv", "calculate"],
                "display_label": "Calculating table rows"},
          annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def tool_math_table(equation: SharedEquation, data: TableFormulaInput, ctx: Context) -> dict[str, Any]:
    """Map variables to exact numeric column names from an attached table_id.
    data includes columns, shared bindings, offset, and limit (1–32). Set
    data.total=true to also get the exact sum of the page's row values in
    `total`, instead of adding them with another call. Not for re-checking a
    sum or product of columns that tool_tables_aggregate already returned.
    Only current caller's tables are accessible. Raw stored cells bypass display
    rounding. Partial row results stream through MCP progress when requested.
    Clean final records contain id, values and result_id; other rows carry
    result.status and diagnostics. Follow source.next_offset for remaining rows.
    """
    from src.capabilities.tables.utils import tables
    from src.services.identity_context import current_username

    async def progress(event):
        await ctx.report_progress(event.completed, event.total, event.model_dump_json())
    result = await domain.desk.table(equation, data, registry=tables.registry, owner=current_username(), progress=progress)
    return replies.reply(result, current_uid())


@command(name="matrix", description="Compute exact bounded matrix operations")
@mcp.tool(meta={"keywords": ["math", "matrix", "determinant", "inverse", "rank", "rref", "linear", "algebra"],
                "display_label": "Computing the matrix"},
          annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def tool_math_matrix(
    operation: Literal["add", "subtract", "multiply", "transpose", "determinant", "inverse", "rank", "rref", "solve"],
    data: MatrixOptions,
) -> dict[str, Any]:
    """Calculate with one or two matrices, each at most 8 by 8. Entries are
    finite numbers or restricted numeric constant expressions. data also accepts
    precision and syntax:math/latex. solve interprets matrices as [A,b] for Ax=b.
    Structural operations require exact algebraic entries. Singular systems may
    be inconsistent or parametric; no inverse is returned for singular matrices.
    Report verification.status. exact/certified are already verified.
    Recheck only unverified/conditional results or as specifically requested.
    On invalid, correct the input (write 5*x, not 5x) and call again once.
    """
    return replies.reply(await domain.desk.matrix(operation, data), current_uid())


@command(name="calculus", description="Differentiate, integrate or take a limit with domain evidence")
@mcp.tool(meta={"keywords": ["math", "calculus", "derivative", "differentiate", "integral", "integrate", "limit"],
                "display_label": "Working the calculus"},
          annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def tool_math_calculus(expression: str, data: CalculusOptions) -> dict[str, Any]:
    """Differentiate (order 1–8), integrate or take a limit of restricted scalar
    expressions. data includes operation, variable, domain, precision, optional
    finite real integration bounds, and syntax:math/latex. A limit needs point
    (real constant, oo or -oo), takes direction both/left/right, and works in one
    call even where repeated derivatives would not. Indefinite integrals return
    primitive plus integration_constant; retain domain/branch conditions.
    Definite integrals require proven closed-interval continuity; improper
    integrals unsupported.
    Report verification.status. exact/certified are already verified.
    Recheck only unverified/conditional results or as specifically requested.
    On invalid, correct the input (write 5*x, not 5x) and call again once.
    """
    return replies.reply(await domain.desk.calculus(expression, data), current_uid())
