from __future__ import annotations

from typing import Any, Literal

from packages.core.crawl import CrawlService
from packages.core.extract import extract_article_structure
from packages.core.models import ResearchRun, SearchResult
from packages.core.search import SearchService, select_top_results
from packages.core.storage import RunStorage
from packages.core.translate import TranslateService


class ToolService:
    """Shared implementations used by MCP tools and the orchestrator."""

    def __init__(self) -> None:
        self.search = SearchService()
        self.crawl = CrawlService()
        self.storage = RunStorage()
        self.translator = TranslateService()

    async def search_web(self, query: str, lang: Literal["fa", "en"], num: int = 10) -> list[dict[str, Any]]:
        results = await self.search.search_web(query=query, lang=lang, num=num)
        return [item.model_dump(mode="json") for item in results]

    async def translate_text(
        self,
        text: str,
        source: str = "fa",
        target: str = "en",
    ) -> dict[str, Any]:
        return await self.translator.translate(text, source=source, target=target)

    def select_top_results(
        self,
        results: list[dict[str, Any]],
        lang: Literal["fa", "en"],
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        parsed = [SearchResult.model_validate(item) for item in results]
        selected = select_top_results(parsed, lang=lang, limit=limit)
        return [item.model_dump(mode="json") for item in selected]

    async def crawl_pages(self, urls: list[str]) -> list[dict[str, Any]]:
        raw = await self.crawl.crawl_pages(urls)
        return [
            {
                "url": item.url,
                "success": item.success,
                "error": item.error,
                "provider": item.provider,
                "html": item.html if item.success else "",
                "html_length": len(item.html or ""),
            }
            for item in raw
        ]

    def extract_article_structure(
        self,
        html: str,
        url: str,
        lang: Literal["fa", "en"],
        rank: int,
        source_title: str = "",
        source_snippet: str = "",
    ) -> dict[str, Any]:
        article = extract_article_structure(
            html,
            url=url,
            lang=lang,
            rank=rank,
            source_title=source_title,
            source_snippet=source_snippet,
        )
        return article.model_dump(mode="json")

    def store_run(self, payload: dict[str, Any]) -> dict[str, Any]:
        run = ResearchRun.model_validate(payload)
        saved = self.storage.save_run(run)
        return saved.model_dump(mode="json")

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        run = self.storage.get_run(run_id)
        return run.model_dump(mode="json") if run else None
