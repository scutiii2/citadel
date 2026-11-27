# Web engine fallback

**Goal:** one web tool set in Armory that tries Tavily, hosted Firecrawl, Firecrawl Local and Scrapy in that order.

## Tools

All live in capability `web` (`apps/armory/src/capabilities/web_research`). Capability `scrape` and its `tool_scrape_*` tools and `/scrape` commands are removed.

| Tool | Command | Engines, in order | Approval |
|---|---|---|---|
| `tool_web_search` | `/web search` | Tavily, Firecrawl | read-only |
| `tool_web_readPage` | `/web read` | Tavily, Firecrawl, Firecrawl Local, Scrapy | read-only |
| `tool_web_map` | `/web map` | same four | asks |
| `tool_web_crawl` | `/web crawl` | same four | asks |

Parameters keep today's names and limits: map `limit` 1 to 500 (default 100), crawl `limit` 1 to 25 (default 10), search `max_results` 1 to 10, search `topic` `general` or `news`. Page text stays capped (24 KB, crawl 48 KB) and fenced by `services/untrusted.py`. Each result `message` names the engine that answered.

## Code layout

```
web_research/
  domain.py          checks input, runs the chain, shapes results
  chain.py           tries engines in order, decides next or stop
  engines/base.py    Engine: name, configured(), and the operations it supports
  engines/tavily.py
  engines/firecrawl.py   one class, used for hosted and local with different address and token
  engines/scrapy.py      starts the worker and reads its answer
  engines/scrapy_worker.py
```

An engine returns plain data (page, links, hits) and raises `EngineError` with a failure code. It does no fencing and no capping.

## Chain rules

- An engine that is not configured is skipped.
- The next engine runs after: unreachable, timeout, 401, 403, 402, 429, 432, 433, any 5xx, any other engine error, an unreadable reply, or an empty answer.
- The chain stops when the page itself answers 404 or 410. The result is empty and its `message` says so. Tavily does not report the page status, so a missing page that fails on Tavily moves on to Firecrawl.
- Invalid input stops before any engine.
- When every engine answers empty, the result is a normal empty result. When at least one failed and none answered, the tool raises one numbered failure: dependency `web`, code of the first engine that was tried. The text stays the exact one-line numbered form that Legion parses. Each engine's reason goes to the server log. This replaces "each reason in the error" from the chat design.
- When no engine is configured (possible for search only), the failure is `1001 DEP_NOT_CONFIGURED`.
- Time limits: 30 s per engine for search, read and map, 60 s for a crawl. For every tool, no new engine starts after 90 s and none runs past 110 s, inside Legion's 120 s tool call limit. Once an engine returns any crawled page, the chain ends there.
- Order is fixed in code.

## Address check

Before any engine, `readPage`, `map` and `crawl` refuse a URL that is not `http` or `https`, holds a login, uses a port other than 80 or 443, does not resolve, or resolves to a non-public address. The refusal is a `ValueError` with a plain message. Internal addresses therefore never reach an outside service.

`is_public_ip` moves from the media downloader to `src/services/public_address.py`. Both capabilities import it from there.

## Engines

**Tavily:** `/search`, `/extract`, `/map`, `/crawl`. Map and crawl send `allow_external: false`, `limit`, and `timeout`. Crawl sends `format: markdown`.

**Firecrawl (hosted):** `https://api.firecrawl.dev`, `/v2/search` with `sources: ["web"]` (plus `tbs: "qdr:w"` for `news`), `/v2/scrape`, `/v2/map`, `/v2/crawl`. Configured when the key is set.

**Firecrawl Local:** the same client without search. Configured when its address is set. Sends the token as Bearer.

**Scrapy:** always configured. One subprocess per call, input and output as JSON on stdin and stdout, killed at the time limit. The worker:

- replaces `socket.getaddrinfo` with a public-address and port check before it imports Scrapy or Twisted;
- sets `DNS_RESOLVER` to `scrapy.resolver.CachingHostnameResolver`, because the default resolver does not use `getaddrinfo`;
- also checks every request URL in a downloader middleware, so redirects and literal IP addresses are covered;
- ignores proxy environment variables, obeys `robots.txt`, stays on the start host;
- limits response size to 5 MB, crawl pages to the caller's `limit` (at most 25) and depth to 3;
- turns HTML into Markdown with `markdownify`, without script, style, nav and footer elements;
- builds a map from the links of the start page and of pages one level below it.

It does not run JavaScript. New dependencies: `scrapy`, `markdownify`.

## Settings

| Setting | Env | State |
|---|---|---|
| Tavily API key | `TAVILY_API_KEY` | kept |
| Firecrawl API key | `FIRECRAWL_API_KEY` | kept, hosted only |
| Firecrawl Local address | `FIRECRAWL_LOCAL_URL` | new |
| Firecrawl Local token | `FIRECRAWL_LOCAL_TOKEN` | new, secret |
| Firecrawl address | `FIRECRAWL_API_URL` | removed |

A stored value of the removed setting is ignored by the existing code.

## Outside Armory

- `apps/legion/agents/researcher.json`: allow `tool_web_*` in place of the three current entries; rewrite the tool part of `instructions`.
- `skill_reflection.py`: remove the stale `tool_firecrawl_` prefix. `tool_web_` already covers the new tools.
- `AI/ModelEngines/FirecrawlService` is renamed to `FirecrawlLocalService` (folder, README, `run.bat`, container name `firecrawl-local`). A copy already deployed under the old name is not moved.
- Docs: capability README and `help.json`, `capabilities/README.md`, `.env.example`, Armory settings doc.

## Tests

New, in `apps/armory/tests/test_web_research.py`: chain order, skip, next-on-error, stop on 404, all-failed code, address refusal, and a Scrapy worker refusal of a literal private address, of a host that resolves to one, and of a redirect to one. `test_firecrawl.py` merges into it.

Updated: `test_environment_settings.py`, `test_read_only_declarations.py`, `test_tool_failures.py`, `test_tool_read_only_hints.py`, `test_tool_display_labels.py`, `test_tool_keywords.py`, and the media downloader policy test that covers `is_public_ip`.

```
cd apps/armory && uv run pytest -q tests/test_web_research.py tests/test_environment_settings.py tests/test_read_only_declarations.py tests/test_tool_failures.py tests/test_tool_read_only_hints.py tests/test_tool_display_labels.py tests/test_tool_keywords.py tests/media_downloader
cd apps/legion && uv run pytest -q tests/test_skill_reflection.py tests/test_tool_filter.py tests/test_agent_files.py
```

## Not in scope

Engine order settings, JavaScript rendering in Scrapy, the Firecrawl Local image build, and live calls against paid APIs.
