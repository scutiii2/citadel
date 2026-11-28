# Decision model list

## Goal

A decision agent names its models as an ordered list, like a chat agent: a main model and fallbacks. This replaces the three fixed strategies (`laya-only`, `jev-only`, `both`). Any saved decision gateway can be listed.

## Decisions

| Question | Decision |
|---|---|
| Shape of the setting | `llm.gateway` and `llm.fallback_gateways`, as for chat agents. |
| When the next model is asked | When the one before failed or was unsure. |
| Order | Untrusted models first, then trusted ones. At least one trusted. |
| Confidentiality Checker | Trusted models only. |
| Triage and ticket text | Follows the Triage Assistant's list. It is no longer forced to Laya. |
| Chat agents | Unchanged. |

## Settings

### Agent file

- A decision agent takes `llm.gateway` and `llm.fallback_gateways`, each a saved decision gateway's name. A fallback has no `model` field: the gateway's saved model is used. A name appears once, and a list holds at most 20.
- `llm.min_confidence` stays.
- A file with neither field means `laya`, then `jev`.

### Older files

Files and saved admin edits that still hold `llm.strategy`, or the Router's `decision.strategy`, are read as the matching list:

| Old value | List |
|---|---|
| `laya-only` | `laya` |
| `jev-only` | `jev` |
| `both` | `laya`, then `jev` |

`decision.strategy` wins over `llm.strategy` for the Router, as today. A list in the file wins over any old value. Saving writes only the new form. The tracked agent files change to the new form.

## Rules for a list

- Untrusted models come first and trusted models last, with at least one trusted.
- Every entry of `confidentiality-checker` is trusted.
- Saving an enabled agent that breaks a rule is refused (409), saying which rule.
- Changing a decision gateway's **Trusted** switch, in either direction, or deleting a gateway, is refused when it would break an enabled agent's list. The message names the agents.
- A listed gateway that is not saved is skipped when asking.
- A saved list that already breaks a rule still loads. The confidential rule below still applies to it.

| List | Allowed |
|---|---|
| FreeLLMAPI, Laya, Jev | Yes |
| Laya, Jev | Yes |
| Laya, FreeLLMAPI | No |
| FreeLLMAPI | No |

## Asking

- Models are asked from the top. The next one gets only the questions still unsettled: the one before failed, could not be asked, does not answer that question type, or answered below the threshold. Combining answers stays as today.
- A gateway Legion knows to be unreachable is skipped without a wait.
- Each call waits at most the gateway's saved **Timeout**. While another model remains in the list, it also waits at most 5 seconds. The fixed 60-second and 3-second caps for Laya and Jev are removed.
- The Router keeps its own deadline and remote timeout, which can only shorten these waits. A gateway counts as local when it is Laya or its kind runs on this machine (`trust.DECISION_LOCAL_KINDS`).
- A gateway's own length limit still applies (Laya reads at most 4,000 characters). A longer text goes to the next model.

## Confidential data

- Before text reaches an untrusted decision model, the Confidentiality Checker reads it, as today. A confidential request skips every untrusted model. This now follows the agent's list; for an orchestrator it follows the Router's list.
- The checker asks trusted models only, also when a saved list says otherwise.
- A confidential request with no trusted model available fails, as today.

## Router and automatic features

- The Router asks its own list.
- Automatic model tier and automatic specialist routing use the Router's list. Their `strategy` settings and the Router policy's `strategy` field are removed. Saved tuning values for them are ignored.
- The Router's status no longer reports a strategy. `fallback_available` is false when the list has a second model and none after the first can be asked. `local_status` describes the first local model in the list and is left out when the list has none.

## Triage and tickets

- Stronghold stops sending `local_only`, and Legion removes that request field.
- Stronghold asks the agent `triage-assistant` by name, not the first running decision agent.
- Ember no longer calls the Triage Assistant "a local model".
- The 4,000-character limit of the Triage form stays.

## Legion Admin

- A decision agent and the Router use the chat agents' model list editor, filled with decision gateways, without a model field. Each row shows whether the gateway is trusted, and a note states the order rule.
- A new decision agent starts with `laya`, then `jev`.
- The **Decision strategy** selects on the agent form, the Router policy form and the Tuning page are removed.
- The agent card shows the list in order.

## Compatibility

- An old value of `jev-only` becomes a one-model list. A saved server edit therefore behaves as before until an admin changes it.
- Automatic tier and routing change from their own default, `both`, to the Router's list. The tracked Router file lists `jev` only.
- A saved gateway **Timeout** (default 60 seconds) now applies to the last model, where Jev had a fixed 3 seconds.

## Documentation

Legion's `README.md`, `agents/README.md`, `configs/README.md`, `gateways/README.md` and `src/README.md`, and the `legion-agent-scaffold` skill describe the list.

## Testing

| Area | Covered |
|---|---|
| Legion settings | Old values read as lists; order and checker rules on save and on gateway changes. |
| Legion asking | Next model on failure and on an unsure answer; the 5-second cap; confidential requests; the checker's trusted-only filter; Router and automatic features. |
| Legion Admin | The list editor for decision agents; removed strategy controls. |
| Stronghold | The triage request and the agent it asks. |
| Ember | The changed wording. |

## Delivery

1. Legion and Legion Admin. Until part 2, a request with `local_only` still asks only `laya`.
2. Stronghold, Legion's removal of `local_only`, Ember wording, installer and publish.

The server needs a rebuild of Legion, Legion Admin and Stronghold. Parts 1 and 2 are published together or in this order.

## Not included

A per-agent model override for a decision gateway, an order rule for chat agents, and changes to the standalone DecisionGateway project.
