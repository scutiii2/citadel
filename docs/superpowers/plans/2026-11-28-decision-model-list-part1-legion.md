# Decision model list, Part 1 (Legion and Legion Admin) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A decision agent names its models as an ordered list, untrusted first and trusted last, edited in Legion Admin like a chat agent's list.

**Architecture:** The list lives in `llm.gateway` and `llm.fallback_gateways`; the old `strategy` values are rewritten into it when a file or saved edit is read. `strategy.run` takes the list, asks it from the top, and every other user of a strategy (Router, automatic features, secret check) takes the Router's or the agent's list.

**Tech Stack:** Python 3 (Legion), Vue 3 and TypeScript (Legion Admin), pytest, Vitest.

**Spec:** `docs/superpowers/specs/2026-11-28-decision-model-list-design.md`

## Global Constraints

- All paths are relative to `D:\User\Documents\Programming\Applications\Citadel`.
- Old values: `laya-only` means `laya`; `jev-only` means `jev`; `both` means `laya`, then `jev`. `decision.strategy` wins over `llm.strategy` for the Router. A list in the file wins over any old value.
- A decision agent with no list means `laya`, then `jev`.
- A fallback of a decision agent has no `model` field. A list holds at most 20 names.
- Order rule: untrusted models first, trusted last, at least one trusted. `confidentiality-checker` takes trusted models only.
- A call waits at most the gateway's saved Timeout, and at most 5 seconds while another model remains.
- Until Part 2, a request with `local_only` asks only `laya`.
- Python tests run from `apps/legion` with `UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q -p no:warnings <files>`.
- Keep each file's existing line endings.

---

### Task 1: The model list in agent files

**Files:**
- Modify: `apps/legion/src/agents/agent_spec.py`
- Modify: `apps/legion/src/agents/agent_registry.py` (`write_definitions`)
- Modify: `apps/legion/src/agents/agent_config.py` (`_resolve`, `status`)
- Modify: `apps/legion/src/agents/agent_store.py` (`create_agent`, `update_agent`)
- Modify: `apps/legion/agents/triage-assistant.json`, `confidentiality-checker.json`, `router.json`
- Test: create `apps/legion/tests/test_decision_list.py`; modify `apps/legion/tests/test_agent_spec_role.py`

**Interfaces:**
- Produces: `agent_spec.OLD_DECISION_STRATEGIES: dict[str, tuple[str, ...]]`, `agent_spec.DEFAULT_DECISION_MODELS: tuple[str, ...]`, `agent_spec.upgrade_decision(data) -> data`, `LlmSpec.gateway_names: tuple[str, ...]`. `LlmSpec.strategy` is removed. Definition records of decision agents carry `llm.fallbacks: list[str]`.

- [ ] **Step 1: Write the test file** `apps/legion/tests/test_decision_list.py`

```python
"""A decision agent's ordered model list, and the retired strategy values read as one."""

import json

import pytest

from src.agents import agent_spec
from src.agents.agent_spec import AgentSpecError

ROUTER = {"port": 9117, "role": "router", "entry": False, "delegable": False, "plan_tool": False,
          "tools": {"allow": [], "deny": ["*"]}}


def load(tmp_path, llm, **extra):
    path = tmp_path / "t.json"
    path.write_text(json.dumps({"port": 9111, "role": "specialist", "llm": llm, **extra}), encoding="utf-8")
    return agent_spec.load_file(path)


@pytest.mark.parametrize("llm,names", [
    ({}, ("laya", "jev")),
    ({"strategy": "both"}, ("laya", "jev")),
    ({"strategy": "laya-only"}, ("laya",)),
    ({"strategy": "jev-only"}, ("jev",)),
    ({"gateway": "jev"}, ("jev",)),
    ({"fallback_gateways": ["jev"]}, ("laya", "jev")),
    ({"gateway": "freellmapi", "fallback_gateways": [{"gateway": "jev"}]}, ("freellmapi", "jev")),
    ({"strategy": "laya-only", "gateway": "jev"}, ("jev",)),
])
def test_a_decision_agent_has_a_model_list(tmp_path, llm, names):
    assert load(tmp_path, {"provider": "decision", **llm}).llm.gateway_names == names


@pytest.mark.parametrize("llm,field", [
    ({"strategy": "sometimes"}, "strategy"),
    ({"model": "x"}, "model"),
    ({"gateway": "laya", "fallback_gateways": [{"gateway": "jev", "model": "x"}]}, "model"),
    ({"gateway": "jev", "fallback_gateways": ["jev"]}, "duplicates"),
])
def test_a_bad_decision_list_names_the_field(tmp_path, llm, field):
    with pytest.raises(AgentSpecError, match=field):
        load(tmp_path, {"provider": "decision", **llm})


def test_the_routers_decision_strategy_wins_and_is_dropped(tmp_path):
    spec = load(tmp_path, {"provider": "decision", "strategy": "laya-only"},
                **{**ROUTER, "decision": {"strategy": "jev-only", "deadline_seconds": 7}})
    assert spec.llm.gateway_names == ("jev",) and spec.decision.deadline_seconds == 7


def test_upgrade_writes_only_the_new_form():
    data = {"role": "router", "llm": {"provider": "decision", "strategy": "both"}, "decision": {"strategy": "both"}}
    assert agent_spec.upgrade_decision(data) == {
        "role": "router", "llm": {"provider": "decision", "gateway": "laya", "fallback_gateways": ["jev"]}, "decision": {}}
    chat = {"llm": {"provider": "anthropic", "gateway": "claude"}}
    assert agent_spec.upgrade_decision(chat) == chat


def test_a_decision_agent_reports_no_usage_gateway(tmp_path):
    assert load(tmp_path, {"provider": "decision"}).effective_gateway() is None
```

- [ ] **Step 2: Change `agent_spec.py`**

After the `_DEFAULT_GATEWAY` line add:

```python
# The retired llm.strategy values, as the decision model lists they meant.
OLD_DECISION_STRATEGIES = {"laya-only": ("laya",), "jev-only": ("jev",), "both": ("laya", "jev")}
DEFAULT_DECISION_MODELS = ("laya", "jev")
```

In `LlmSpec`, delete the `strategy: str | None = None` field and add after `min_confidence`:

```python
    @property
    def gateway_names(self) -> tuple[str, ...]:
        """The gateways the file names, in the order they are tried: the primary, then the fallbacks."""
        return tuple(name for name in (self.gateway, *(choice.gateway for choice in self.fallback_gateways)) if name)
```

Replace `effective_gateway` with:

```python
    def effective_gateway(self) -> str | None:
        """The gateway to report in usage rows: the file's own gateway (None = the provider used directly, and
        for a decision agent, which may be answered by any model of its list)."""
        return None if self.llm.provider == "decision" else self.llm.gateway
```

Add after `upgrade_legacy`:

```python
def upgrade_decision(data: dict[str, Any]) -> dict[str, Any]:
    """A decision agent's retired `llm.strategy` (the Router's `decision.strategy` wins) rewritten as its model
    list. A list already there wins. An unknown old value without a list is left for load_file to reject."""
    llm = data.get("llm") if isinstance(data, dict) else None
    if not isinstance(llm, dict) or llm.get("provider") != "decision":
        return data
    policy = data.get("decision")
    old = llm.get("strategy")
    if data.get("role") == "router" and isinstance(policy, dict):
        old = policy.get("strategy", old)
    listed = "gateway" in llm or "fallback_gateways" in llm
    names = DEFAULT_DECISION_MODELS if old is None else OLD_DECISION_STRATEGIES.get(str(old))
    if not listed and names is None:
        return data
    llm = {key: value for key, value in llm.items() if key != "strategy"}
    if not listed:
        llm["gateway"] = names[0]
        if names[1:]:
            llm["fallback_gateways"] = list(names[1:])
    result = {**data, "llm": llm}
    if isinstance(policy, dict) and "strategy" in policy:
        result["decision"] = {key: value for key, value in policy.items() if key != "strategy"}
    return result
```

