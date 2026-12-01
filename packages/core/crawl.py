from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import httpx

from packages.core.config import Settings, get_settings
from packages.core.extract import article_from_search_fallback, extract_article_structure
from packages.core.models import Article, SearchResult

logger = logging.getLogger(__name__)


@dataclass
class CrawlRawResult:
    url: str
    html: str
    success: bool
    error: str | None = None
    provider: str = "http"
    requested_url: str | None = None

    @property
    def key(self) -> str:
        return self.requested_url or self.url


class HttpCrawler:
    def __init__(self, timeout: float = 45.0) -> None:
        self.timeout = timeout

    async def crawl(self, url: str) -> CrawlRawResult:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
            "Cache-Control": "no-cache",
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
                headers=headers,
            ) as client:
                response = await client.get(url)
                response.raise_for_status()
                content_type = response.headers.get("content-type", "")
                if "html" not in content_type.lower() and not response.text.lstrip().startswith("<"):
                    return CrawlRawResult(
                        url=url,
                        html="",
                        success=False,
                        error=f"Unsupported content-type: {content_type}",
                        provider="http",
                        requested_url=url,
                    )
                return CrawlRawResult(
                    url=str(response.url),
                    html=response.text,
                    success=True,
                    provider="http",
                    requested_url=url,
                )
        except Exception as exc:
            return CrawlRawResult(
                url=url,
                html="",
                success=False,
                error=str(exc),
                provider="http",
                requested_url=url,
            )


class Crawl4AICrawler:
    def __init__(self, timeout: float = 45.0) -> None:
        self.timeout = timeout
        self._available: bool | None = None

    async def available(self) -> bool:
        if self._available is not None:
            return self._available
        try:
            import crawl4ai  # noqa: F401

            self._available = True
        except Exception:
            self._available = False
        return self._available

    async def crawl(self, url: str) -> CrawlRawResult:
        try:
            from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig
        except Exception as exc:
            return CrawlRawResult(
                url=url,
                html="",
                success=False,
                error=f"crawl4ai unavailable: {exc}",
                provider="crawl4ai",
                requested_url=url,
            )

        browser_config = BrowserConfig(headless=True, verbose=False)
        run_config = CrawlerRunConfig(
            page_timeout=int(self.timeout * 1000),
            wait_until="domcontentloaded",
        )
        try:
            async with AsyncWebCrawler(config=browser_config) as crawler:
                result = await crawler.arun(url=url, config=run_config)
            html = getattr(result, "html", None) or getattr(result, "cleaned_html", None) or ""
            success = bool(getattr(result, "success", True) and html)
            error = None if success else (getattr(result, "error_message", None) or "empty html")
            return CrawlRawResult(
                url=url,
                html=html or "",
                success=success,
                error=error,
                provider="crawl4ai",
                requested_url=url,
            )
        except Exception as exc:
            return CrawlRawResult(
                url=url,
                html="",
                success=False,
                error=str(exc),
                provider="crawl4ai",
                requested_url=url,
            )


class CrawlService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.http = HttpCrawler(timeout=self.settings.crawl_timeout_seconds)
        self.crawl4ai = Crawl4AICrawler(timeout=self.settings.crawl_timeout_seconds)

    async def crawl_url(self, url: str) -> CrawlRawResult:
        provider = self.settings.crawl_provider
        if provider in ("auto", "crawl4ai") and await self.crawl4ai.available():
            result = await self.crawl4ai.crawl(url)
            if result.success or provider == "crawl4ai":
                return result
            logger.warning("Crawl4AI failed for %s (%s); falling back to HTTP", url, result.error)
        return await self.http.crawl(url)

    async def crawl_pages(self, urls: list[str]) -> list[CrawlRawResult]:
        semaphore = asyncio.Semaphore(self.settings.crawl_concurrency)

        async def _one(url: str) -> CrawlRawResult:
            async with semaphore:
                return await self.crawl_url(url)

        return list(await asyncio.gather(*[_one(url) for url in urls]))

    async def crawl_and_extract(self, selected: list[SearchResult]) -> tuple[list[Article], list[dict]]:
        urls = [item.url for item in selected]
        raw_results = await self.crawl_pages(urls)
        by_url = {item.key: item for item in raw_results}

        articles: list[Article] = []
        errors: list[dict] = []
        for item in selected:
            raw = by_url.get(item.url)
            if raw and raw.success and raw.html:
                article = extract_article_structure(
                    raw.html,
                    url=raw.url or item.url,
                    lang=item.lang,
                    rank=item.rank,
                    source_title=item.title,
                    source_snippet=item.snippet,
                )
                articles.append(article)
            else:
                errors.append(
                    {
                        "stage": "crawl",
                        "url": item.url,
                        "message": (raw.error if raw else "missing crawl result") or "crawl failed",
                    }
                )
                articles.append(article_from_search_fallback(item))
        return articles, errors
