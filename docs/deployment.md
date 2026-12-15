# Deploying Citadel with Docker

Citadel runs as containers from one `docker-compose.yml`:

| Service | Role | Port |
|---|---|---|
| `ember` | chat web app for users | 26502 |
| `portcullis_admin` | admin web app: accounts, roles, invites, settings | 26501 |
| `legion_admin` | admin web app: agents, connections | 26500 |
| `armory_admin` | admin web app: capabilities, connections | 26503 |
| `stronghold_admin` | admin web app: usage, analytics, tickets, usage settings, tool services | 26504 |
| `treasury_admin` | admin web app: Treasury instances, connections and service addresses | 26505 |
| `portcullis` | backend for the web apps and the Windows app | internal (29601 with the ZimaOS overlay) |
| `armory` | MCP server (capabilities, including Server Manager) | internal 29600 |
| `legion` | AI agent, with the chat and decision model gateways built in | internal |
| `treasury` | database gateway | internal 29602 |
| `stronghold` | product logic, called only by portcullis | internal 29650 |

`ember` publishes 26502 on all interfaces (`EMBER_BIND` changes that). Portcullis, Legion and Treasury Admin default to all interfaces; Armory and Stronghold Admin default to loopback. The ZimaOS overlay opens all five to the LAN and publishes `portcullis` on 29601 for the Windows app. The rest talk over the internal `core` network; Legion also joins `llm_net` to reach model providers. Laya is not in this stack: it runs
from the separate `LayaModel` project (see "Laya" below) and legion reaches it through the host's published port, `http://host.docker.internal:29220`.

## 1. Local (Windows, macOS, Linux with Docker Desktop or Engine)

1. **The model gateways are built into Legion.** There are no gateway containers, ports, tokens or admin passwords. Gateway entries, with their keys, are added on the Legion admin app, **Connections**, **Model gateways**, and kept in Legion's database. See "Model gateways" below.
2. **Optional startup overrides.** Citadel does not need an `.env` file. `python tools/setup_env.py` copies the tracked examples if you want to edit startup overrides. It does not create passwords or replace existing files. Service identities are generated in the persistent `identity_*` volumes; the `trust_*` volumes hold public keys.
3. Start the stack:

   ```bash
   docker compose up -d --build
   ```

4. Open http://localhost:26502 for Ember, the browser app (the Windows app is another way in to the same server). Open http://localhost:26501 for portcullis_admin; the other admin apps are on 26500 and 26503 to 26505. On a fresh database, complete [first-run setup](#first-run-setup-and-password-recovery) in Portcullis Admin. Restrict access to trusted networks. A loopback-only bind hides a service from ServiceHub.

To rebuild one service, run `docker compose up -d --build <service>`, or double-click the `dev_deploy.bat` in that
service's folder (`apps/armory`, `apps/legion`, `apps/treasury`, `apps/stronghold`, `apps/portcullis`, `portcullis_admin`, `legion_admin`, `armory_admin`, `stronghold_admin`, `treasury_admin`).

```bash
docker compose ps              # state of every service
docker compose logs -f armory  # follow one service's logs
docker compose down            # stop and remove containers (volumes are kept)
```

Anything you edit inside a running container is lost on rebuild. Keep changes in the repo.

## 2. ZimaOS

ZimaOS is Linux with Docker and Compose, so the same compose file works. The overlay `docker-compose.zima.yml` does
one thing for the box: it publishes the five admin web ports (26500, 26501, 26503 to 26505) on all interfaces so the LAN can reach them; each login page is the only protection, so keep the box off the public internet. It needs Compose 2.24 or newer (`docker compose version`).

Without the overlay the base bindings from the table above apply. Deployment sets
`COMPOSE_FILE=docker-compose.yml:docker-compose.zima.yml` in the server's root `.env`, so a plain
`docker compose up -d --build` uses both files.

### Deploy from the PC: `tools\deploy.bat`

Double-click it for a menu:

| Option | Does |
|---|---|
| 1 | Publish code to the `live` branch (see "The live branch") |
| 2 | Copy the gitignored `.env` files to the server (configs come with git) as one `tar` stream over a single `ssh` connection (one password prompt), and set `COMPOSE_FILE` in the server's `.env` |
| 3 | Both: publish, then push |
| 4, 5 | Dry-run previews of 1 and 2 |
| 6 | Chown helper: copies `chown -R <user> <dir>` to the clipboard and opens the server's web terminal (root shell) so you can paste it |

The target is `lex@scutiserver1.local:/media/ZimaOS-HD/Apps/Applications/Citadel`. The server refuses root over ssh, so the script logs
in as `lex`; the web terminal is at `http://scutiserver1.local:7681/`. If option 2 fails with `Permission denied`, run
option 6 once (it also offers itself after a failed push). Set `DEPLOY_HOST`, `DEPLOY_DIR` and `DEPLOY_WEB_PORT` before
running to change them. After each action the script prints the commands to run on the server. Option 2 overwrites the
server's legacy environment files. Do not push over environment files on an existing deployment.

### First-time setup on the box

1. **Clone the `live` branch** onto the data disk, not the system partition. Publish it first (option 1). A private
   repo needs a deploy key or token.

   ```bash
   mkdir -p /media/ZimaOS-HD/Apps/Applications /media/ZimaOS-HD/Apps/ModelProviders
   git clone -b live <your-repo-url> /media/ZimaOS-HD/Apps/Applications/Citadel
   ```

   Already cloned `main`? Switch in place; the containers keep running:
   `git fetch origin live && git switch -c live --track origin/live`.