In `read_overrides`, replace the return line with:

```python
    return {key: upgrade_decision({"role": "specialist", **upgrade_legacy(entry)}) for key, entry in data.items()}
```

In `load_file`, replace `data = upgrade_legacy(data)` with `data = upgrade_decision(upgrade_legacy(data))`.

Replace the block that starts at `from src.providers.decision.strategy import STRATEGIES` and ends at the `elif strategy is not None or min_confidence is not None:` branch with:

```python
    min_confidence = llm_data.get("min_confidence")
    if "strategy" in llm_data:
        raise check.fail("llm.strategy", f"is retired (once one of: {', '.join(OLD_DECISION_STRATEGIES)}); "
                                         "name llm.gateway and llm.fallback_gateways")
    if provider == "decision":
        # Unset: each gateway applies its own thresholds.
        min_confidence = check.number(llm_data, "min_confidence", 0.0001, 1.0, "llm.")
        if "model" in llm_data:
            raise check.fail("llm.model", "a decision agent uses each gateway's saved model")
    elif min_confidence is not None:
        raise check.fail("llm.min_confidence", "is only for the decision provider")
```

Delete these two lines:

```python
    if provider == "decision" and fallback_data:
        raise check.fail("llm.fallback_gateways", "Laya does not support gateway failover")
```

Inside the fallback loop, after `check.keys(entry, {"gateway", "model"}, prefix)` add:

```python
        if provider == "decision" and "model" in entry:
            raise check.fail(prefix + "model", "a decision agent uses each gateway's saved model")
```

In the `LlmSpec(...)` call, replace the `gateway=` argument with
`gateway=primary if provider == "decision" else check.text(llm_data, "gateway", None, "llm.") or None,`
and replace `strategy=strategy, min_confidence=min_confidence,` with `min_confidence=min_confidence,`.

In the router branch, replace the `RouterPolicy.model_validate(...)` call and its comment with:

```python
            # llm.min_confidence is the default; an explicit `decision` entry overrides it.
            policy = RouterPolicy.model_validate({"min_confidence": llm.min_confidence, **data.get("decision", {})})
```

- [ ] **Step 3: `agent_registry.write_definitions`**: inside the `"llm": {...}` record, after `"tiers": _tiers_of(spec),` add:

```python
                **({"fallbacks": list(spec.llm.gateway_names[1:])} if spec.llm.provider == "decision" else {}),
```

- [ ] **Step 4: `agent_config.py`** (a decision list names no chat gateway)

In `_resolve`, replace `for index, choice in enumerate(spec.llm.fallback_gateways):` with:

```python
    # A decision agent's list names decision gateways: they have no template file or credentials to check here.
    for index, choice in enumerate(spec.llm.fallback_gateways if provider_id != "decision" else ()):
```

In `status`, replace the `for name in (primary, *(...)):` line with:

```python
    others = () if PROVIDER_ID == "decision" else tuple(choice.gateway for choice in spec.llm.fallback_gateways)
    for name in (primary, *others):
```

- [ ] **Step 5: `agent_store.py`**: in `create_agent` and `update_agent`, make `data = agent_spec.upgrade_decision(data)` the first statement inside `with _LOCK:`.

- [ ] **Step 6: Tracked agent files.** Replace the `llm` object:

| File | New `llm` |
|---|---|
| `triage-assistant.json` | `{"provider": "decision", "gateway": "laya", "fallback_gateways": ["jev"]}` |
| `confidentiality-checker.json` | `{"provider": "decision", "gateway": "jev"}` |
| `router.json` | `{"provider": "decision", "gateway": "jev"}` |

- [ ] **Step 7: Update `tests/test_agent_spec_role.py`**: replace `test_router_inherits_llm_strategy_unless_decision_overrides` with:

```python
def test_router_takes_its_confidence_from_llm_unless_decision_overrides(tmp_path):
    router = {"port": 9117, "role": "router", "entry": False, "delegable": False, "plan_tool": False,
              "tools": {"allow": [], "deny": ["*"]}}
    llm = {"provider": "decision", "gateway": "laya", "min_confidence": 0.8}
    assert load(tmp_path, {**router, "llm": llm}).decision.min_confidence == 0.8
    assert load(tmp_path, {**router, "llm": llm, "decision": {"min_confidence": 0.7}}).decision.min_confidence == 0.7
```

- [ ] **Step 8: Run** `tests/test_decision_list.py tests/test_agent_spec_role.py tests/test_agent_files.py`. Expected: all pass. Router tests that need `RouterPolicy` without `strategy` are Task 2.

---

### Task 2: Asking the list

**Files:**
- Modify: `apps/legion/src/providers/decision/strategy.py`, `gateways/saved.py`, `gateway_client.py`, `provider.py`, `settings.py`
- Create: `apps/legion/src/providers/decision/router_list.py`
- Modify: `apps/legion/src/agents/auto_tier.py`, `agents/roles/orchestrator/auto_route.py`
- Modify: `apps/legion/src/agents/roles/router/router_contract.py`, `router_engine.py`, `router_service.py`
- Modify: `apps/legion/src/runtime/confidentiality.py`, `runtime/config_files.py`, `runtime/tuning_overrides.py`, `configs/config_tuning.json`, `agents/agent_config.py`
- Modify: `apps/legion/scripts/check_triage_cases.py`, `check_router_cases.py`, `check_laya_model.py`
- Test: files listed in Step 12

**Interfaces:**
- Consumes: `LlmSpec.gateway_names`, `agent_spec.DEFAULT_DECISION_MODELS`, `agent_spec.OLD_DECISION_STRATEGIES`.
- Produces: `strategy.run(models, request, *, gateways=None, on_usage=None, check=None, remote_timeout=None)`, `strategy.ask_choice(subject, criteria, question, *, models, min_confidence, ...)`, `strategy.default_gateways(names) -> dict`, `saved.SavedGateway(id)`, `gateway_client.is_local(id) -> bool`, `gateway_client.timeout_of(id) -> float`, `router_list.router_models() -> tuple[str, ...]`, `provider.answer(raw, models, min_confidence=None)`, `RouterEngine.route(request, policy, *, models=DEFAULT_DECISION_MODELS, ...)`, `settings.available()`.

- [ ] **Step 1: `strategy.py`.** Replace everything from the top of the file down to (not including) `@dataclass(frozen=True)\nclass DecisionResult` with:

```python
"""Asks an ordered list of saved decision gateways.

The list is the agent's own (llm.gateway, then llm.fallback_gateways). The next gateway is asked only about the
questions the ones before it failed to settle (error, or confidence below the request's minimum); gateways never
chain among themselves."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

import anyio.to_thread

from src.providers.decision.contract import DecisionError, DecisionGateway, DecisionRequest

LOCAL_ONLY_MODELS = ("laya",)  # what a `local_only` request asks; goes away with the field
FALLBACK_SECONDS = 5.0  # the longest wait for one gateway while another one remains
_EPSILON = 1e-9
```

Replace `default_gateways` with:

