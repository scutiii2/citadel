# agents/

Each tracked `<id>.json` defines one agent: the shared default. The admin UI
never writes these files. Its edits (model, tier caps, `enabled`, persona, a
new agent...) go to the untracked `../.data/agent_overrides.json`
(`{id: <whole agent file>}`), which replaces the tracked file for that agent on
this machine, so per-machine choices stay out of Git. Edit the tracked file by
hand to change the shared default; it is shadowed here while an override
exists. Deleting an agent in the admin UI removes both. There are no template
copies or startup seeding.

The committed roster includes Ember as its enabled entry agent and the
existing specialists. Every enabled agent needs a distinct port, and exactly
one enabled agent must set `entry: true`. Add an agent by creating a new file
or copying a definition to a new id and adjusting its port and role. Disable
an agent with `enabled: false`.

Every file requires `role`: `orchestrator`, `router` or `specialist`. Only an
orchestrator may be the entry agent or receive delegation/roster tools. Routers
have no tools, cannot be entries or delegates, and use provider `decision`.
Specialists are delegable by default; set `delegable: false` for direct-call helpers.
The former orchestrator/internal-role flags are rejected in definitions.

Language agents use `llm.provider` `anthropic` or `openai`, with gateway/model,
generation options and ordered fallback gateways. Their presets
are `../gateways/<provider>/<gateway>.json`.

Decision agents use `llm: {"provider": "decision", "gateway": "laya",
"fallback_gateways": ["jev"], "min_confidence": 0.9}` (`min_confidence` is optional: leave it out to use
each model's own thresholds). The list holds saved decision gateways, untrusted ones first and trusted ones
last, at least one trusted; the next one is asked when one fails or is unsure.
Model, generation and language settings are rejected. Laya's
internal service strategy is gateway config, read on each call. A router's
`decision` policy sets its routing confidence and limits separately.

A tool from an outside MCP connection uses the name `<server-id>__<tool>`.
Add a matching `tools.allow` glob such as `bard__*` to offer it to the agent.
An empty allow list leaves outside connection tools hidden, and `tools.deny` still wins.
Outside tools follow the normal approval policy, including in Auto mode.

Keep deployment credentials outside tracked definitions. See `../README.md`
for the field descriptions and examples.

The supervisor watches this directory and the overrides file and reconciles
validated changes.

`mathematician.json` defines the delegable mathematics specialist on port 29620.
It permits `tool_math_*` and Stronghold’s `stronghold__tool_ticket_createTicket`.
Data Analyst also permits `tool_math_solve`, `tool_math_batch` and `tool_math_table` for
attached-table formulas and reads the requester’s token usage with
`stronghold__tool_usage_summary`. Ember routes using the live roster; Reviewer checks math
independently and is offered only the tools listed in `reviewer.json`.
Armory's Mathematics capability must be enabled for math tools to be offered.

`mail-secrets.json` is a specialist on port 29625 that handles password/PIN/TOTP generation and email sending/replying.
`transcriber.json` is a tool-free, non-delegable helper on port 29630 that writes
down attached audio for the other agents (see "Attached audio" in the Legion README).

`context-summarizer.json` is a tool-free, non-delegable light-tier helper for
Router context briefs and Ember's manual/automatic conversation compaction.
It is called directly through `interpret`; it does not choose agents or tiers.

`resume-writer.json` is a tool-free, non-delegable specialist on port 29631
that structures raw resume text into structured data.

`resume-improver.json` is a tool-free, non-delegable specialist on port 29632
that improves the wording of resume fields.

`.data/agent_definitions.json` is its generated summary of all configured
agents; `.data/agent_registry.json` records registered running instances.
Both remain ignored runtime state, along with usage logs. Temporary admin
write files are ignored too.
