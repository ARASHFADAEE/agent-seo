# Phase 1 Scope

## In scope

- Keyword → FA/EN SERP collection
- Top 5 results per language (deduped by domain)
- Local crawl + heading structure extraction
- SQLite + JSON persistence
- Custom MCP tools
- Deterministic orchestrator with SSE events
- Live workflow UI inspired by n8n
- CLI research command

## Out of scope

- Reddit enrichment
- Paid search APIs
- Crawl4AI Cloud
- Content generation / SEO writer
- Multi-user auth
- Mandatory LLM orchestration

## Data contracts

### Article

```json
{
  "url": "https://example.com/post",
  "lang": "fa",
  "rank": 1,
  "title": "...",
  "description": "...",
  "headings": {
    "h1": ["..."],
    "h2": ["..."],
    "h3": [],
    "h4": [],
    "h5": [],
    "h6": []
  },
  "crawled_at": "2026-12-01T08:00:00+00:00"
}
```

### Run

```json
{
  "run_id": "uuid",
  "keyword": "هزینه باز سازی خانه",
  "keyword_en": "The cost of rebuilding the house",
  "status": "completed",
  "articles": {"fa": [], "en": []},
  "errors": []
}
```

## Workflow nodes

`input → analyze → search_fa → search_en → select → crawl → extract → store → done`

## Demo presets

- FA: `هزینه باز سازی خانه`
- EN: `The cost of rebuilding the house`
