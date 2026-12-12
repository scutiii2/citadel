# _TODO.md

Deferred items — not scheduled, revisit when the trigger condition below is met.

## Generator capability: picker, grouper and random tools (added 2026-12-03)

**Context**: Extend the `generator` capability (`apps/armory/src/capabilities/generator`, `tool_gen_*`) and the Ember Generator page (`apps/ember/src/features/generator/GeneratorView.vue`). Today it covers only passwords, passphrases, PINs and TOTP. This is one task covering all the items below.

**Picker**:
- Tool parameters: `pool` (list of strings), `rounds` (integer, number of times to choose an item), `eliminations` (boolean, default `true`: remove the chosen item from the pool for the next round).
- Returns the list of chosen items, one per round.
- Input: a CSV file, or strings pasted or typed on the input screen, one per line. Enter only moves to a new line.
- Settings: number of items to show (say in the UI that each item is chosen in its own round) and eliminate chosen item (true/false).
- Animation styles for a single output: wheel picker, card shuffle, animated racing game with different animals.
- Animation style for multiple outputs: gacha, like the Genshin Impact pull animation.
- Weights for each item.
- Presets, for example alphabet and countries.

**Grouper**:
- Tool parameters: `pool` (list of strings), `groups` (integer, number of groups), `max_item_per_group` (integer, default `-1`, meaning no limit).
- Returns the list of groups and the list of ungrouped items.
- Input: same as Picker.
- Settings: number of groups and maximum items per group.
- Animation styles shown one by one: picker wheel; names pulled from side A to side B onto their group.
- Animation style shown all at once: cards shuffled, then dealt into groups.

**Two Sides**: a coin toss. Accepts two values; each round selects one of them.

**Number**: random number from a minimum to a maximum.

**Color**: show the full color spectrum on a wheel. Animate the picker as it moves randomly across the wheel, then settles on the generated color.

