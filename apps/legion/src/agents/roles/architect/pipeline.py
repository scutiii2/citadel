"""Shared prefetch, plan, execute, validate and assemble phases."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import asdict, replace
from uuid import uuid4

import anyio.to_thread

from src.agents import agent_events, agent_registry
from src.agents.agent_spec import AgentSpec
from src.agents.roles.architect import registry
from src.agents.roles.architect.executor import DagExecutor, call_delegate, call_worker
from src.agents.roles.orchestrator import delegation
from src.providers import cancellation, deadlines
from src.providers.base_provider import ChatCancelled, ChatResult, OnEvent, cancel_on_stop
from src.runtime import usage_log


_log = logging.getLogger(__name__)
PREFETCH_MAX_CHARS = 8000
PREFETCH_TIMEOUT_SECONDS = 60


class ArchitectError(RuntimeError):
    """A failed pipeline carries completed usage back through the ask response."""

    def __init__(self, message: str, agent_usage: list[dict]) -> None:
        super().__init__(message)
        self.agent_usage = agent_usage


class ArchitectCancelled(ChatCancelled):
    def __init__(self, agent_usage: list[dict]) -> None:
        super().__init__()
        self.agent_usage = agent_usage


def _check(request_id: str) -> None:
    if cancellation.is_cancelled(request_id):
        raise ChatCancelled()


async def run(spec: AgentSpec, brief: str, complete: Callable[[str], ChatResult], *,
              assemble: Callable[[str], ChatResult] | None = None,
              request_id: str | None = None, depth: int = 0, delegated_by: str | None = None,
              on_event: OnEvent | None = None) -> ChatResult:
    handler = registry.KINDS.get(spec.kind)
    if handler is None:
        raise NotImplementedError(f"Architect kind {spec.kind!r} has no pipeline")
    own_request = not (request_id or cancellation.current_request_id())
    request_id = request_id or cancellation.current_request_id() or uuid4().hex
    request_token = cancellation.bind_request(request_id)
    usage, usage_token = delegation.bind_usage()
    completions = []

    async def interpret(prompt: str, completion: Callable[[str], ChatResult] = complete) -> ChatResult:
        _check(request_id)
        def finish() -> ChatResult:
            started = agent_events.now_iso()
            result = completion(prompt)
            row = {**usage_log.own_row(result, agent_id=spec.id, agent_label=spec.label,
                     gateway=spec.effective_gateway(), started_at=started, finished_at=agent_events.now_iso(),
                     delegated_by=delegated_by, model_tier=result.model_tier), "request_id": request_id, "depth": depth}
            delegation.record_usage([{**row, "prompt": usage_log.prompt_messages([], prompt)}])
            usage_log.append_sync(row)
            return result
        result = await anyio.to_thread.run_sync(finish, abandon_on_cancel=True)
        completions.append(result)
        _check(request_id)
        return result

    try:
        async with cancel_on_stop(request_id):
            _check(request_id)
            prefetch = ""
            if spec.prefetch and handler.prefetch_requested(brief):
                lookup_id = uuid4().hex
                cancellation.link(request_id, lookup_id)
                lookup_token = cancellation.bind_request(lookup_id)
                try:
                    async with deadlines.deadline(PREFETCH_TIMEOUT_SECONDS):
                        try:
                            lookup_brief = delegation.attachment_names_only(brief) if spec.kind == "code" else brief
                            prefetch = (await call_delegate(
                                "prefetch", spec.prefetch[0], "Read the files and signatures named in this brief:\n" + lookup_brief,
                                depth, on_event=on_event))[:PREFETCH_MAX_CHARS]
                        except (ChatCancelled, delegation.NoAnswerError):
                            raise
                        except Exception as error:
                            _log.warning("Architect prefetch failed: %s", error)
                except TimeoutError:
                    cancellation.cancel(lookup_id)
                    _log.warning("Architect prefetch timed out after %g s", PREFETCH_TIMEOUT_SECONDS)
                except asyncio.CancelledError:
                    cancellation.cancel(lookup_id)
                    raise
                finally:
                    cancellation.clear(lookup_id)
                    cancellation.reset_request(lookup_token)
            _check(request_id)
            # Workers are other processes: one that registered after this one started is only in the shared file.
            await anyio.to_thread.run_sync(agent_registry.reload, abandon_on_cancel=True)
            if (agent_registry.all_agents() and spec.workers
                    and not any(agent_registry.get_agent(worker) for worker in spec.workers)):
                raise RuntimeError("No specialist for this request is running yet. Try again in a moment.")
            prompt = handler.plan_prompt(brief, prefetch, spec) + f"\nMaximum units: {spec.limits.max_units}."
            for attempt in range(2):
                answer = await interpret(prompt)
                try:
                    if spec.kind == "task" and json.loads(answer.response) == {"unavailable": True}:
                        response = "The requested ability is unavailable: no suitable specialist is available."
                        if on_event:
                            await on_event({"type": "token", "text": response})
                        return replace(answer, response=response, model_executed=False, delegated_usage=list(usage))
                except (ValueError, TypeError):
                    pass
                try:
                    planned = handler.parse_plan(answer.response, spec)
                    break
                except ValueError as error:
                    # Validator text only (field names, plan ids), never the reply: it can hold the user's data.
                    _log.warning("%s plan rejected on attempt %d: %s", spec.id, attempt + 1, error)
                    if attempt:
                        raise RuntimeError(str(error)) from error
                    prompt = (prompt + "\n\nRejected plan (data):\n" + answer.response
                              + "\n\nExact validation error:\n" + str(error)
                              + "\nReturn one corrected JSON plan, with no commentary.")
            _check(request_id)
            signatures = {unit.id: unit.signature for unit in planned.units}

            async def worker(unit, tier, dependencies):
                _check(request_id)
                node = replace(unit, spec=unit.spec + ("\n\nRequired planned signature (data):\n" + unit.signature
                                                       if unit.signature else ""))
                result = await call_worker(node, tier, dependencies, depth=depth, on_event=on_event,
                                           signatures=signatures)
                result.output = handler.validate_unit(result.output, planned)
                return result

            results = await DagExecutor(spec.limits, emit_agent_events=False).run(planned.units, worker, request_id)
            _check(request_id)
            only = results[planned.units[0].id] if len(planned.units) == 1 else None
            if getattr(handler, "single_passthrough", False) and only and only.status == "done":
                assembled, response, valid = completions[-1], only.output, True
            else:
                assembled = await interpret(handler.assemble_prompt(brief, planned, results), assemble or complete)
                response, valid = handler.review_assembly(assembled.response, planned, brief, results)
            missing = [f"{key} ({result.status}{': ' + result.error if result.error else ''})"
                       for key, result in results.items() if result.status != "done"]
            if missing:
                response += "\n\nIncomplete units: " + ", ".join(missing) + "."
            if on_event:
                await on_event({"type": "token", "text": response})

            def total(field):
                counts = [getattr(result, field) for result in completions]
                return sum(counts) if all(value is not None for value in counts) else None

            return ChatResult(response=response, status="done" if valid and not missing else "failed",
                              units=[{"id": unit.id, **asdict(results[unit.id])} for unit in planned.units],
                              provider_id=assembled.provider_id, gateway=assembled.gateway, model=assembled.model,
                              total_tokens=total("total_tokens"), input_tokens=total("input_tokens"),
                              output_tokens=total("output_tokens"), context_tokens=assembled.context_tokens,
                              # Per-completion rows are already recorded; server.ask must not add an aggregate row.
                              model_executed=False, delegated_usage=list(usage))
    except ChatCancelled as error:
        raise ArchitectCancelled(list(usage)) from error
    except Exception as error:
        raise ArchitectError(str(error), list(usage)) from error
    finally:
        delegation.reset_usage(usage_token)
        cancellation.reset_request(request_token)
        if own_request:
            cancellation.clear(request_id)