```python
def default_gateways(names: Sequence[str]) -> dict[str, DecisionGateway]:
    from src.providers.decision.gateways import saved

    return {name: saved.SavedGateway(name) for name in names}
```

Replace the whole `run` and `arun` functions with:

```python
def run(models: Sequence[str], request: DecisionRequest, *, gateways: Mapping[str, DecisionGateway] | None = None,
        on_usage: Callable[[dict[str, Any]], None] | None = None,
        check: Callable[[], float] | None = None, remote_timeout: float | None = None) -> DecisionResult:
    """Ask `models` from the top. `remote_timeout` caps each call to a gateway that is not local."""
    from src.providers.decision import gateway_client
    from src.runtime import confidentiality  # imports the providers, so not at the top

    names = LOCAL_ONLY_MODELS if request.local_only else tuple(models)
    gateways = gateways if gateways is not None else default_gateways(names)
    if confidentiality.current():
        names = tuple(name for name in names if gateway_client.is_trusted(name))
        if not names:
            raise DecisionError("this request holds confidential data and no trusted decision gateway can take it")
    problems: list[str] = []
    usable: list[tuple[str, DecisionGateway]] = []
    for name in names:
        gateway = gateways.get(name)
        if gateway is None or (request.local_only and not gateway.local) or not gateway.available():
            problems.append(f"{name} is not available")
        else:
            usable.append((name, gateway))
    pending = dict(request.questions)
    answers: dict[str, dict[str, Any]] = {}
    tokens = 0
    for index, (name, gateway) in enumerate(usable):
        if not pending:
            break
        limit = check() if check else None
        if remote_timeout is not None and not gateway.local:
            limit = remote_timeout if limit is None else min(limit, remote_timeout)
        if index < len(usable) - 1:
            limit = FALLBACK_SECONDS if limit is None else min(limit, FALLBACK_SECONDS)
        started, started_at = time.monotonic(), datetime.now(timezone.utc).isoformat()
        result = None
        try:
            result = gateway.ask(replace(request, questions=pending), limit)
        except DecisionError as error:
            problems.append(f"{name}: {error}")
        finally:
            if on_usage:
                on_usage({"provider_id": name, "model": result.model if result else name, "started_at": started_at,
                          "duration_ms": round((time.monotonic() - started) * 1000),
                          "input_tokens": result.tokens if result else None,
                          "output_tokens": 0 if result else None, "ok": result is not None,
                          "reason": "" if result else "backend_failed"})
        if result is None:
            continue
        tokens += result.tokens
        for qid, answer in result.answers.items():
            previous = answers.get(qid)
            # A later gateway only replaces an earlier answer when it settles the question or is at least as sure.
            if (previous is None or _settled(answer, request.min_confidence)
                    or answer.get("answer_confidence", 0) >= previous.get("answer_confidence", 0)):
                answers[qid] = {**answer, "answered_by": name}
        pending = {q: s for q, s in pending.items() if not _settled(answers.get(q), request.min_confidence)}
    if not answers:
        raise DecisionError("; ".join(problems) or "no decision gateway could be asked")
    for qid in pending:
        if qid in answers:
            answers[qid]["uncertain"] = True
    return DecisionResult(answers, tokens, tuple(q for q in pending if q in answers))


async def arun(models: Sequence[str], request: DecisionRequest, **kwargs: Any) -> DecisionResult:
    return await anyio.to_thread.run_sync(lambda: run(models, request, **kwargs))
```

In `ask_choice`, replace the parameter `strategy: str,` with `models: Sequence[str],` and the call `run(strategy, request, ...)` with `run(models, request, ...)`.

- [ ] **Step 2: `gateways/saved.py`** becomes:

```python
"""A decision gateway saved in DecisionGateway, asked by its id.

Its address, key, model, strategy, window and timeout are saved there. Legion asks `laya` (the local model service)
only about text it can read."""

from __future__ import annotations

from src.providers.decision import gateway_client
from src.providers.decision.contract import DecisionError, DecisionRequest, GatewayResult

# The Laya checkpoints read a 4096-token window; longer text is refused before any call.
LAYA_MAX_CHARS = 4000


class SavedGateway:
    def __init__(self, id: str) -> None:
        self.id = id

    @property
    def local(self) -> bool:
        return gateway_client.is_local(self.id)

    def available(self) -> bool:
        return gateway_client.is_usable(self.id)

    def ask(self, request: DecisionRequest, timeout: float | None = None) -> GatewayResult:
        if self.id == "laya" and len(request.text) > LAYA_MAX_CHARS:
            raise DecisionError(f"{self.id} takes at most {LAYA_MAX_CHARS} characters of text")
        own = gateway_client.timeout_of(self.id)
        reply = gateway_client.decide(self.id, request.text, request.questions,
                                      min_confidence=request.min_confidence, timeout=min(timeout or own, own))
        tokens = reply.get("tokens")
        return GatewayResult(reply["answers"], tokens if isinstance(tokens, int) and not isinstance(tokens, bool) else 0,
                             str(reply.get("model") or self.id))
```

- [ ] **Step 3: `gateway_client.py`.** Add the import `from src.gateway.decision.store import DEFAULT_TIMEOUT`, change the module docstring's last sentence about `strategy.py` to "Legion keeps only each agent's list of gateway ids (strategy.py asks it).", and replace `is_trusted` with:

```python
def _entry(gateway_id: str) -> dict[str, Any] | None:
    saved = gateway.decision_store().all().get(gateway_id)
    return saved if isinstance(saved, dict) else None


def is_trusted(gateway_id: str) -> bool:
    """Whether confidential data may go to this decision gateway (src/gateway/trust.py)."""
    return trust.decision(gateway_id, _entry(gateway_id))


def is_local(gateway_id: str) -> bool:
    """Whether the gateway runs on this machine's network: Laya, Ollama or a model service."""
    return gateway_id == "laya" or (_entry(gateway_id) or {}).get("kind") in trust.DECISION_LOCAL_KINDS


def timeout_of(gateway_id: str) -> float:
    """The gateway's saved Timeout, in seconds."""
    return float((_entry(gateway_id) or {}).get("timeout_s", DEFAULT_TIMEOUT))
```

- [ ] **Step 4: `provider.py`.** Change the docstring to "Decision provider adapter: typed questions answered by the agent's list of decision models, without generated text or tools." Add `from typing import Any, Sequence`. Set `DEFAULT_MODEL = "decision"`. Replace `answer`, `_strategy`, `is_available`, `prepare` and the call in `run_chat`:

```python
def answer(raw: str, models: Sequence[str], min_confidence: float | None = None) -> ChatResult:
    request = parse_request(raw, default_confidence=min_confidence)
    try:
        result = strategy.run(tuple(models), DecisionRequest(request.text, request.questions,
                                                           request.min_confidence, request.local_only))
    except DecisionError as error:
        raise ValueError(f"The decision models could not answer: {error}") from error
    answers = result.answers if request.trace else {qid: _compact(a) for qid, a in result.answers.items()}
    body = {"answers": answers, "tokens": result.tokens}
    return ChatResult(response=json.dumps(body), tools_used=[], tool_calls=[], provider_id=PROVIDER_ID,
                      model="+".join(models), total_tokens=result.tokens, input_tokens=result.tokens, output_tokens=0)


def has_api_key() -> bool:
    return True


def _models() -> tuple[str, ...]:
    from src.agents import agent_spec
    return agent_spec.current().llm.gateway_names


def is_available() -> bool:
    return any(gateway.available() for gateway in strategy.default_gateways(_models()).values())


def prepare() -> None:
    for name, gateway in strategy.default_gateways(_models()).items():
        if not gateway.available():
            _log.warning("The %s decision gateway is unavailable", name)
```