2. **Deploy `LayaModel` separately** (it is its own project and Citadel's compose does not start it). Run
   `docker compose up -d --build` in the `LayaModel` folder (`/media/ZimaOS-HD/Apps/ModelServices/DSC_Laya_Model`), in any order relative
   to Citadel. It publishes port 29220 on the host and Legion's decision gateway reaches it at `http://host.docker.internal:29220`
   (Compose maps that name to the host with `extra_hosts`), so the two stacks share no Docker network. Set
   that address on the `laya` entry under Model gateways (see below); if you change `LAYA_PORT` in `LayaModel`,
   change the port there to match. A container cannot resolve the server's own hostname (`scutiserver1`). See
   `LayaModel/deployment.md` for replicas, port and weights.

3. **Optional startup overrides.** Create a root `.env` only if you need an override or want to select the ZimaOS overlay without passing `-f`. Do not copy credentials or legacy environment files to the server. See [migration](#migrating-existing-deployments) before updating an existing stack.
4. **Keep the data and identity mounts.** Compose supplies the service addresses and trust and identity paths. Runtime settings are saved in each service's data directory. Armory capabilities are off on a fresh install. Set up email on the Email page of Armory Admin before using it.

5. **Start:**

   ```bash
   docker compose up -d --build
   ```

6. Open `http://<zima-ip>:26501` and finish [first-run setup](#first-run-setup-and-password-recovery) if prompted. Ember is on port 26502.

### Updating

Publish from the PC (`tools\deploy.bat`, option 1). Do not push legacy environment files. Then, on the box:

```bash
cd /media/ZimaOS-HD/Apps/Applications/Citadel
git pull
docker compose up -d --build
```

Use `up -d`, not `docker restart`, after any `.env` edit: `restart` does not reload `env_file`. If only `.env` or config
changed and no code did, add `--force-recreate`.

### The live branch

The box needs only what the stack builds from, not the whole repo. `tools/publish_live.py` builds a `live` branch from
`main` with just these paths:

- `docker-compose.yml`, `docker-compose.zima.yml`, `.env.example`, `docker/`, `tools/setup_env.py`
- `apps/armory`, `apps/legion`, `apps/treasury`, `apps/stronghold`, `apps/portcullis`, `apps/portcullis_admin`, `apps/legion_admin`, `apps/armory_admin`, `apps/stronghold_admin`, `apps/treasury_admin`
- `docs/deployment.md`

It leaves out other docs, skills, the rest of `tools/` and the Python `tests/` folders. `e2e/` and the
`src/*.test.ts` files stay because the web apps' tsconfig includes them. The path lists are at the top of the script;
add a path there when you add a compose service.

Commit `main` first: the script reads committed `main` without touching your working tree, index or branch. The `live`
commit is built on top of the remote tip, so pushes are normal fast-forwards with no force-push. A run with no changes
prints "already up to date". To run it without the menu: `py tools\publish_live.py [--dry-run]`.

### Releasing

A plain publish (`tools\deploy.bat` option 1) only updates the `live` branch, so it is fine for test deploys. A release is a separate step: set `VERSION` (and `pyproject.toml` where it has a version, to the same number), commit, then run `tools\deploy.bat` option R or `py tools\publish_live.py --release`. That publishes to `live` and tags the `main` commit `vX.Y.Z` and the live commit `live-vX.Y.Z`. A version already released with different live files is refused, so bump `VERSION`. While a version is not officially released yet, add `--replace` to move its tags.

`tools\make_zip.bat` then builds `zip_versions\Citadel-<VERSION>.zip` (no `tools/`, no git-ignored files, no older ZIPs; `.env.example` is included) and opens GitHub's new-release page for the tag.

### Dashboard tiles

Containers started from the CLI may not show in the ZimaOS dashboard (v1.8.0), and the "import Docker CLI" option in
Custom Install cannot adopt compose containers or build our images. Add external links instead; the containers stay
under compose.

1. In the dashboard, click **+** and choose **Add external link**. The label may differ by version.
2. Add a link per admin app, using the box's LAN IP (not `localhost`) so they work from other devices:

   | Name | URL | Icon |
   |---|---|---|
   | Ember Admin | `http://<zima-ip>:26501` | `apps/portcullis_admin/public/icons/icon-512.png` |

3. If the dashboard asks for an image URL, use `http://<zima-ip>:26501/icons/icon-512.png`. Avoid `icon-maskable-512.png`; its padding makes the tile look small.

Give the box a fixed IP (a DHCP reservation in the router) so the links keep working. If your version has no external
link option, use a browser bookmark.

### Service routes: other web UIs under Ember's address

In Portcullis Admin, **Service routes** registers a service's internal address (for example `http://host.docker.internal:29655`) and a path name. It then opens at `https://<box>.<tailnet>.ts.net/s/<path name>/` after the Ember login, limited to the permission you pick. Ember's nginx maps `/s/` to Portcullis's `/api/svc/`. Rebuild `portcullis`, `portcullis_admin` and `ember` to get it.

Only UIs that work under a path prefix load this way (not ones that link to `/assets/...` from the root), and WebSockets are not relayed. The page runs on Ember's origin, so register only services you trust. Others need their own Funnel port.

### Public access with Tailscale Funnel

Funnel publishes a web app on `https://<box>.<tailnet>.ts.net/` without a Tailscale client on the viewing device. Only Ember (port 26502) is meant to be published; keep the admin apps (26500, 26501, 26503 to 26505) on the LAN. Public signup must stay off, because anyone with
the URL can reach the login page.

1. In the Tailscale admin console, give the box the `funnel` attribute (`nodeAttrs` in the access controls) and turn on
   MagicDNS and HTTPS. The first `funnel` command prints an approval link if something is missing.
2. Set `"security": {"rate_limit": {"scope": "account"}}` in the portcullis config (`docker/configs/portcullis/app.json`).
   Behind Funnel every client reaches nginx through the Docker bridge, so the IP-based lockout would count all users as
   one address. With the default `"both"`, five wrong passwords from anyone would lock everyone out.
3. Rebuild and start Funnel. The `docker exec tailscale` prefix is for the ZimaOS Tailscale app; drop it if Tailscale
   runs on the host:

   ```bash
   docker compose up -d --build portcullis
   docker exec tailscale tailscale funnel --bg 26502
   docker exec tailscale tailscale funnel status
   ```

   Turn it off with `docker exec tailscale tailscale funnel --https=443 off`.

Funnel sends `X-Forwarded-Proto: https` for TLS requests. nginx passes it on, and portcullis adds `Secure` to the session
cookie when the request came through a `trusted_proxies` peer with that header. Plain-HTTP LAN access at
`http://<zima-ip>:26502` keeps working, with no `Secure` flag, so leave `cookie_secure` at `false`.

## Showing the admin apps inside ServiceHub

The five admin apps refuse to be framed (`frame-ancestors 'none'`). To let ServiceHub show them in its frame, set `HUB_FRAME_ANCESTORS` in the root `.env` to the exact origins you open the hub with (space-separated, quoted), for example `HUB_FRAME_ANCESTORS="http://scutiserver1.local:29880 http://192.168.1.50:29880"`, then run `docker compose up -d` to recreate the admin containers. Only those pages may frame them. In ServiceHub register each admin with "Open directly" ticked (the proxy would break their absolute `/assets` and `/api` paths), URL `http://host.docker.internal:26501` (the hub probes it from its container) and Link address `http://scutiserver1.local:26501` (what your browser frames). Unset or empty keeps `'none'`.

## Model gateways

Legion's agents call their models through two gateways that run inside Legion: a chat gateway (Anthropic, OpenAI-compatible and model-service providers) and a decision gateway (Laya, Jev, Ollama). They have no container, host port, access token or admin password, and they are not registered in ServiceHub.

- **Keys and tokens**: paste them into the entry's key or token field on the page. They are saved in Legion's settings database (`.data/legion/settings.db`), write-only (the page shows only that one is saved), and no `.env` file is needed.
- **Entries**: open the Legion admin app (`http://<host>:26500`), **Connections**, **Model gateways**. Add a gateway under *Chat models* or *Decision models*, start from a preset if one fits, then press its Test icon. Entries need no restart; agents pick them up within a minute.
- **Model schemas**: the chat gateway removes `input` UI annotations from tool parameter and structured-output schema nodes before sending them to providers. Property names and example values remain unchanged.
- **Tiers**: a chat entry can set a model and a "when to use" description for each tier (light, standard, heavy, extreme). Agents that delegate read the descriptions to pick the lightest tier that fits a task, and the page's values override the template file in `apps/legion/gateways/`. Agents read them when they start, so restart Legion after changing one.
- **Decision entries**: save two with exactly these ids. `laya`: kind `scuti`, URL of the Laya model service (`http://host.docker.internal:29220`), its token if it has one, strategy `english-then-typed`, window `4096`. `jev`: kind `typesafe`, model `jev-latest`, the actual Typesafe API key. Legion treats `laya` as the local gateway and `jev` as the cloud one.
- **Reaching the host**: an entry for a service published on the host (OmniRoute, Ollama, vLLM, Laya) uses `host.docker.internal`, never `127.0.0.1`. Legion's container maps that name to the host.
- **Data**: entries are rows in the `conversation_gateways` and `decision_gateways` tables of `.data/legion/settings.db`. Entries of the older gateway containers are not imported: add them again on the page (the old `gateways.json` files list what they were). The old access tokens are no longer used.
- **Trusted**: each entry has a *Trusted for confidential data* switch. A request that holds confidential data goes only to trusted gateways, and every enabled agent must keep one (`claude`, `gpt`, `gemini`, `nvidia`, `jev`, Ollama, the Scuti model services and Laya are trusted until you say otherwise; OmniRoute, OpenRouter, FreeLLMAPI, Bedrock and Vertex are not). See Legion's README, "Trusted gateways and confidential data".
- **Audio**: attached audio that Scribe cannot transcribe goes to the `transcriber` agent, which ships pointing at a gateway named `gemini`. Save that entry (preset *Google Gemini*, with its key), or point the agent at another OpenAI-compatible **chat** gateway, then switch **Hears audio** on and keep the entry trusted. Only a model that accepts audio input works, and no provider has been tried with audio yet. Up to 20 MB per file, WAV or MP3.
- **Secret key**: keys and tokens are encrypted in `settings.db`. The key is the file `.data/legion/secret.key` that Legion creates on first use. Back that file up separately from `settings.db`: with it, a restored database opens; without it, every key reads as unset and must be entered again.
- **Standalone copies**: `AI/ModelProviders/ConversationGateway` and `DecisionGateway` stay as separate projects for other callers. Legion's copy is part of `apps/legion/src/gateway` and is not kept in sync.
- `LAYA_SERVICE_URL`, `LAYA_TOKEN` and `TYPESAFE_API_KEY` in `apps/legion/.env` are not read.


## Stronghold

Portcullis calls Stronghold's product routes. Legion connects to Stronghold's signed `/mcp` endpoint for short-term memory, long-term memory, and skills.

- **Storage**: Treasury, connection `stronghold` (`stronghold.db` in `.data/treasury/`). the `stronghold` connection is built in; Stronghold registers its own instance.
- **Keys**: `.data/stronghold/keys.json` is made on first start. It holds the key that encrypts saved calendar links and the web push key pair. Back the folder up. Without the file, saved links must be entered again and browsers must subscribe to push again.
- **Settings**: `docker/configs/stronghold/app.json` (the `calendar` block). The `calendar` block in Portcullis's config and `EMBER_VAPID_*` in its `.env` are no longer read.
- **Armory's Treasury registration**: Compose sets `DB_GATEWAY_INSTANCE=armory` and `DB_GATEWAY_CONNECTION=stronghold` for Armory, as the starting values, and Armory registers instance `armory` with that connection itself. Armory no longer has notes tools (Plan 22). A value saved on the Settings page of Armory Admin wins over them.
- Stronghold reads Legion's agent registry from `.data/legion/` (mounted read-only).
- **Token limits and prices**: `usage.six_hour_token_limit`, `usage.weekly_token_limit` and the `pricing` block are in `docker/configs/stronghold/app.json` (Stronghold keeps usage). A limit set in Portcullis's config is ignored.
- Stronghold calls Portcullis's `/internal` routes with signed service assertions (account standing, admin switches, email, Errors log). Its address comes from Treasury’s catalog.

Stronghold keeps long-term memory as plain Markdown on the `.data/stronghold` volume by default (`/data/brain` in the container). Include this folder and its `.originals` subfolders in backups. To move the folder, mount a writable volume, set `STRONGHOLD_BRAIN_ROOT` to its path and restart Stronghold. The live brain settings cap the bytes used by managed files and their revert copies in each account.

### Short-term memory rollout

The built-in Stronghold MCP connection needs no configuration. Restart Legion
to load the connection and deploy Legion and Stronghold from the same repo
version so Legion's `ask` tool accepts the chat ID Stronghold sends.

### Skills and recall rollout

Deploy Stronghold and Legion from the same repo version. Ember needs the `stronghold__tool_brain_*`, `stronghold__tool_skill_*` and `stronghold__tool_stack_*` allow globs. If the machine's agent overrides (the `agent_overrides` table of Legion's `settings.db`) replace `ember.json`, apply the same allow list and notes instructions to the override.

Armory no longer has a `skills` capability (Plan 22). Stronghold stores new skill files in `.skills/` inside each account's Brain folder, so include that folder in backups. Citadel no longer reads or purges the old Armory skill data. Agents can propose those skills again, and Plan 20f will support recreating them by hand.

### Global brain rollout

Deploy Portcullis and Stronghold together so Stronghold can resolve share recipients through Portcullis's signed internal username endpoint. Give `brain.global.write` to roles responsible for editing global content and reviewing shares. Startup grants it to the Administrator role.

Include `<brain root>/_global/` in the same backups as `<brain root>/accounts/`. Both belong on the brain volume. Include Treasury data in backups to preserve share and block records.

## Tool services

Citadel's `docker-compose.yml` builds Bard, Scribe and Lens and connects Stronghold to them by itself. Each tool writes a token file to its own volume, which Stronghold reads (`STRONGHOLD_*_URL`, `STRONGHOLD_*_TOKEN_FILE`). No address or token is typed. Before using read aloud, dictation or attachments, set each tool's admin password and download its model. Deploy compatible builds of Stronghold, Stronghold Admin and the three tools together: a tool release older than the shared token file leaves its built-in connection not ready.

Use the tools’ own first-run setup on compatible releases; see the [external release prerequisite](#migrating-existing-deployments). If Bard, Scribe or Lens ran as their own stacks on this machine, stop those first (same ports); the stack reuses their data volumes, so their tokens and settings remain. Stop an old Reader stack too: Lens replaces it and does not take over its data.

Press **Download** once on each tool's admin page (`http://<host>:29400/admin/`, `:29401`, `:29403`), or save a model connection there. An old Reader stack's data is not taken over.

1. To use another server, or a backup, save addresses and tokens in **Stronghold Admin → Tool services**. Saved addresses replace the built-in one completely. Treasury must be reachable to register them.
2. Connections saved before this change keep working. Use **Clear** on one to return to the built-in service. Use **Test** to check.
3. Confirm read aloud, live dictation, and attachments. The Portcullis reverse proxy must pass WebSocket upgrades and allow connections to stay open for at least 270 seconds. The Config issues page identifies missing configurations.

Armory's REST façade and dictation relay are gone (Plan 22). Its Connections page remains because extensions are still stored as connection records there. Citadel's speech, dictation, and attachment features use the new Stronghold configuration. Stronghold only streams Bard files whose origin it recorded, so clips created before cutover or through Bard's MCP tool return 404. Legion chooses MCP origins independently. Separate Scribe or Reader backing stores can make files uploaded to a REST backup unavailable to an agent using a different origin.

## 3. Server Manager

The Server Manager capability (chat id `server`) lists, starts, stops and restarts Docker containers and reads their
logs. It works through the host Docker socket, which `docker-compose.yml` mounts into `armory`
(`/var/run/docker.sock`).

Enable it on the Capabilities page of armory_admin, :

```json
"server": { "enabled": true }
```

You can also toggle it on the Capabilities page in armory_admin, but that toggle lives in the container and is lost when
armory is rebuilt, so set the repo file to keep it. The file is gitignored: set it on the box, or push it with deploy
option 2.

Tools: `tool_srv_listApps`, `tool_srv_startApp`, `tool_srv_stopApp`, `tool_srv_restartApp`, `tool_srv_readAppLogs`,
`tool_srv_getAppLogs`. Starting or restarting an app also starts a watcher that emails the person who started it when
the app crashes or logs errors. See `apps/armory/src/capabilities/server_manager/README.md`.

**Security**

- The Docker socket is root on the host. Anyone who can call the `tool_srv_*` tools can control every container.
- Server Manager lists every container on the host, not only Citadel's. On ZimaOS that includes your other apps.
- Keep each service's private `identity_*` volume private. Do not publish armory's port 29600.
- Keep `server` disabled where you do not need it.

**Checking it works.** With the stack up and `server` enabled, ask the assistant to list apps, or call
`tool_srv_listApps`. It should return the `citadel-*` containers as `running`. If it reports
`Could not reach Docker from this process`, the socket mount is missing; recreate armory with
`docker compose up -d armory`.

## 4. Troubleshooting

A service reports 'connection refused' to a peer: open Treasury Admin, Services; pin the address if the peer registered a wrong one.

| Symptom | Cause and fix |
|---|---|
| `401` or `403` between backends | Check service identity/trust mounts, clock synchronization and the caller's route policy. There is no legacy token fallback. |
| legion cannot reach Laya | LayaModel is not running, or its published port is not 29220. Run `docker compose ps` in `LayaModel`, then `docker compose exec legion python -c "import urllib.request as u; print(u.urlopen('http://host.docker.internal:29220/health').status)"`. Expect 200. |
| `.env` files seem to be missing | They are hidden dotfiles. Run `ls -la apps/armory`. |
| `scp` will not log in | Check `DEPLOY_HOST` and that the folder exists. Run `ssh <host>` by hand to test. |
| Legion: `no gateway is saved` or a gateway named in an agent is missing | Add it under Connections, Model gateways, with the same name the agent uses, and press Test. |
| A model gateway Test says the key was refused | The key is wrong or the entry still has a legacy environment reference. Paste it again on the entry and test. |
| UI loads on the box but not on another device | Overlay not used. Check `COMPOSE_FILE` in the root `.env`, or add `-f docker-compose.zima.yml`. |
| Overlay still binds `127.0.0.1` | Compose older than 2.24 ignores `!override`. Update Compose, or edit the `ports` lines in the main file. |
| Port already in use | Another app uses 26502 or 26501. Change the left side of the port mapping. |
| `permission denied` on the Docker socket | The container cannot read `/var/run/docker.sock`. Check its owner and mode on the host. |
| Capability toggle reverted after a rebuild | `.data/armory/settings.db` was deleted or is not mounted, so every capability started off. Check `docker-compose.yml` mounts `.data/armory`, then turn the capability on again. |
| Funnel page loads but big files stall or time out | Check `docker inspect tailscale --format "{{.RestartCount}}"`. The ZimaOS Tailscale app's entrypoint (`tailscaled ... & sleep 10; tailscale web --listen 0.0.0.0:5252`) can exit after 10 s and restart the container in a loop. Append `; wait` to that entrypoint line in `/var/lib/casaos/apps/tailscale/docker-compose.yml` and run `docker compose up -d` there. A CasaOS app update may overwrite it. |

## Runtime data and cache

Every service keeps its runtime data in `.data/<service>/` and files it can make again in `.cache/<service>/`, both in the Citadel folder (gitignored). Compose bind-mounts them into the containers; running a service directly uses the same folders. Set `CITADEL_DATA_DIR` and `CITADEL_CACHE_DIR` in the root `.env` to move them (a relative value is relative to the Citadel folder). Back up `.data/`; `.cache/` can be deleted. Service keys stay in the `identity_*` and `trust_*` Docker volumes, not in `.data/`.

## Repositories for the repo tools

Armory's repo tools (list, log, diff, search) read the git repositories in one folder, mounted read-only at `/workspace`. By default it is `.data/workspace`, which is empty. To use another folder, set `CITADEL_WORKSPACE_DIR` in the root `.env` and run `docker compose up -d --build armory legion`. Repositories are found up to three folders deep.

Choose what the folder holds:

| Folder | Result |
| --- | --- |
| Your real app folder | The tools show what the server runs, uncommitted changes included. If it holds Citadel, Armory can read every service's `.data/` (keys and databases) and `.env` files, and so could a fault in any of its file handling. |
| A folder of clean clones | Keys and databases stay out of Armory. The tools show no uncommitted changes, and you run `git pull` in each clone to update it. |

- The repo tools hide `.env` files, `secrets/` folders and key files, and search only tracked files. The mount itself hides nothing.
- Mount only repositories you trust. Armory can reach the host's Docker daemon, and a repository's own git configuration can make git run a program.
- The tools never fetch.
- A workspace folder saved on Armory's Settings page wins over the mount; keep it unset or `/workspace`.

## First-run setup and password recovery

On an empty Portcullis database, open Portcullis Admin. It shows the setup form instead of login. Obtain the latest code on the host:

```bash
docker compose logs portcullis
```

Paste the code into the form, then choose the administrator's username, email and password. Use a trusted connection to the admin site and keep the logs private. Restarting Portcullis before setup replaces the code; after setup no code is accepted. Health remains public, but login, registration, protected API routes and WebSockets stay closed until setup completes.

To recover the protected administrator, stop Portcullis, run the interactive reset against the same data volume, and start it again:

```bash
docker compose stop portcullis
docker compose run --rm --no-deps portcullis python -m src.run reset-password
docker compose start portcullis
```

Native: stop Portcullis and run `uv run python -m src.run reset-password` from `apps/portcullis`, with the same data configuration. The reset replaces the password hash, revokes that account's sessions, and does not create or delete accounts. If the database is empty, use first-run setup instead.

## Migrating existing deployments

1. **Back up before upgrading.** Stop writers and back up databases, data and named tool-service volumes. Keep protected copies of the current configuration and encryption keys separately. Do not run `docker compose down -v`. Keep the data paths unchanged.
2. **Keep the original encryption keys.** Before the first upgraded start, if Portcullis previously used `EMBER_SECRETS_KEY`, place that exact value in `ember-secrets.key` beside its database (default `.data/portcullis/ember-secrets.key`). If Legion used `LEGION_SECRET_KEY`, put the exact effective value in `.data/legion/secret.key`; if an older file is already present but the environment override took precedence, keep a separate backup of both and install the effective key before starting. If neither used an override, keep the existing files. Write only the value, restrict permissions to the service user, and do not replace either key with a random value. Do not run the native service and the container on the same data folder at once.
3. **Keep the existing administrator.** Its account, roles, current password hash and sessions remain in the database. `BOOTSTRAP_ADMIN_USERNAME`, `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` no longer create or update it. Sign in with the existing password or use `reset-password`. Do not remove the database to recover access.
4. **Re-enter credentials that only existed in the old configuration.** Do this before relying on the migrated features. Do not paste credentials into commands or tickets.

   | Old source | Where to save the value |
   |---|---|
   | Root or Armory `TAVILY_API_KEY`, `FIRECRAWL_API_KEY` (including `ARMORY__` forms) | Armory Admin → Settings → Web research and scraping |
   | `PDF_MERGER_SIGNING_KEY`, `MCP_MEDIA_SIGNING_KEY` | Armory Admin → Settings → PDF and video links. Restore the same values and restart Armory to keep old links valid. Without an explicit key, Armory uses a persistent generated one. |
   | SMTP password | Armory Admin → Email. Already saved settings are retained and the stored password is sealed. |
   | `.env.gateways`, `env:NAME`, or legacy provider credential references | Legion Admin → Connections → Model gateways. Edit the existing entry, paste the credential (not the reference), and test. An unmigrated reference is treated as missing. |
   | Legion MCP `bearer_env` | Legion Admin → MCP servers. Edit the entry, set the header name to `Authorization` and the value to `Bearer <token>`, save, then restart Legion. Existing literal headers are sealed on save. |
   | Treasury Postgres `${NAME}` DSN | Treasury Admin → Connections. Edit the existing connection, enter its full connection address, save, and restart Treasury. The old connection is unavailable until migrated; its name, registrations and data are retained. Replace any Firestore path placeholder with the actual mounted credential file path. |
   | Shared `TOOL_SERVICES_ADMIN_PASSWORD` | Removed from Citadel. Set each tool's password on its own admin page with the setup code from its log. Keep existing data volumes. |

5. **Confirm before cleanup.** Sign in; use each connection's Test action where available, verify SMTP and previously issued links, and confirm tool tokens still work. Then remove old secret entries yourself, including service-prefixed root duplicates and the retired `.env.gateways`. Root `.env` is optional Compose input and is no longer mounted into containers. Armory and Treasury use `settings.key` beside their settings database; back up those keys as well as both Armory link-signing key files. Plaintext may remain in old backups or SQLite free pages; protect old backups and rotate migrated external credentials when possible.

**External release prerequisite:** Bard, Scribe and Lens builds still requiring `SERVICE_ADMIN_PASSWORD` will refuse to start under this Compose file. Use releases with independent first-run setup before upgrading those containers. Citadel does not inject a legacy password or weaken their bind; the existing volumes are not changed by removing the variable. Provider-managed Application Default Credentials (for Legion Vertex and Treasury Firestore) are not Citadel password settings; prefer workload identity or a mounted credential file rather than secrets in `.env`.

## Liveness, readiness, and tool failures

`GET /health` is public and answers `{"status":"ok"}` while the process runs.
`GET /ready` requires a signed Citadel service assertion. Authorized calls return
HTTP 200 with dependency addresses and states (`configured`, `reachable`,
`unreachable`, `not_configured`) even during an outage.

| Code | Failure | Retryable |
|---|---|---|
| 1000 | `TOOL_INTERNAL` | No |
| 1001 | `DEP_NOT_CONFIGURED` | No |
| 1002 | `DEP_UNAVAILABLE` | Yes |
| 1003 | `DEP_TIMEOUT` | Yes |
| 1004 | `DEP_AUTH_REJECTED` | No |
| 1005 | `DEP_ERROR` | Maybe |

Citadel services start independently of their peers. Compose uses `depends_on` lists as start-order hints. Readiness reports are diagnostic and guarded actions continue to fail closed. Portcullis exposes an aggregate at `GET /api/admin/ready` for `settings.manage`; the admin screen is pending. Treasury discovers missing addresses through known Compose names and public health checks. Only Legion can reach the two gateways on `llm_net`.
