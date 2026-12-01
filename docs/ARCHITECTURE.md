# Architecture — Keyword MCP Agent

## Goal

Phase 1 turns a keyword into structured SERP research artifacts:

1. Search FA + EN results
2. Select top 5 unique domains per language
3. Crawl pages locally
4. Extract `title`, `description`, `h1..h6`
5. Persist SQLite + JSON
6. Stream live workflow events to a n8n-like UI

## Layer boundaries

| Layer | Responsibility |
| --- | --- |
| `apps/web` | Workflow canvas, logs, start form |
| `apps/api` | HTTP + SSE + CLI entrypoints |
| `packages/orchestrator` | Deterministic workflow, node events |
| `packages/mcp_server` | Thin MCP tool adapters |
| `packages/core` | Models, search/crawl/extract/storage |

**Rule:** MCP exposes capabilities. Orchestrator owns sequencing. Core owns business logic.

## Free / self-hosted stack

- **Search:** SearXNG (preferred) with DuckDuckGo HTML fallback
- **Crawl:** Crawl4AI local library, with HTTP+BeautifulSoup fallback
- **Storage:** SQLite metadata + JSON run files
- **LLM:** optional later (Ollama). Not required for phase 1

## Runtime flow

```text
UI/CLI → POST /runs
       → Orchestrator emits node.* events over SSE
       → search_fa / search_en
       → select
       → crawl (concurrency capped)
       → extract
       → store
       → run.completed
```

## Event contract

- `run.created`
- `node.started` / `node.progress` / `node.succeeded` / `node.failed`
- `edge.activated`
- `log.append`
- `run.completed` / `run.failed`

## Extensibility

Future modules (Reddit, writers, CRX engine) plug in as additional MCP tools + workflow nodes without rewriting storage or UI event plumbing.