In `run_chat` the thread call becomes:

```python
    result = await anyio.to_thread.run_sync(answer, question, llm.gateway_names, llm.min_confidence)
```

- [ ] **Step 5: Create `router_list.py`:**

```python
"""The Router agent's model list, for what decides on its behalf: automatic tier, automatic routing and the
orchestrator's secret check."""

from __future__ import annotations

from src.agents import agent_registry, agent_spec


def router_models() -> tuple[str, ...]:
    spec = agent_spec.current()
    if getattr(spec, "internal_role", None) == "router":
        return spec.llm.gateway_names
    for record in agent_registry.read_definitions():
        if record.get("role") == "router" and record.get("enabled", True):
            llm = record.get("llm") if isinstance(record.get("llm"), dict) else {}
            names = tuple(name for name in (llm.get("gateway"), *(llm.get("fallbacks") or ()))
                          if isinstance(name, str) and name)
            if names:
                return names
    return agent_spec.DEFAULT_DECISION_MODELS
```

- [ ] **Step 6: Automatic features.**

`settings.py`: delete `strategy: str = "both"` from `AutoTierSettings` and `AutoRouteSettings`, delete `_feature_strategy`, and drop the `strategy=_feature_strategy(raw, where), ` argument in both return statements. Keep `"strategy"` in `_AUTO_TIER_KNOWN` and `_AUTO_ROUTE_KNOWN` with the comment `# "strategy" is retired and ignored: the Router's model list is used`. Replace `available` with:

```python
def available() -> bool:
    """Whether any model of the Router's list could answer."""
    from src.providers.decision.router_list import router_models

    return any(gateway.available() for gateway in strategy.default_gateways(router_models()).values())
```

`auto_tier.py`: change the import to `from src.providers.decision import router_list, settings, strategy, questions`; `settings.available("auto_tier")` becomes `settings.available()`; `strategy=config.auto_tier.strategy` becomes `models=router_list.router_models()`.

`auto_route.py`: add `router_list` to the same import; `settings.available("auto_route")` becomes `settings.available()`; `strategy=config.auto_route.strategy` becomes `models=router_list.router_models()`.

`config_files.py` (`_editable`): the dict comprehension becomes
`section[feature] = {"min_confidence": value.get("min_confidence", defaults.min_confidence)}`.

`tuning_overrides.py`: delete the line `_add(r"classifier\.auto_(?:tier|route)\.strategy", Rule("enum"))` and the whole `if rule.kind == "enum":` branch in `check`.

`configs/config_tuning.json`: delete both `"strategy": "both",` lines.

- [ ] **Step 7: Router.**

`router_contract.py`: delete the `strategy:` field and the `"strategy": self.strategy,` line in `summary`.

`router_engine.py`: add `from src.agents.agent_spec import DEFAULT_DECISION_MODELS`; the signature becomes

```python
    def route(self, request: RouteRequest, policy: RouterPolicy, *, models=DEFAULT_DECISION_MODELS,
              cancelled=lambda: False, clock=time.monotonic, on_usage=None) -> RouteResponse:
```

and in `ask`, `policy.strategy, DecisionRequest(` becomes `models, DecisionRequest(`.

`router_service.py`: change the import to `from src.providers.decision import gateway_client as decision_gateway`, replace `status_summary` with:

```python
def status_summary() -> dict:
    spec = agent_spec.current()
    names = spec.llm.gateway_names
    summary = spec.decision.summary()
    local = next((name for name in names if decision_gateway.is_local(name)), None)
    if local:
        summary["local_status"] = "loaded" if decision_gateway.is_reachable(local) else "unavailable"
    # False only when there is a second model and none after the first can be asked.
    summary["fallback_available"] = len(names) < 2 or any(decision_gateway.is_usable(name) for name in names[1:])
    return summary
```

and in `route`, call `partial(_engine.route, request, policy, models=spec.llm.gateway_names, cancelled=..., on_usage=observed)` keeping the existing `cancelled` lambda.

- [ ] **Step 8: Secret check.** In `confidentiality.py` replace `_untrusted_decision_gateway` with:

```python
def _untrusted_decision_gateway() -> bool:
    """Whether a decision gateway this agent asks (its own list, or the Router's for the orchestrator) is not
    trusted."""
    from src.providers.decision import gateway_client as decision_client, router_list

    spec = agent_spec.current()
    if spec.llm.provider == "decision":
        names = spec.llm.gateway_names
    else:
        names = router_list.router_models() if spec.orchestrator else ()
    return any(not decision_client.is_trusted(name) for name in names)
```

In `agent_config.run_chat` replace `confidential_token = confidentiality.bind(confidential)` with:

```python
    # The checker reads secrets to judge them, so its own turn asks trusted gateways only.
    confidential_token = confidentiality.bind(confidential or spec.id == confidentiality.AGENT_ID)
```

- [ ] **Step 9: Scripts.**

`check_triage_cases.py`: add `from src.agents.agent_spec import OLD_DECISION_STRATEGIES` beside the local `from src.providers.decision import provider` in `main`, and build `answer=lambda raw: provider.answer(raw, OLD_DECISION_STRATEGIES[chosen], .9)`.

`check_router_cases.py`: in the live/fixture branch set `models = ("laya", "jev")` for live and, for the fixture, `policy = RouterPolicy()` with `models = ("laya",)`; call `engine.route(request, policy, models=models)`; in both `ask_choice` calls replace `strategy="jev-only"` with `models=("jev",)`.

`check_laya_model.py`: replace `spec["llm"]["strategy"] = "laya-only"` with `spec["llm"] = {"provider": "decision", "gateway": "laya"}`.

- [ ] **Step 10: Rewrite `tests/test_decision_strategy.py`** with these replacements:

- Add `LAYA, JEV, BOTH = ("laya",), ("jev",), ("laya", "jev")` under `Q`.
- In every `strategy.run(` and `ask_choice` call, `"laya-only"` becomes `LAYA`, `"jev-only"` becomes `JEV`, `"both"` becomes `BOTH`; `strategy="laya-only"` becomes `models=LAYA`.
- `test_local_only_forces_laya_on_jev_only_agent` keeps its body with `JEV`.
- Replace `test_unknown_strategy` and `test_remote_timeout_caps_only_non_local_gateways` with:

```python
def test_a_name_with_no_gateway_is_skipped():
    result = strategy.run(("gone", "jev"), DecisionRequest("t", Q), gateways={"jev": Fake("jev", False, 0.99)})
    assert result.answers["q"]["answered_by"] == "jev"


def test_the_list_order_is_the_asking_order():
    first, second = Fake("freellmapi", False, 0.99), Fake("jev", False, 0.99)
    strategy.run(("freellmapi", "jev"), DecisionRequest("t", Q), gateways={"freellmapi": first, "jev": second})
    assert first.asked == [["q"]] and second.asked == []


@pytest.mark.parametrize("check,remote,expected", [
    (lambda: 10.0, 3.0, {"laya": 5.0, "jev": 3.0}),
    (lambda: 2.0, None, {"laya": 2.0, "jev": 2.0}),
    (None, None, {"laya": 5.0, "jev": None}),
])
def test_only_a_gateway_with_another_behind_it_is_capped_at_five_seconds(check, remote, expected):
    laya, jev = Fake("laya", True, 0.5), Fake("jev", False, 0.97)
    strategy.run(BOTH, DecisionRequest("t", Q), gateways=gateways(laya, jev), check=check, remote_timeout=remote)
    assert {"laya": laya.timeouts[0], "jev": jev.timeouts[0]} == expected


def test_a_gateway_with_nothing_usable_behind_it_waits_its_own_timeout():
    laya = Fake("laya", True, 0.95)
    strategy.run(BOTH, DecisionRequest("t", Q), gateways=gateways(laya, Fake("jev", False, 0.9, available=False)))
    assert laya.timeouts == [None]
```

