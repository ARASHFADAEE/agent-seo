from __future__ import annotations

import logging
import re
from typing import Literal
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from packages.core.config import Settings, get_settings
from packages.core.models import SearchResult

logger = logging.getLogger(__name__)


class SearchError(RuntimeError):
    pass


def _normalize_url(url: str) -> str:
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    return url


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return url


class SearXNGClient:
    def __init__(self, base_url: str, timeout: float = 20.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def healthy(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/")
                return response.status_code < 500
        except Exception:
            return False

    async def search(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int = 10,
    ) -> list[SearchResult]:
        language = "fa-IR" if lang == "fa" else "en-US"
        params = {
            "q": query,
            "format": "json",
            "language": language,
            "pageno": 1,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(f"{self.base_url}/search", params=params)
            response.raise_for_status()
            payload = response.json()

        results: list[SearchResult] = []
        for index, item in enumerate(payload.get("results", [])[:num], start=1):
            url = _normalize_url(item.get("url") or "")
            if not url:
                continue
            results.append(
                SearchResult(
                    title=item.get("title") or url,
                    url=url,
                    snippet=item.get("content") or "",
                    rank=index,
                    lang=lang,
                    source="searxng",
                )
            )
        return results


class DuckDuckGoClient:
    """Lightweight HTML scrape fallback. No API key required."""

    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout

    async def search(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int = 10,
    ) -> list[SearchResult]:
        # kl region hint helps language bias without paid APIs
        region = "ir-fa" if lang == "fa" else "us-en"
        params = {"q": query, "kl": region}
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
        }
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            response = await client.get("https://html.duckduckgo.com/html/", params=params, headers=headers)
            response.raise_for_status()
            html = response.text

        # Parse result anchors without requiring BS4 here to keep fallback robust
        pattern = re.compile(
            r'class="result__a"[^>]*href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
            re.IGNORECASE | re.DOTALL,
        )
        snippet_pattern = re.compile(
            r'class="result__snippet"[^>]*>(?P<snippet>.*?)</(?:a|td|div)>',
            re.IGNORECASE | re.DOTALL,
        )
        snippets = [
            re.sub(r"<[^>]+>", " ", m.group("snippet")).strip()
            for m in snippet_pattern.finditer(html)
        ]

        results: list[SearchResult] = []
        for index, match in enumerate(pattern.finditer(html), start=1):
            if index > num:
                break
            href = match.group("href")
            title = re.sub(r"<[^>]+>", " ", match.group("title")).strip()
            url = self._unwrap_ddg_url(href)
            if not url:
                continue
            results.append(
                SearchResult(
                    title=title or url,
                    url=url,
                    snippet=snippets[index - 1] if index - 1 < len(snippets) else "",
                    rank=index,
                    lang=lang,
                    source="duckduckgo",
                )
            )
        return results

    @staticmethod
    def _unwrap_ddg_url(href: str) -> str:
        href = unquote(href)
        if "uddg=" in href:
            qs = parse_qs(urlparse(href).query)
            values = qs.get("uddg") or []
            if values:
                return _normalize_url(values[0])
        if href.startswith("http"):
            return _normalize_url(href)
        return ""


def select_top_results(
    results: list[SearchResult],
    lang: Literal["fa", "en"],
    limit: int = 5,
) -> list[SearchResult]:
    selected: list[SearchResult] = []
    seen_domains: set[str] = set()
    for item in results:
        if item.lang != lang:
            continue
        domain = _domain(item.url)
        if not domain or domain in seen_domains:
            continue
        seen_domains.add(domain)
        selected.append(
            SearchResult(
                title=item.title,
                url=item.url,
                snippet=item.snippet,
                rank=len(selected) + 1,
                lang=lang,
                source=item.source,
            )
        )
        if len(selected) >= limit:
            break
    return selected


class GoogleCSEClient:
    def __init__(self, api_key: str, cx: str, timeout: float = 20.0) -> None:
        self.api_key = api_key
        self.cx = cx
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.cx)

    async def search(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int = 10,
    ) -> list[SearchResult]:
        # Google CSE returns max 10 results per request
        params = {
            "key": self.api_key,
            "cx": self.cx,
            "q": query,
            "num": min(max(num, 1), 10),
            "lr": "lang_fa" if lang == "fa" else "lang_en",
            "hl": "fa" if lang == "fa" else "en",
        }
        transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0")
        async with httpx.AsyncClient(timeout=self.timeout, transport=transport) as client:
            response = await client.get(
                "https://www.googleapis.com/customsearch/v1",
                params=params,
            )
            response.raise_for_status()
            payload = response.json()

        results: list[SearchResult] = []
        for index, item in enumerate(payload.get("items", [])[:num], start=1):
            url = _normalize_url(item.get("link") or "")
            if not url:
                continue
            results.append(
                SearchResult(
                    title=item.get("title") or url,
                    url=url,
                    snippet=item.get("snippet") or "",
                    rank=index,
                    lang=lang,
                    source="google_cse",
                )
            )
        return results


class SearchService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.searxng = SearXNGClient(self.settings.searxng_base_url)
        self.duckduckgo = DuckDuckGoClient()
        self.google_cse = GoogleCSEClient(
            api_key=self.settings.google_cse_api_key,
            cx=self.settings.google_cse_cx,
        )

    async def search_web(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int | None = None,
    ) -> list[SearchResult]:
        count = num or self.settings.search_results_per_lang
        provider = self.settings.search_provider

        if provider in ("auto", "google_cse") and self.google_cse.configured:
            try:
                results = await self.google_cse.search(query, lang=lang, num=count)
                if results:
                    return results
                logger.warning("Google CSE returned empty results; falling back")
            except Exception as exc:
                if provider == "google_cse":
                    raise SearchError(f"Google CSE search failed: {exc}") from exc
                logger.warning("Google CSE failed (%s); falling back", exc)

        if provider in ("auto", "searxng"):
            if await self.searxng.healthy():
                try:
                    results = await self.searxng.search(query, lang=lang, num=count)
                    if results:
                        return results
                    logger.warning("SearXNG returned empty results; falling back")
                except Exception as exc:
                    if provider == "searxng":
                        raise SearchError(f"SearXNG search failed: {exc}") from exc
                    logger.warning("SearXNG failed (%s); falling back to DuckDuckGo", exc)
            elif provider == "searxng":
                raise SearchError("SearXNG is not reachable")

        try:
            return await self.duckduckgo.search(query, lang=lang, num=count)
        except Exception as exc:
            raise SearchError(f"DuckDuckGo fallback failed: {exc}") from exc
