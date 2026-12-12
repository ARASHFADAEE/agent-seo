# Runbook

## Prerequisites

- Python 3.10+
- Node.js 18+ (for UI)
- Optional: Docker (for Playwright API + SearXNG). Without Docker/Playwright the app falls back to DuckDuckGo HTML / RSS.

## Setup

```bash
cd /Users/arash/Documents/agent-seo
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .
crawl4ai-setup || true
cp .env.example .env
```

## Start SearXNG (optional but preferred)

```bash
docker compose up -d searxng
curl -s "http://127.0.0.1:8080/search?q=test&format=json" | head
```

## Start API

```bash
source .venv/bin/activate
uvicorn apps.api.main:app --reload --host 127.0.0.1 --port 8000
```

## Start UI

```bash
cd apps/web
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

## CLI

```bash
source .venv/bin/activate
python -m apps.api.cli research "هزینه باز سازی خانه" --keyword-en "The cost of rebuilding the house"
```

## MCP server (stdio)

```bash
python -m packages.mcp_server.server
```

## Smoke checks

1. `GET /health` returns ok (`playwright_import_ok: true` on VPS)
2. `python -m scripts.test_playwright_search "آوسبیلدونگ پرستاری آلمان"` returns web results
3. Start a run from UI and watch nodes animate
4. Confirm `data/runs/<run_id>/result.json` exists
5. Confirm SQLite row in `data/agent_seo.db`

VPS full deploy: see `docs/VPS_DEPLOY.md`.
