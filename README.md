# Agent SEO — Phase 1

سیستم رایگان و self-hosted برای تحقیق کلمه کلیدی:

- Orchestrator قطعی با eventهای زنده (شبیه n8n)
- Custom MCP Server
- جستجو با DuckDuckGo (پیش‌فرض) یا SearXNG
- کرال محلی با HTTP / Crawl4AI
- ذخیره SQLite + JSON
- UI ورکفلو React Flow

## Setup

```bash
cd /Users/arash/Documents/agent-seo
/opt/homebrew/opt/python@3.12/bin/python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

`.env` فعلی برای اجرای بدون Docker روی `SEARCH_PROVIDER=duckduckgo` و `CRAWL_PROVIDER=http` تنظیم شده است.

## Run API

```bash
source .venv/bin/activate
uvicorn apps.api.main:app --reload --host 127.0.0.1 --port 8000
```

## Run UI

```bash
cd apps/web
npm install
npm run dev
```

باز کردن: [http://127.0.0.1:5173](http://127.0.0.1:5173)

## CLI

```bash
source .venv/bin/activate
python -m apps.api.cli research "هزینه باز سازی خانه" --keyword-en "The cost of rebuilding the house"
```

## MCP

```bash
python -m packages.mcp_server.server
```

## Docs

- `docs/ARCHITECTURE.md`
- `docs/PHASE1.md`
- `docs/RUNBOOK.md`

## VPS — Google SERP با Playwright (پیشنهادی)

جستجوی **گوگل وب** روی VPS با Chromium:

```bash
cp .env.example .env
# SEARCH_PROVIDER=playwright
# PLAYWRIGHT_ENGINE=google
docker compose up -d --build
curl -s http://127.0.0.1:8000/health
```

جزئیات + حل captcha: [`docs/VPS_DEPLOY.md`](docs/VPS_DEPLOY.md)

تست مستقیم:

```bash
pip install playwright==1.66.0 && playwright install chromium
python -m scripts.test_playwright_search "آوسبیلدونگ پرستاری آلمان"
```

## Optional SearXNG

اگر فقط SearXNG می‌خواهی:

```bash
docker compose up -d searxng
```

سپس در `.env`:

```env
SEARCH_PROVIDER=auto
```