**Palette**: color palettes from a catalog taken from popular color palette websites (check each source's terms before copying).

**Date**: random date between a start date and an end date.

**Not specified yet**: parameters, settings, UI and animations not listed above are decided at implementation.

**Revisit when**: user wants it built. Brainstorm the design first.

## Ember web and app: context menus, Notes rework, page revisions, sidebar rearrangement (added 2026-12-02)

**Context menu**: Notes and Skills have card action menus. Add page-specific context menus to other Ember pages later.

**Notes page**:
- No folders: do not allow creating them and drop any folder support.
- Text formatting.
- Checkboxes and checklists, and radio boxes.
- Background colour options, unsaturated colours only.
- Collaboration: both users edit the same note at the same time; only the owner can delete it; a collaborator can leave.
- Archive.
- Version history.

**UI revisions**: review the design of every page except Notes.

**Sidebar rearrangement**: implemented. Hold a sidebar item for 1.5 seconds and drag it onto another item, or use Alt+Up and Alt+Down. Right-click to pin to the header or footer, unpin, or hide. Use the plus button above the footer to restore hidden pages. Each account saves its own layout.

**Revisit when**: user picks one of these. Notes items need a design first; a prototype exists in `apps/ember/src/features/notes/NotesPrototype.vue` (untracked).

## Converse voice page in Ember (added 2026-12-01)

**Context**: Bring Converse's pseudo-duplex conversation experience into a native Ember page. Reuse Ember's existing STT, TTS and Legion-backed conversation features rather than duplicating the standalone Converse pipeline. Use Converse as a reference for turn-taking and interruption.

- Coordinate continuous listening, speech detection, transcription, thinking, audio playback, interruption, errors and session cleanup. Stopping speech playback must allow the user to continue naturally.
- Run the live conversation agent through Legion using a selectable gateway. Default to the Claude light tier, with the GPT light tier as fallback; persist the selection and indicate when fallback is used. Check existing gateway support and the cross-provider fallback item below.
- Let the conversation agent delegate work asynchronously through Legion while the voice conversation continues. Background tasks select their own appropriate model and gateway; the conversation gateway selection does not constrain them.
- Give each task its own conversation containing its details. Keep a lightweight task index with status and a link to that conversation, and allow authorized access to relevant task conversations without loading every task's full history into the voice agent's context. Persist task state and results across restarts.
- When a task completes, announce its result conversationally in any active voice conversation, even if the topic has changed. Wait for a natural pause, introduce the earlier request, and give a brief summary. Support follow-up questions or deferring the result. If several tasks complete, let the user choose which to hear. Keep unannounced results available when no voice session is active.
- Verify light-tier delegation, context handoff, gateway fallback, microphone and playback behavior, interruption, and inference resource contention. Respect existing authentication, permissions and approval flows.

**Spec**: `docs/superpowers/specs/2026-12-01-converse-voice-design.md` (reviewed). It records what the existing task execution, conversation access and gateway configuration already cover.

**Revisit when**: user wants the voice page built. Write the implementation plan from the spec first.

## server_manager capability page (added 2026-10-06)

**Context**: Capability pages are built (spec: `docs/superpowers/specs/2026-10-06-capability-pages-design.md`); only `generator` has a `gui/page.json`. `server_manager` (start, stop, restart, list Docker apps on the host; fetch an app's log) is the other built-in capability. Skipped for now.

- **Simple page, no code change**: a `gui/page.json` with an app list `table` (`tool_srv_listApps`) and one form each for start, stop and restart (typed container name; a dropdown needs an `options_url` on the tool's `name` parameter).
- **Proper control panel, needs the page format extended**: row actions on a table (a Start/Stop/Restart button per app), download cards (so the log download works on the page), and several tools in one section (a list that refreshes after an action).
- Note: these tools are not approval-gated; anyone with `tools.use` could stop any app on the host (see the capability README).

**Revisit when**: user wants it built.

## Verify the web engines against the live APIs (added 2026-10-07, rewritten 2026-11-27)

The engines in `apps/armory/src/capabilities/web_research/engines/` have mocked tests for Tavily and Firecrawl. Live verification remains:

- Set the Tavily key, the Firecrawl key, and the Firecrawl Local address and token on the Armory Admin Settings page.
- Try `/web read`, `/web map` and `/web crawl` on a real URL once per engine (blank the keys above it), and check each answer's shape. Firecrawl Local has never been built.
- Check Scrapy inside the Armory container.

## Verify the Docker deployment end to end (rewritten 2026-10-25)

**Done**: Dockerfiles for every service, one root `docker-compose.yml` (`core` network, service-name URLs, `0.0.0.0` binds), the Zima overlay, container-only configs in `docker/configs/`, volumes for the data folders, the Docker socket mounted into `armory`, Laya (`laya` replicas behind `laya_lb`, built from `../LayaModel`) in the stack, `dev_deploy.bat` per service and `tools/deploy.bat` (publish to `live`, push `.env` and `config_*.json`, set `COMPOSE_FILE` on the server). `server_launcher` and the per-app `run.bat` files are gone. See `docs/deployment.md`.

**Still to verify** (none of it has been run on the box):
- `tools/deploy.bat` against the real server: option 2 (one-session `tar` push as `lex`, `COMPOSE_FILE` line, the chown helper) and option 1 (publish to `origin/live`). Same for `LayaModel/tools/deploy.bat` and `Bard/tools/deploy.bat` (Bard: publish creates `origin/live`; first start downloads the Piper voice).
- Verify Bard, Scribe, and Reader from Armory Admin → Connections. Check `bard__tool_bard_speak`, read aloud, microphone dictation, and attached documents on a deployed stack.
- Move tool services from per-caller tokens to signed service assertions in a follow-up.
- A full `docker compose up -d --build` on ZimaOS with `LayaModel` next to `Citadel`, then `tool_srv_listApps` returning the `citadel-*` containers.
- `LAYA_URL=http://legion:29611/mcp` in `apps/armory/.env`: confirm legion listens on 29611 inside the container and tickets get grouped.
- Self-stop: `/server stop armory` kills the server running the tool; expected, but it cannot be restarted from the same chat.

**SMTP credential rotation (repository cleaned 2026-10-09)**: `zima_host.yaml` is deleted (2026-10-25), but its old inline password remains in Git history. Still required: revoke the exposed password at the mail provider, put a replacement `SMTP_PASSWORD` in the deployment `.env`, recreate the container and verify email delivery.

**Revisit when**: the next deploy to the box.

## Verify specialist agents and consider follow-up features (added 2026-10-07)

The agents are implemented. These manual checks remain unverified:

- **Writer** (`writer`, port 29623; it replaced `email-assistant`): paste an email and check its summary, triage and draft reply.
- **Analyst** (`data-analyst`, port 29613): attach a CSV, ask for a total and a top 5, and check the results. Also ask which agent used the most tokens this week (usage merged in).
- **App monitoring** (now in `server-ops`): verify an explicitly requested app start shows `watched`, and a crash sends the original owner an email. URL/port checks and recurring schedules are unavailable.
- **Ember routing**: check delegation across the specialist roster with Laya routing enabled.

Optional follow-up features, not implemented:

- **Email**: read-only IMAP mailbox access, then saved drafts. Decide credentials in `.env` and treat mail content as untrusted. The existing email service provides SMTP sending for capability-owned JobWatchers, including ServerWatcher.
- **Data analysis**: sandboxed code execution, `.xls` support, charts and downloadable results.
- **Scheduling**: recurring monitoring, alerts on every change, log/file patterns, other recipients (requires an allowed-domains rule), SMS or push.

**Revisit when**: user wants the manual checks run or picks a follow-up feature.

## Sandboxed workspace for ai_agent (added 2026-10-09)

**Context**: Items 1 to 6 of the 2026-10-09 agentic-harness review (budget guard, delegated cancel, plan tool, tool-activity persistence, compaction, persistent memory) are done. One remains.

**Open**: a sandboxed workspace (files and shell): an isolated per-user directory and a limited command runner, fitted to the approval flow. Real security risk. Best as a new `mcp_server` capability, not inside `ai_agent`. Hardest. Also open from the memory work: retry or periodically sweep failed memory purges (a purge is best effort today: orphaned notes stay when mcp_server was unreachable or had no token).

**Revisit when**: user wants to tackle a sandboxed workspace; brainstorm that design first.

## Chess: standalone project (added 2026-10-09, backend built 2026-10-16, decoupled 2026-10-19)

**Context**: `Python/chess` is its own project, not part of Citadel or Ember. A conventional engine proposes and scores moves and its own local Laya picks among the top candidates, with the engine's best move as fallback. Laya is required, not optional. Port 8070, renamed from `mini_games` 2026-10-16. Spec 1 (backend, 144 tests, Laya eval in `docs/laya-eval.md`) merged as `8c4dc28e`.

**Dropped 2026-10-19**: the `portcullis` proxy with an `ember_web` page (old spec 2) and the mcp_server/armory chat tools (old spec 3). Chess does not use legion; it has its own Laya client.

**To do** (tracked in `Brain/Projects/chess.md`; chess has no git repo yet): (run.bat and 103 tests pass 2026-10-19; Tetris removed, chess only) `git init`; own UI; an autonomous brain; decide the auth headers and the folder name; session persistence.

**Optional phase 2**: stronger chess engine, `Python/chess/docs/phase-2-stronger-engine.md`. Stockfish, if added, is a separate picker; Laya stays.

**Revisit when**: user continues chess; start with the to-do list above.

## Context breakdown for delegated agents (added 2026-10-17)

**Context**: The context panel (opened from the header's context meter) breaks the answering agent's prompt into system prompt, delegable agents, built-in tools, MCP tools and messages, estimated or counted by the provider (`apps/legion/src/providers/context_breakdown.py`). When the orchestrator delegates, each specialist runs its own prompt, and none of that is broken down.

- Each agent would build its own breakdown; `ai_agent` already returns one usage row per agent in `agent_usage`.
- `portcullis` would pass each agent's breakdown along with its usage row (`AgentUsageIn` in `routes/chats.py`), and the panel would add a per-agent section.
- Open question: a specialist's prompt never fills the orchestrator's window, so this answers "what did each agent's prompt cost", not "how full is my context". Decide if that is worth a panel section before building.

**Revisit when**: user wants to see where a delegated answer's tokens went.

## Make chat Stop (cancel) near-instant (added 2026-10-18)

**Context**: Stop in the Ember chat page is cooperative. `ember_web` `chat.stop()` calls `POST /chats/{id}/cancel`, `TurnRegistry.cancel` (`apps/portcullis/src/services/turns.py`) sets `cancel_requested`, publishes `cancelling`, and forwards `cancel` to ai_agent. There the flag in `apps/legion/src/providers/cancellation.py` is checked only between provider rounds (`anthropic_provider.py`, `openai_provider.py`), so an LLM call or tool call already running finishes first. Approval and question waits already poll the flag.

**Plan**, by payoff:
1. **Abort the in-flight LLM call**: check the flag per streamed chunk and close the HTTP stream on cancel, then raise `ChatCancelled`. The partial text is already kept (`turns.py`). `bind_request` already carries a per-turn `threading.Event` into worker threads.
2. **Abort running tool calls**: `dispatch_with_progress` stops waiting and raises `ChatCancelled`. Python cannot kill a thread, so the tool runs on as an orphan. Safe for read-only tools; decide per tool for ones with side effects. Check that the delegation loop (`delegation.py`) polls fast enough.
3. **Instant UI in portcullis**: finish the turn at once on cancel (save the streamed text, publish `final` with `cancelled: true`, drop later agent events) while the agent cancel runs in the background. Risk: the next turn in that chat must not overlap the orphaned one.

**Also check**: a failed gateway cancel is only logged (`turns.py` `cancel`), so the user sees "stopping ..." while the turn keeps running; and cancel arriving between `turn.asking = True` and the request being sent may be missed.

**Revisit when**: user wants Stop to feel instant. Read the provider streaming code and `dispatch_with_progress` first, then propose the exact change for step 1.

## Frontend for db_gateway (added 2026-10-18)

**Context**: `apps/treasury` is backend only (`auth.py`, `config.py`, `registry.py`, `run.py`, `seed.py`, `backends/`); no UI exists. Only `ember_web` (`NotesView.vue`, `NotesClient.ts`) touches it, as a notes feature. Build a gateway frontend that uses the ember_web and ember_admin designs (shared tokens, components, radius scale, in-app confirms).

- Decide first which app hosts it (likely `ember_admin`, since it is an admin tool) and which gateway routes it needs; check `registry.py` and `run.py` for the API.
- Follow the `ember-frontend-design` and `ember-feature-scaffold` skills; any new `portcullis` route proxies to the gateway behind a permission.

**Revisit when**: user wants it built. Brainstorm the design first.

## Full cross-provider gateway fallback (added 2026-10-19)

**Context**: An agent's gateway list (primary plus `llm.fallback_gateways`) is limited to one provider. `AgentForm.vue` shows only the selected provider's gateways and resets the list when the provider changes. In legion, `fallback_gateways` entries accept only `gateway` and `model` (`apps/legion/src/agents/agent_spec.py`), and failover lives inside each provider module (`openai_provider.py`, `anthropic_provider.py`), which each read only their own gateway files. Anthropic and OpenAI use different message and tool-call formats, so a mid-turn switch needs the history converted.

**Plan**:
- **Spec**: add an optional `provider` to each fallback entry (default: the agent's provider). Validate it in `agent_spec.py`, `agent_config.py` and `agent_store.py`.
- **Failover above the providers**: move the retry loop out of the provider modules so a failed round can be retried on another provider. Keep completed tool results; strip gateway-bound thinking/reasoning.
- **History converter**: convert Anthropic and OpenAI message and tool-call history both ways, including tool results already collected in the turn.
- **portcullis**: pass the new field through the agent admin routes and validation.
- **ember_admin**: one gateway list across providers, each row labelled with its provider (`AgentForm.vue`, `AgentGatewayList.vue`); stop resetting rows on provider change.
- **Docs and tests**: README "Gateway failover" and the `legion-agent-scaffold` skill; unit tests for the converter and failover order.

**Cheaper first step**: fail over to the other provider between turns only (the next turn starts fresh on the backup), which skips the converter.

**Revisit when**: user wants it built. Brainstorm the failover design first.

## Move Treasury out of Citadel into its own stack (added 2026-10-28)

**Context**: `apps/treasury` (the db_gateway) lives inside Citadel and ships in the root `docker-compose.yml`. It should deploy as its own stack, because other services will use it too, not just Citadel.

- Move it to its own project folder with its own repo, `docker-compose.yml`, `.env` and `tools/deploy.bat` (like `LayaModel` and `Bard`).
- Citadel services that call it (`portcullis` notes, `NotesClient.ts` path) reach it by URL on a shared Docker network, not by service name inside the `core` network.
- Remove it from Citadel's root compose, `docker/configs/`, `tools/deploy.bat`, `docs/deployment.md` and the Citadel docs and vault note.
- Check auth: other services need their own tokens or clients in `auth.py` and `registry.py`.
- Update the "Frontend for db_gateway" item above, since the gateway frontend then lives with Treasury.

**Revisit when**: user wants it built. Brainstorm the split first.

## Give the tool and model services their own network (added 2026-11-18)

**Context**: Every service in `AI/ToolServices` (Bard, Converse, Lens, Mimic, Reader, Scribe), every one in `AI/ModelServices` (17 of them) and the two gateways in `AI/ModelProviders` declare `citadel_core` as `external: true`. Citadel's compose creates and owns that network, so these services cannot start unless Citadel has created it, and their traffic crosses Citadel's private network. On the ZimaOS box this already showed: six of them were attached when the old Citadel stack went down, so `docker compose down` could not remove the network. They are meant to be independent.

**Plan** (do it after the fresh Citadel stack has been tested on the box):
- **Network**: one neutral network `ai_net`, created once with `docker network create ai_net` and declared `external: true` in every compose file, Citadel's included. Do not pin a subnet (Citadel's `core` pins `172.28.0.0/16`). First check on a throwaway pair of compose files whether two projects may both declare a non-external network with the same `name:`; if Compose accepts it, that removes the manual create step.
- **Citadel**: keep `core` for its own internal traffic. Put `armory`, `legion`, `conversationgateway` and `decisiongateway` on both `core` and `ai_net`, because they are the ones that call the tool and model services by container name (`http://bard:29400`). The other Citadel services stay on `core` only.
- **Services**: replace the `citadel_core` block in each of the 26 compose files with `ai_net`; names and ports do not change, so stored addresses stay valid. Run it with the `tool-service-parity` and `model-service-parity` skills so all files change the same way. Remove the "start the Citadel stack first" comments.
- **Scripts and docs**: any `run.bat` or deploy tooling that creates or assumes `citadel_core` runs `docker network create ai_net` if it is missing. Update each service's `docs/guide-docker-*.md`, `docs/deployment.md` of Citadel, the service parity skills, and the vault notes.
- **Rollout on the box** (one service at a time, a short outage each): create `ai_net`; edit and `docker compose up -d` each service; do Citadel last; then `docker compose down` in Citadel removes `citadel_core` cleanly.
- **Check**: from `armory` and `legion`, call every service by name; stop Citadel and confirm each service still starts alone; start a service with Citadel down.
- **Rollback**: put the old `citadel_core` block back and run `docker compose up -d` in that service. The old network stays until Citadel is torn down.

**Revisit when**: the fresh Citadel stack works on the box. Related: "Move Treasury out of Citadel into its own stack", which needs the same shared network.

## Temporary file folders shared by link: built 2026-11-25, verify on the box

**Done**: Portcullis `routes/shared_folders.py` and `services/shared_folder_service.py` (tables `shared_folders`, `shared_folder_files`, migration 0031, permission `folders.use`), Ember pages `/folders` (owner) and `/folder/:token` (public), `client_max_body_size 100m` in `apps/ember/nginx.conf`. Caps: 100 MB per file, 500 MB and 50 files per folder, 3 open folders and 1 GB per account.

**Still to check by hand** (nothing run in a browser or on the box):
- Rebuild `ember` and `portcullis` on Zima; check a 100 MB upload through the Tailscale URL (any proxy in front needs a 100 MB body limit too).
- Roles other than those holding `chat.share` do not get `folders.use`; grant it in Portcullis Admin if wanted.
- Two uploads at the same moment can pass a folder cap by one file each (shortcut noted in the service).

## Encrypted anonymous meeting room (added 2026-11-25)

**Context**: An Ember user (the host) creates a text-only meeting room and sends the generated link to a guest. The guest does not log in and shows as "anonymous".

- **Length**: the host sets 30 minutes up to 1 hour; the room closes then.
- **Encryption**: end-to-end. The key sits in the link's `#fragment`, so the server never sees it; the server relays ciphertext only (WebCrypto AES-GCM).
- **Never saved**: conversations are never stored anywhere: no database, no disk, no logs, no chat history, no memory or Brain note, no usage record of message text. The relay holds ciphertext in memory only while it forwards it, and closes the room's state at expiry. Access logs and error logs must not carry message bodies or the link's `#key`. A test must check that no message text reaches disk or a log.
- **No history**: the server stores no messages. A guest who refreshes loses everything before the refresh; it cannot be recovered. Keep the guest's name/slot so a refresh can rejoin.
- **Message prune**: the host sets a maximum prune time for messages (10 seconds up to 5 minutes); only the host can change it. Each message, from host or guest, can get its own prune time up to that maximum; the message disappears from every screen at that time. The server rejects a longer time.
- **Limits to state in the UI**: prune and "no history" only bind honest clients; a guest can screenshot or copy a message. Text only, no files. Cap message length and rate.
- **Build**: WebSocket (or SSE plus POST) relay in `portcullis`, kept in memory with the room timer; check nginx upgrade headers for the public path. Host page in `apps/ember`, guest page served without login.

**Revisit when**: user wants it built. Brainstorm after the temporary-folder item, since both need public guest routes.

## Complete code mode in Legion (added 2026-11-27)

**Context**: Part of the idea exists. A round's read-only calls run in parallel (`apps/legion/src/runtime/tool_batch.py`), and specialists get `run_tools` (`runtime/run_tools.py`): a fixed list of up to 10 steps that pass results with `$ref` and return only the steps the model asks to see. The model cannot write code to drive tools.

**To build**:
- A code step: the model writes a short script that calls its tools, with loops, conditions and filtering of results, and only the script's output returns to the model.
- A sandbox for that script: no host files, network or secrets; time, memory and output limits.
- Every tool call from the script goes through the same turn guard, approvals, tool filters, confidentiality check and step events as an ordinary call.
- Tool definitions loaded when needed, so each round no longer resends them all (the math tools alone are about 31,000 characters).
- Decide: whether the orchestrator gets it, the script language and runtime, how an approval pauses a running script, and whether `run_tools` stays.
- Measure token use and rounds before and after on a few real turns.

**Revisit when**: user wants it built. Design and spec first.

## OmniRoute and FreeLLMAPI search in Armory (added 2026-12-13)

**Context**: Both gateways offer `POST /v1/search`. Armory's `tool_web_search` (`apps/armory/src/capabilities/web_research`) tries only Tavily, then hosted Firecrawl. ClaudeBridge 0.4.0 has this search: see its `src/mcp_servers/search_backends.py`.

**To build**:
- A search-only engine per gateway (`engines/gateway.py`) in the existing fallback chain; read, map and crawl stay as they are.
- Settings: an address and API key for each gateway on Armory Admin's Settings page; a blank one is skipped. They are separate from the gateway keys Legion holds for models.
- Proposed order, not yet agreed: OmniRoute, FreeLLMAPI, Tavily, Firecrawl (gateways first saves paid credits).
- Request fields differ: OmniRoute selects news with `search_type`, FreeLLMAPI with `topic`; result text is `snippet` from OmniRoute, `content` from FreeLLMAPI.

**Revisit when**: user wants it built.
