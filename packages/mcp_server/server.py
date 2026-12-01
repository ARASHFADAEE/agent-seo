from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver import MCPServer

from packages.mcp_server.tools import ToolService

mcp = MCPServer("agent-seo-custom-mcp")
tools = ToolService()


@mcp.tool()
async def search_web(query: str, lang: str = "en", num: int = 10) -> str:
    """Search the web for a query in fa or en and return ranked results JSON."""
    if lang not in {"fa", "en"}:
        raise ValueError("lang must be 'fa' or 'en'")
    results = await tools.search_web(query=query, lang=lang, num=num)  # type: ignore[arg-type]
    return json.dumps(results, ensure_ascii=False)


@mcp.tool()
async def translate_text(text: str, source: str = "fa", target: str = "en") -> str:
    """Translate text with One-API Microsoft Translate."""
    result = await tools.translate_text(text=text, source=source, target=target)
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def select_top_results(results_json: str, lang: str = "en", limit: int = 5) -> str:
    """Deduplicate by domain and keep top N results for a language."""
    if lang not in {"fa", "en"}:
        raise ValueError("lang must be 'fa' or 'en'")
    payload = json.loads(results_json)
    selected = tools.select_top_results(payload, lang=lang, limit=limit)  # type: ignore[arg-type]
    return json.dumps(selected, ensure_ascii=False)


@mcp.tool()
async def crawl_pages(urls_json: str) -> str:
    """Crawl a JSON list of URLs and return HTML/success metadata."""
    urls = json.loads(urls_json)
    if not isinstance(urls, list):
        raise ValueError("urls_json must be a JSON array of URLs")
    results = await tools.crawl_pages([str(url) for url in urls])
    # Avoid dumping huge HTML into MCP responses by default
    slim: list[dict[str, Any]] = []
    for item in results:
        slim.append(
            {
                "url": item["url"],
                "success": item["success"],
                "error": item["error"],
                "provider": item["provider"],
                "html_length": item["html_length"],
                "html_preview": (item.get("html") or "")[:2000],
            }
        )
    return json.dumps(slim, ensure_ascii=False)


@mcp.tool()
def extract_article_structure(
    html: str,
    url: str,
    lang: str = "en",
    rank: int = 1,
    source_title: str = "",
    source_snippet: str = "",
) -> str:
    """Extract title, description and h1-h6 structure from HTML."""
    if lang not in {"fa", "en"}:
        raise ValueError("lang must be 'fa' or 'en'")
    article = tools.extract_article_structure(
        html=html,
        url=url,
        lang=lang,  # type: ignore[arg-type]
        rank=rank,
        source_title=source_title,
        source_snippet=source_snippet,
    )
    return json.dumps(article, ensure_ascii=False)


@mcp.tool()
def store_run(payload_json: str) -> str:
    """Persist a research run payload to SQLite + JSON files."""
    payload = json.loads(payload_json)
    saved = tools.store_run(payload)
    return json.dumps(saved, ensure_ascii=False)


@mcp.tool()
def get_run(run_id: str) -> str:
    """Fetch a previously stored research run by id."""
    run = tools.get_run(run_id)
    if not run:
        return json.dumps({"error": "not_found", "run_id": run_id})
    return json.dumps(run, ensure_ascii=False)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