- [ ] **Step 11: Update the other tests.**

`test_decision_gateway_client.py`: every `saved.laya()` becomes `saved.SavedGateway("laya")`, every `saved.jev()` becomes `saved.SavedGateway("jev")`. Add:

```python
def test_each_gateway_waits_its_saved_timeout_or_less(monkeypatch):
    waits = []
    monkeypatch.setattr(client, "timeout_of", lambda gateway_id: 30.0)
    monkeypatch.setattr(client, "decide", lambda *a, **k: waits.append(k["timeout"]) or {"answers": ANSWER})
    saved.SavedGateway("jev").ask(DecisionRequest("hi", QUESTION))
    saved.SavedGateway("jev").ask(DecisionRequest("hi", QUESTION), timeout=5)
    assert waits == [30.0, 5]
```

`test_decision_provider.py`: delete `test_decision_provider_defaults`, `test_decision_strategy_validated` (covered by `test_decision_list.py`); in `test_decision_refuses_language_settings` use `(("model", "x"), ("temperature", 0.1), ("max_tokens", 5))`; every `provider.answer(..., "both", 0.9)` passes `("laya", "jev")` and `"jev-only"` passes `("jev",)`; in `test_answer_runs_the_agents_strategy` the assertion is `seen == {"name": ("laya", "jev"), "minimum": 0.9, "local_only": False}`.

`test_decision_settings.py`: remove every assertion on `.strategy` and every `"strategy": ...` expectation, keeping the other assertions. Replace `test_invalid_strategy_warns_and_uses_both` and `test_availability_respects_the_feature_strategy` with:

```python
def test_a_retired_strategy_is_ignored(monkeypatch):
    use_section(monkeypatch, {"auto_route": {"strategy": "bogus"}, "auto_tier": {"strategy": "jev-only"}})
    assert settings.settings() == settings.ClassifierSettings()


@pytest.mark.parametrize("names,expected", [(("laya",), False), (("jev",), True), (("laya", "jev"), True)])
def test_availability_follows_the_routers_list(monkeypatch, names, expected):
    from src.providers.decision import router_list

    monkeypatch.setattr(router_list, "router_models", lambda: names)
    monkeypatch.setattr(strategy, "default_gateways", lambda wanted: {
        name: SimpleNamespace(available=lambda name=name: name == "jev") for name in wanted})
    assert settings.available() is expected
```

`test_auto_route.py` and `test_auto_tier.py`: import `router_list` from `src.providers.decision`; in `switch_on` add `monkeypatch.setattr(router_list, "router_models", lambda: ("jev",))` and replace the `kwargs["strategy"]` assertion with `assert kwargs["models"] == ("jev",)`.

`test_router_engine.py`: line with `RouterPolicy(strategy="laya-only")` becomes `engine.route(request(), RouterPolicy(), models=("laya",))`; both `RouterPolicy(strategy="jev-only")` calls become `engine.route(..., RouterPolicy(), models=("jev",))`.

`test_router_contract.py`: delete `p.strategy == "both" and ` from the defaults assertion; the summary assertion is `{"choose_agent": True, "choose_tier": True, "deadline_seconds": 10}`.

`test_router_observability.py`: replace `test_fallback_readiness_respects_selected_strategy` with:

```python
@pytest.mark.parametrize(("names", "listed", "fallback_available"), [
    (("laya",), {}, True), (("laya", "jev"), {"jev": None}, True), (("laya", "jev"), {"laya": True}, False),
])
def test_fallback_readiness_follows_the_list(monkeypatch, names, listed, fallback_available):
    base = agent_spec.current()
    llm = replace(base.llm, provider="decision", gateway=names[0],
                  fallback_gateways=tuple(agent_spec.GatewayChoice(n, None) for n in names[1:]))
    monkeypatch.setattr(agent_spec, "current", lambda: replace(base, role="router", llm=llm, decision=RouterPolicy()))
    _listing(monkeypatch, listed)
    summary = router_service.status_summary()
    assert summary["fallback_available"] is fallback_available and "strategy" not in summary
```

In the other tests of that file build `spec` the same way with `names = ("laya", "jev")`.

`test_tuning_overrides.py`: every use of `"classifier.auto_tier.strategy": "both"` becomes `"classifier.auto_tier.min_confidence": 80` (including the `settings_store.put` line and its expected dict). In the extremes test delete the two strategy entries and assert `settings.settings().auto_tier.min_confidence == 100`. Delete `test_strategy_enum_saves_valid_value_and_rejects_invalid_without_writing` and add:

```python
def test_a_retired_strategy_cannot_be_saved(tmp_path):
    path = tmp_path / "overlay.db"
    with pytest.raises(TuningError, match="cannot be edited"):
        tuning_overrides.save({"classifier.auto_tier.strategy": "both"}, path)
    assert not path.exists()
```

In `test_tuning_view_exposes_feature_strategy_and_confidence_but_not_tier_mapping` save `{"classifier.auto_tier.min_confidence": 90}` and expect defaults `{"min_confidence": 80}`, effective auto_tier `{"min_confidence": 90}`, defaults auto_route `{"min_confidence": 80}`. In the legacy-file test expect `{"min_confidence": 60}` for both.

`test_tuning_routes.py`: `"classifier.auto_tier.strategy": "both"` becomes `"classifier.auto_tier.min_confidence": 80`.

`test_check_triage_cases.py`: import `from src.agents.agent_spec import OLD_DECISION_STRATEGIES`; assert `calls == [(OLD_DECISION_STRATEGIES[chosen], .9)]`.

`test_confidentiality.py`: `strategy.run("both", ...)` becomes `strategy.run(("laya", "jev"), ...)` and `strategy.run("jev-only", ...)` becomes `strategy.run(("jev",), ...)`. Add:

```python
def test_the_checkers_own_turn_is_bound_to_trusted_gateways(monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace

    from src.agents import agent_config, agent_spec

    monkeypatch.setattr(agent_spec, "_current", replace(agent_spec.current(), id=confidentiality.AGENT_ID,
                                                        memory_recall=False, skill_recall=False))
    seen = []

    async def run_chat(question, history, model, request_id, depth, **kw):
        seen.append(confidentiality.current())
        return SimpleNamespace(response="ok", delegated_usage=[], model_tier=None, model_note=None, reasoning_effort=None,
                               effort_note=None, private_extension_errors=[])

    monkeypatch.setattr(agent_config, "_PROVIDER_MODULE", SimpleNamespace(run_chat=run_chat, DEFAULT_MODEL="m"))
    monkeypatch.setattr(agent_config.router_routing, "route_turn", AsyncMock(return_value=(None, None, "")))
    asyncio.run(agent_config.run_chat("question", []))
    assert seen == [True]
```

`test_agent_config.py`: no change is expected; the `SimpleNamespace` spec there is read with `getattr` by `router_models`.

- [ ] **Step 12: Run** `tests/test_decision_strategy.py tests/test_decision_gateway_client.py tests/test_decision_provider.py tests/test_decision_settings.py tests/test_auto_route.py tests/test_auto_tier.py tests/test_router_engine.py tests/test_router_contract.py tests/test_router_observability.py tests/test_tuning_overrides.py tests/test_tuning_routes.py tests/test_check_triage_cases.py tests/test_confidentiality.py tests/test_agent_config.py`. Expected: all pass.

