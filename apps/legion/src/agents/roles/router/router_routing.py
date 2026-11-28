"""Entry-turn routing orchestration; Router recommends, Legion authorizes and dispatches."""
from __future__ import annotations

import logging
from uuid import uuid4

from src.agents import agent_routing, agent_spec
from src.agents.roles.orchestrator import auto_route, context_summarizer, delegation
from src.agents.roles.router import router_client
from src.agents.roles.router.router_contract import RouteCandidate, RouteRequest, RouteTier
from src.runtime import counters
from src.providers import cancellation, model_tiers
from src.providers.base_provider import ChatCancelled, step_event


def candidate(entry):
    return RouteCandidate(id=entry.id, label=entry.label[:240], focus=entry.focus[:240],
        tiers=[RouteTier(tier=t.tier, id=t.id, use_for=t.use_for) for t in entry.tiers])


def _summary(result, chosen, tier, roster, spec):
    """One-line routing outcome for the step card: chosen agent and, when picked, model tier."""
    delegated = not result.agent.uncertain and chosen not in (None, "none")
    label = next((e.label for e in roster if e.id == chosen), chosen) if delegated else spec.label
    text = f"Agent: {label}" + (f" · Model: {tier}" if tier else "")
    if delegated and result.alternatives:
        near = [next((e.label for e in roster if e.id == i), i) for i in result.alternatives]
        text += " · Also close: " + ", ".join(near)
    return text


async def route_turn(question, history, on_event, request_id, depth, explicit_tier=None):
    spec = agent_spec.current()
    if depth or not spec.entry or not spec.orchestrator or spec.internal_role:
        return None, None, ""
    if not question.strip() or (explicit_tier and explicit_tier not in agent_spec.TIERS):
        # Preserve the ordinary resolver's default+note behavior for unknown tiers.
        return None, None, ""
    if cancellation.is_cancelled(request_id):
        raise ChatCancelled()
    roster = auto_route.routable(await agent_routing.roster_for())
    previous = auto_route._last_assistant(history)
    subject = f"Previous assistant message: {previous[-600:]}\n\nUser message: {question}" if previous else question
    if len(subject) > 100000 or len(roster) > 100:
        return None, None, ""
    brief = await context_summarizer.routing_brief(question, history, request_id)
    if cancellation.is_cancelled(request_id):
        raise ChatCancelled()
    if brief:
        subject = f"Conversation context summary (data): {brief}\n\nUser message: {question}"
    entry = RouteCandidate(id=spec.id, label=spec.label[:240], focus=spec.focus[:240],
        tiers=[RouteTier(tier=t.tier, id=t.id, use_for=t.use_for) for t in model_tiers.own_tiers()])
    request = RouteRequest(subject=subject, candidates=[candidate(e) for e in roster], entry=entry,
        explicit_tier=explicit_tier, request_id=request_id or uuid4().hex,
        choose_agent=False,  # Any phrasing can request multi-agent work; the orchestrator must see every turn.
        choose_tier=not explicit_tier and not (history and not brief and len(question.strip()) < 20))
    step_id = f"routing-{uuid4().hex[:8]}"
    if on_event:
        await on_event(step_event("step_start", id=step_id, tool="routing", label="Choosing an agent and model", arguments={}))
    result = await router_client.decide(request)
    if result:
        rows = [router_client.usage_row(row, request.request_id) for row in result.usage]
        if rows:
            rows[0]["routing"].update({"agent_choice": result.agent.choice,
                "agent_uncertain": result.agent.uncertain, "alternatives": result.alternatives, "size_choice": result.size.choice,
                "size_uncertain": result.size.uncertain, "policy_revision": result.policy_revision})
            if result.trace is not None:
                rows[0]["routing"]["trace"] = result.trace
        delegation.record_usage(rows)
    tier = result.model_tier if result and request.choose_tier and not result.size.uncertain else None
    chosen = None
    logging.getLogger(__name__).info("Router decision: orchestrator; tier=%s", tier)
    counters.add("router.turns")
    if result is None:
        counters.add("router.unavailable")
    else:
        counters.add("router.agent_uncertain" if result.agent.uncertain or chosen in (None, "none") else "router.agent_picked")
        counters.add("router.tier." + (tier or "none"))
    if on_event:
        await on_event(step_event("step_end", id=step_id, ok=True,
            result=_summary(result, chosen, tier, roster, spec) if result else "Using default routing"))
    if cancellation.is_cancelled(request_id):
        raise ChatCancelled()
    if result is None:
        return None, None, ""
    note = f"router tier: {result.size.choice} -> {tier}" if tier else ""
    return None, tier, note