---

### Task 3: List rules on save and on gateway changes

**Files:**
- Create: `apps/legion/src/providers/decision/rules.py`
- Modify: `apps/legion/src/agents/agent_store.py`, `apps/legion/src/gateway/routes.py`
- Test: create `apps/legion/tests/test_decision_rules.py`

**Interfaces:**
- Consumes: `LlmSpec.gateway_names`, `gateway_client.is_trusted` (decision).
- Produces: `rules.order_problem(agent_id, names, is_trusted) -> str | None`, `agent_store.agents_breaking_order(gateway_id, trusted: bool | None, directory=AGENTS_DIR) -> list[str]`, `routes._decision_agents_broken(gateway_id, data) -> list[str]`, catalog entries of decision gateways carry `trusted: bool`.

- [ ] **Step 1: Write the test file** `apps/legion/tests/test_decision_rules.py`

```python
"""A decision agent's list: untrusted models first, trusted last, and the checker trusted only."""

import asyncio

import pytest

from src import gateway
from src.agents import agent_store
from src.agents.agent_store import AgentStoreError
from src.gateway import routes
from src.providers.decision import rules
from tests.roster import write_roster

TRUSTED = {"laya", "jev"}


@pytest.mark.parametrize("names,allowed", [
    (("freellmapi", "laya", "jev"), True), (("laya", "jev"), True), (("jev",), True),
    (("laya", "freellmapi"), False), (("freellmapi",), False), ((), False),
])
def test_untrusted_models_come_first_and_one_is_trusted(names, allowed):
    assert (rules.order_problem("triage", names, TRUSTED.__contains__) is None) is allowed


def test_the_checker_takes_trusted_models_only():
    assert "trusted models only" in rules.order_problem("confidentiality-checker", ("freellmapi", "jev"), TRUSTED.__contains__)
    assert rules.order_problem("confidentiality-checker", ("jev",), TRUSTED.__contains__) is None


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "_database", lambda: tmp_path / "settings.db")
    for name in ("_chat", "_chat_store", "_decision", "_decision_store"):
        monkeypatch.setattr(gateway, name, None)
    for name in ("freellmapi", "spare"):  # two untrusted gateways
        gateway.decision_store().put(name, {"kind": "freellmapi", "url": "http://host.docker.internal:29652", "api_key": "k"})
    write_roster(tmp_path)
    return tmp_path


def _agent(*names):
    return {"role": "specialist", "label": "T", "port": 9140, "tools": {"allow": [], "deny": ["*"]},
            "llm": {"provider": "decision", "gateway": names[0], "fallback_gateways": list(names[1:])}}


def test_saving_a_wrong_or_unknown_list_is_refused(store):
    for names, message in ((("jev", "freellmapi"), "untrusted models first"), (("freellmapi",), "at least one trusted"),
                           (("nowhere", "jev"), "not a decision gateway")):
        with pytest.raises(AgentStoreError, match=message):
            agent_store.create_agent("t", _agent(*names), store)
    agent_store.create_agent("t", _agent("freellmapi", "jev"), store)


def test_a_trust_change_or_delete_that_breaks_a_list_names_the_agent(store):
    agent_store.create_agent("t", _agent("freellmapi", "jev"), store)
    assert "t" in agent_store.agents_breaking_order("jev", False, store)
    assert "t" in agent_store.agents_breaking_order("jev", None, store)
    assert "t" not in agent_store.agents_breaking_order("jev", True, store)
    assert "t" not in agent_store.agents_breaking_order("freellmapi", True, store)  # both trusted: still in order
    assert "t" not in agent_store.agents_breaking_order("freellmapi", None, store)
    agent_store.create_agent("u", {**_agent("freellmapi", "spare", "jev"), "port": 9141}, store)
    assert "u" in agent_store.agents_breaking_order("freellmapi", True, store)  # trusted before untrusted
    assert "u" not in agent_store.agents_breaking_order("spare", True, store)


def test_the_route_works_out_the_new_trust_before_asking(store, monkeypatch):
    asked = []
    monkeypatch.setattr(agent_store, "agents_breaking_order", lambda gid, trusted: asked.append((gid, trusted)) or [])
    asyncio.run(routes._decision_agents_broken("freellmapi", {"trusted": True}))
    asyncio.run(routes._decision_agents_broken("freellmapi", {"url": "http://x"}))
    asyncio.run(routes._decision_agents_broken("freellmapi", None))
    assert asked == [("freellmapi", True), ("freellmapi", False), ("freellmapi", None)]


def test_the_catalog_says_which_decision_gateways_are_trusted(store):
    entries = {g["id"]: g["trusted"] for g in agent_store.gateway_catalog(saved_only=True)["decision"]}
    assert entries == {"freellmapi": False, "spare": False}
```

- [ ] **Step 2: Create `rules.py`:**

```python
"""Which model lists a decision agent may save: untrusted gateways first, then at least one trusted one."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from src.runtime import confidentiality


def order_problem(agent_id: str, names: Sequence[str], is_trusted: Callable[[str], bool]) -> str | None:
    """What is wrong with the list, or None."""
    trusted = [is_trusted(name) for name in names]
    if agent_id == confidentiality.AGENT_ID and not all(trusted):
        return "the Confidentiality Checker takes trusted models only"
    if not any(trusted):
        return "a decision agent needs at least one trusted model"
    if trusted != sorted(trusted):  # False sorts before True
        return "list untrusted models first and trusted models last"
    return None
```

- [ ] **Step 3: `agent_store.py`.**

At the start of `_check_gateway`, replace

```python
    if spec.llm.provider == "decision":
        return
```

with

```python
    if spec.llm.provider == "decision":
        known = {entry["id"] for source in (gateway_catalog(), gateway_catalog(saved_only=True))
                 for entry in source.get("decision", [])}
        for name in spec.llm.gateway_names:
            if name not in known:
                raise AgentStoreError(f"{spec.id}.json: {name!r} is not a decision gateway")
        return
```

At the start of `_check_trusted` (before the existing `names = ...`) add:

```python
    if spec.llm.provider == "decision":
        from src.providers.decision import gateway_client as decision_client, rules

        problem = rules.order_problem(spec.id, spec.llm.gateway_names, decision_client.is_trusted) if spec.enabled else None
        if problem:
            raise AgentStoreError(f"{spec.id}.json: {problem}", 409)
        return
```

Add after `agents_losing_trust`:

```python
def agents_breaking_order(gateway_id: str, trusted: bool | None, directory: Path = agent_spec.AGENTS_DIR) -> list[str]:
    """Enabled decision agents whose list is allowed now and would not be after the decision gateway `gateway_id`
    got the trust `trusted`, or was deleted (None)."""
    from src.providers.decision import gateway_client as decision_client, rules

    def after(name: str) -> bool:
        return bool(trusted) if name == gateway_id else decision_client.is_trusted(name)

    broken = []
    for agent_id in _ids(directory):
        try:
            spec = _load_spec(agent_id, _effective(agent_id, directory))
        except AgentStoreError:
            continue
        names = spec.llm.gateway_names
        if not spec.enabled or spec.llm.provider != "decision" or gateway_id not in names:
            continue
        if rules.order_problem(spec.id, names, decision_client.is_trusted):
            continue
        left = names if trusted is not None else tuple(name for name in names if name != gateway_id)
        if rules.order_problem(spec.id, left, after):
            broken.append(agent_id)
    return broken
```

Catalog trust: in `gateway_catalog`, replace the `gateways.append({...})` statement with:

```python
            item = {
                "id": gateway_id,
                "label": entry.get("label") or gateway_id,
                "model": entry.get("model") if isinstance(entry.get("model"), str) else "",
                "tiers": tiers,
            }
            if provider == "decision":
                item["trusted"] = _decision_trusted(gateway_id)
            gateways.append(item)
```

add above `gateway_catalog`:

```python
def _decision_trusted(gateway_id: str) -> bool:
    from src.providers.decision import gateway_client as decision_client

    return decision_client.is_trusted(gateway_id)
```

and in `_saved`, replace the `kept.append({...})` statement with:

```python
            kept.append({"id": gid, "label": saved.get("label") or gid,
                         "model": saved.get("model") if isinstance(saved.get("model"), str) else "",
                         "tiers": [{"tier": name, "id": tier.id} for name, tier in tiers.items()],
                         **({"trusted": _decision_trusted(gid)} if provider == "decision" else {})})
```

- [ ] **Step 4: `gateway/routes.py`.** Add after `_needs_message`:

```python
async def _decision_agents_broken(gateway_id: str, data: dict[str, Any] | None) -> list[str]:
    """Decision agents whose list would break if the entry were saved as `data`, or deleted (None)."""
    from src.agents import agent_store

    def check() -> list[str]:
        trusted = None
        if data is not None:
            old = gateway.decision_store().all().get(gateway_id) or {}
            trusted = trust.decision(gateway_id, {**old, **data})
        return agent_store.agents_breaking_order(gateway_id, trusted)

    return await asyncio.to_thread(check)


def _order_message(agents: list[str]) -> str:
    return ("This would break the model list of " + ", ".join(agents) + ": untrusted models come first and at least "
            "one must be trusted. Change those agents first.")
```

In `entry`, in the DELETE branch after the conversation check add:

```python
            if request.path_params["kind"] == "decision" and (agents := await _decision_agents_broken(gid, None)):
                return JSONResponse({"error": _order_message(agents)}, status_code=409)
```

and after the conversation `trusted is False` check of the PUT path add:

```python
        if request.path_params["kind"] == "decision" and isinstance(data, dict):
            if agents := await _decision_agents_broken(gid, data):
                return JSONResponse({"error": _order_message(agents)}, status_code=409)
```

- [ ] **Step 5: Run** `tests/test_decision_rules.py tests/test_agent_store.py tests/test_confidentiality.py tests/test_model_gateway_routes.py`. Expected: all pass.

---

### Task 4: Legion Admin

**Files:**
- Modify under `apps/legion_admin/src`: `api/AgentsAdminClient.ts`, `utils/routerPolicy.ts`, `components/admin/RouterPolicyForm.vue`, `components/admin/AgentGatewayList.vue`, `components/admin/AgentForm.vue`, `components/admin/AgentAdminCard.vue`, `views/TuningAdminView.vue`
- Test: `components/admin/RouterPolicyForm.test.ts`, `views/AgentsAdminView.test.ts`, `views/TuningAdminView.test.ts`

- [ ] **Step 1: Types.** In `AgentsAdminClient.ts` add `trusted?: boolean;` to `GatewayInfo` (comment: `/** Decision gateways only: whether confidential data may go to it. */`), and delete both `strategy` members (`AgentLlm` and `RouterPolicy`).

- [ ] **Step 2: Router policy.** In `routerPolicy.ts` delete `strategy: "both", ` from the defaults and the strategy check line. In `RouterPolicyForm.vue` delete the whole `<label>Decision strategy...</label>` line and replace the first `.hint` paragraph below the switches with:

```html
    <p class="hint">The models and their order are set under Models above. The next one is asked when one fails or is below the confidence threshold. Confidence scores are not measured accuracy.</p>
```

- [ ] **Step 3: `AgentGatewayList.vue`** decision mode.

Add `decision?: boolean;` to the props (comment: `/** A decision agent's list: decision gateways only, with their trust, and no model override. */`).

Replace the `providers` computed with:

```ts
const providers = computed(() => props.decision ? ["decision"] : Object.keys(props.catalog).filter((id) => id !== "decision"));
```

Add after `protocolOf`:

```ts
const isTrusted = (gatewayId: string): boolean => props.catalog[props.provider]?.find((g) => g.id === gatewayId)?.trusted === true;
```

In the template: the heading and first hint become

```html
    <div class="heading">{{ decision ? 'Models' : 'Gateways' }}</div>
    <p v-if="decision" class="hint">Asked in order; the next one when a model fails or is unsure. List untrusted models first and trusted ones last, with at least one trusted. Models come from Connections.</p>
    <p v-else class="hint">Tried in order. The first gateway is primary. Gateways come from Connections. A backup of another protocol takes a turn over only when no gateway of the primary's protocol is left.</p>
```

after the `role` span add:

```html
          <span v-if="decision" class="role" data-test="trust">{{ isTrusted(effective(row)) ? 'Trusted' : 'Untrusted' }}</span>
```

both `optgroup` labels use `decision ? 'Decision models' : <existing expression>`; wrap the model override `<label class="model-field">` in `v-if="!decision"` and add `class="row-model"` style `justify-content: flex-end` through `.row-model { justify-content: flex-end; }`; the footer hint reads `Drag or use arrows to reorder. At most {{ MAX_GATEWAYS }} {{ decision ? 'models' : 'gateways' }}. Changes apply when you save.`; the add button text is `＋ Add {{ decision ? 'model' : 'gateway' }}`.

- [ ] **Step 4: `AgentForm.vue`.**

Delete the `decisionStrategy` ref, its entry in `draftSignature`, and its line in the open watcher.

Change `DEFAULT_GATEWAY` to `{ anthropic: "claude", openai: "gpt", decision: "laya" }`.

Add above the open watcher:

```ts
/** What a decision agent asks when nothing else is chosen. */
const defaultRows = (): GatewayRow[] => isDecision.value
  ? [{ key: 0, gateway: "laya", model: "" }, { key: 1, gateway: "jev", model: "" }]
  : [{ key: 0, gateway: "", model: "" }];
```

In the open watcher, replace the `gatewayRows.value = [...]` statement with:

```ts
    gatewayRows.value = isDecision.value && !a?.llm?.gateway ? defaultRows() : [
      { key: 0, gateway: a?.llm?.gateway ?? "", model: a?.llm?.model ?? "" },
      ...(a?.llm?.fallback_gateways ?? []).map((choice, index) => ({
        key: index + 1,
        gateway: typeof choice === "string" ? choice : choice.gateway,
        model: typeof choice === "string" ? "" : choice.model ?? "",
      })),
    ];
```

In the provider watcher replace `gatewayRows.value = [{ key: 0, gateway: "", model: "" }];` with `gatewayRows.value = defaultRows();`.

In `buildConfig`, add before `const { id: _id, ...`:

```ts
  const decisionNames = gatewayRows.value.map((row) => row.gateway || "laya");
  if (isDecision.value && new Set(decisionNames).size !== decisionNames.length) {
    localError.value = "Each gateway can appear only once.";
    return null;
  }
  const decisionList = () => ({
    gateway: decisionNames[0]!,
    ...(decisionNames.length > 1 ? { fallback_gateways: decisionNames.slice(1).map((gateway) => ({ gateway })) } : {}),
  });
```

In the `if (isDecision.value) {` block replace the comment and `llm.strategy = decisionStrategy.value;` with:

```ts
    // A decision agent has a model list and a confidence, not language model settings.
    for (const key of ["gateway", "model", "fallback_gateways", "strategy", "reasoning_effort", "max_tier", "min_tier", "max_effort", "temperature", "max_tokens", "max_tool_rounds", "max_turn_tokens", "max_turn_seconds"]) delete llm[key];
    Object.assign(llm, decisionList());
```

(removing the old delete loop that stood there), and in the `else` branch change `delete llm.strategy;` to nothing (delete the line).

In the `isRouter` block replace the `config.llm = ...` line with:

```ts
    config.llm = { provider: "decision", ...decisionList(), ...(confidence === undefined ? {} : { min_confidence: confidence }) };
```

Template: in the model tab replace the `<div v-if="isDecision" class="grid">` block so it holds only the Minimum confidence field; change the gateway list element and remove the disabled model input:

```html
        <AgentGatewayList v-model="gatewayRows" :gateways="gateways" :catalog="providers" :provider="provider" :decision="isDecision"
          :default-gateway="DEFAULT_GATEWAY[provider] ?? ''" :busy="busy" @pick="pickGateway" />
```

(delete `<label v-else class="field"><span>Model</span>...</label>`). In the behaviour tab insert before `<RouterPolicyForm`:

```html
      <AgentGatewayList v-if="isRouter" v-model="gatewayRows" :gateways="gateways" :catalog="providers" provider="decision" decision
        default-gateway="laya" :busy="busy" @pick="pickGateway" />
```

and change the following `<template v-else>` to `<template v-if="!isRouter">`.

- [ ] **Step 5: `AgentAdminCard.vue`.** Add `decision: "laya"` to the `defaults` object in `gatewayOrder`. Replace the two-line `Provider`/`Strategy` row pair's second entry with:

```ts
  { label: props.agent.llm?.provider === "decision" ? "Model order" : props.agent.llm?.fallback_gateways?.length ? "Gateway order" : "Gateway",
    value: gatewayOrder.value },
```

Replace the Router paragraph with:

```html
      <p v-if="agent.role === 'router'" class="focus">
        Models asked in order: {{ gatewayOrder }}.
        Agent and model decisions are configured in Edit.
        <template v-if="decision?.fallback_available === false">No fallback model can be asked: check Model gateways.</template>
        <template v-if="decision?.local_status === 'unavailable'">The local model is unavailable: check that its service is running.</template>
      </p>
```

- [ ] **Step 6: `TuningAdminView.vue`.** Delete the `STRATEGIES` constant and the `classifier.${feature}.strategy` field; the group note becomes `"Confidence for this feature. It asks the Router's models. Enable the feature in its configuration file."`.

- [ ] **Step 7: Tests.**

`RouterPolicyForm.test.ts`: delete `expect(changed.strategy).toBe("both");`; delete the `strategy: "bogus"` assertion; replace the test `edits strategy and minimum confidence...` with:

```ts
  it("edits the minimum confidence without changing deadlines", async () => {
    const wrapper = mount(RouterPolicyForm, { props: { modelValue: routerPolicyDefaults(), busy: false } });
    await wrapper.get('[data-test="router-confidence"]').setValue("0.8");
    expect(wrapper.emitted("update:modelValue")![0]![0]).toMatchObject({ min_confidence: .8, deadline_seconds: 10 });
  });
```

and replace the last test's two text assertions with `expect(wrapper.text()).toContain("The next one is asked when one fails");`.

`AgentsAdminView.test.ts`: in `PROVIDERS.decision` add `trusted: true` to both entries. In `clears incompatible gateway choices when changing provider...` rename it to `...and starts a decision agent with Laya then Jev`, replace the lines from the `add-gateway` expectation to the end of its assertions with:

```ts
    await wrapper.find("[data-test=model-type]").setValue("decision");
    expect(wrapper.findAll("[data-test=gateway-row]")).toHaveLength(2);
    expect(wrapper.findAll("[data-test=trust]").map((tag) => tag.text())).toEqual(["Trusted", "Trusted"]);
    expect(wrapper.find("[data-test=model]").exists()).toBe(false);
    await wrapper.find("[data-test=min-confidence]").setValue("0.85");
    await submit(wrapper);
    await flushPromises();
    expect(update.mock.calls[0]![1].llm).toEqual(
      { provider: "decision", gateway: "laya", fallback_gateways: [{ gateway: "jev" }], min_confidence: 0.85 });
```

In `edits Router policy...` the router fixture's `llm` becomes `{ provider: "decision", gateway: "laya", min_confidence: 0.9 }` with `decision: {}`; the details assertion becomes `toContain("Models asked in order: laya")`; remove the `decision-strategy` expectation; the saved config assertion becomes:

```ts
    expect(update.mock.calls[0]![1]).toMatchObject({ role: "router", delegable: false,
      llm: { provider: "decision", gateway: "laya" }, decision: { deadline_seconds: 7 }, tools: { deny: ["*"] } });
```

`TuningAdminView.test.ts`: the defaults become `auto_tier: { min_confidence: 80 }, auto_route: { min_confidence: 80 }`; replace the test `selects a decision strategy and saves it` with:

```ts
it("offers no decision strategy", async () => {
  const wrapper = await show(view());
  expect(wrapper.find('[data-path="classifier.auto_tier.strategy"]').exists()).toBe(false);
  expect(wrapper.find('[data-path="classifier.auto_tier.min_confidence"]').exists()).toBe(true);
});
```

- [ ] **Step 8: Run** from `apps/legion_admin`: `CI=1 pnpm exec vitest run src/components/admin/RouterPolicyForm.test.ts src/views/AgentsAdminView.test.ts src/views/TuningAdminView.test.ts && pnpm exec vue-tsc -b`. Expected: all pass, no type error.

---

### Task 5: Documentation and commit

**Files:** `apps/legion/README.md`, `agents/README.md`, `configs/README.md`, `gateways/README.md`, `src/README.md`, `src/llm/README.md`, `.agents/skills/legion-agent-scaffold/SKILL.md`

- [ ] **Step 1: Replace every description of `strategy`.** Search these files for `strategy`, `laya-only` and `jev-only`. Rewrite each sentence or table row that describes the agent or feature setting with this text, adjusted to the place:

> A decision agent names its models in `llm.gateway` and `llm.fallback_gateways` (saved decision gateways, at most 20, no `model` field; default `laya`, then `jev`). They are asked in order, and the next one gets the questions the one before failed or was unsure about. A call waits at most the gateway's saved Timeout, and at most 5 seconds while another model remains. Untrusted models come first and trusted models last, with at least one trusted; `confidentiality-checker` takes trusted models only. The Router, automatic model tier and automatic specialist routing use the Router's list. A file or saved edit that still has `llm.strategy` or `decision.strategy` is read as the matching list: `laya-only` is `laya`, `jev-only` is `jev`, `both` is `laya`, then `jev`.

In the README field table, the `llm.strategy` row becomes a row for `llm.gateway` / `llm.fallback_gateways` of decision agents. In the Router privacy paragraph, say that the tracked `router.json` lists `jev` only, and that listing a local model keeps routing text on this machine. Leave sentences about the Laya service's own `strategy` gateway field as they are. `scripts/check_triage_cases.py` keeps its `--strategy` flag.

- [ ] **Step 2: Commit.**

```bash
git add apps/legion apps/legion_admin .agents/skills/legion-agent-scaffold
git commit -m "feat(legion): decision agents ask an ordered list of models"
```

End the commit message with the attribution line given in the session.
