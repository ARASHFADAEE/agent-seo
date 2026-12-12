from __future__ import annotations

import logging
import re
from typing import Literal
from urllib.parse import parse_qs, unquote, urlparse
from xml.etree import ElementTree as ET

import httpx

from packages.core.config import Settings, get_settings
from packages.core.models import SearchResult
from packages.core.playwright_search import PlaywrightSearchClient

logger = logging.getLogger(__name__)

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,fa;q=0.8",
}


class SearchError(RuntimeError):
    pass


def _normalize_url(url: str) -> str:
    url = (url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    return url


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return url


def _ipv4_client(timeout: float, headers: dict[str, str] | None = None) -> httpx.AsyncClient:
    # Force IPv4 — Vercel/Lambda IPv6 often breaks outbound search/translate calls.
    transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0")
    return httpx.AsyncClient(
        timeout=timeout,
        transport=transport,
        follow_redirects=True,
        headers=headers or _BROWSER_HEADERS,
    )


def _unwrap_ddg_url(href: str) -> str:
    href = unquote(href or "")
    if href.startswith("//"):
        href = "https:" + href
    if "uddg=" in href:
        qs = parse_qs(urlparse(href).query)
        values = qs.get("uddg") or []
        if values:
            return _normalize_url(values[0])
    if href.startswith("http"):
        return _normalize_url(href)
    return ""


def _strip_tags(value: str) -> str:
    return re.sub(r"<[^>]+>", " ", value or "").strip()


def _unwrap_bing_news_url(link: str) -> str:
    link = (link or "").strip()
    if "bing.com/news/apiclick" in link or "url=" in link:
        qs = parse_qs(urlparse(link).query)
        values = qs.get("url") or []
        if values:
            return _normalize_url(unquote(values[0]))
    return _normalize_url(link)


class SearXNGClient:
    def __init__(self, base_url: str, timeout: float = 20.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def healthy(self) -> bool:
        try:
            async with _ipv4_client(5.0) as client:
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
        async with _ipv4_client(self.timeout) as client:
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
    """HTML scrape fallback that works when DDG is not challenging the IP."""

    def __init__(self, timeout: float = 25.0) -> None:
        self.timeout = timeout

    async def search(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int = 10,
    ) -> list[SearchResult]:
        region = "ir-fa" if lang == "fa" else "us-en"
        attempts = (
            self._search_html_post,
            self._search_lite,
            self._search_html_get,
        )
        last_error: Exception | None = None
        for attempt in attempts:
            try:
                results = await attempt(query, lang=lang, region=region, num=num)
                if results:
                    return results
                logger.warning("DuckDuckGo %s returned 0 results for %r", attempt.__name__, query)
            except Exception as exc:
                last_error = exc
                logger.warning("DuckDuckGo %s failed: %s", attempt.__name__, exc)

        if last_error:
            raise SearchError(f"DuckDuckGo fallback failed: {last_error}") from last_error
        return []

    async def _search_html_post(
        self,
        query: str,
        *,
        lang: Literal["fa", "en"],
        region: str,
        num: int,
    ) -> list[SearchResult]:
        async with _ipv4_client(self.timeout) as client:
            response = await client.post(
                "https://html.duckduckgo.com/html/",
                data={"q": query, "kl": region, "b": ""},
            )
            response.raise_for_status()
            return self._parse_html_results(response.text, lang=lang, num=num, source="duckduckgo")

    async def _search_html_get(
        self,
        query: str,
        *,
        lang: Literal["fa", "en"],
        region: str,
        num: int,
    ) -> list[SearchResult]:
        async with _ipv4_client(self.timeout) as client:
            response = await client.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query, "kl": region},
            )
            response.raise_for_status()
            return self._parse_html_results(response.text, lang=lang, num=num, source="duckduckgo")

    async def _search_lite(
        self,
        query: str,
        *,
        lang: Literal["fa", "en"],
        region: str,
        num: int,
    ) -> list[SearchResult]:
        async with _ipv4_client(self.timeout) as client:
            response = await client.get(
                "https://lite.duckduckgo.com/lite/",
                params={"q": query, "kl": region},
            )
            response.raise_for_status()
            html = response.text

        link_pattern = re.compile(
            r'<a[^>]*class="[^"]*result-link[^"]*"[^>]*href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>'
            r'|<a[^>]*href="(?P<href2>[^"]+)"[^>]*class="[^"]*result-link[^"]*"[^>]*>(?P<title2>.*?)</a>',
            re.IGNORECASE | re.DOTALL,
        )
        snippet_pattern = re.compile(
            r'class="[^"]*result-snippet[^"]*"[^>]*>(?P<snippet>.*?)</(?:td|div|span|a)>',
            re.IGNORECASE | re.DOTALL,
        )
        snippets = [_strip_tags(m.group("snippet")) for m in snippet_pattern.finditer(html)]

        results: list[SearchResult] = []
        for index, match in enumerate(link_pattern.finditer(html), start=1):
            if index > num:
                break
            href = match.group("href") or match.group("href2") or ""
            title = _strip_tags(match.group("title") or match.group("title2") or "")
            url = _unwrap_ddg_url(href)
            if not url or "duckduckgo.com" in url:
                continue
            results.append(
                SearchResult(
                    title=title or url,
                    url=url,
                    snippet=snippets[index - 1] if index - 1 < len(snippets) else "",
                    rank=index,
                    lang=lang,
                    source="duckduckgo_lite",
                )
            )
        return results

    @staticmethod
    def _parse_html_results(
        html: str,
        *,
        lang: Literal["fa", "en"],
        num: int,
        source: str,
    ) -> list[SearchResult]:
        if "anomaly-modal" in html or "Unfortunately, bots use DuckDuckGo too" in html:
            logger.warning("DuckDuckGo bot challenge page detected")
            return []

        pattern = re.compile(
            r'class="result__a"[^>]*href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>'
            r'|href="(?P<href2>[^"]+)"[^>]*class="[^"]*result__a[^"]*"[^>]*>(?P<title2>.*?)</a>',
            re.IGNORECASE | re.DOTALL,
        )
        snippet_pattern = re.compile(
            r'class="result__snippet"[^>]*>(?P<snippet>.*?)</(?:a|td|div)>',
            re.IGNORECASE | re.DOTALL,
        )
        snippets = [_strip_tags(m.group("snippet")) for m in snippet_pattern.finditer(html)]

        results: list[SearchResult] = []
        for index, match in enumerate(pattern.finditer(html), start=1):
            if index > num:
                break
            href = match.group("href") or match.group("href2") or ""
            title = _strip_tags(match.group("title") or match.group("title2") or "")
            url = _unwrap_ddg_url(href)
            if not url or "duckduckgo.com" in url:
                continue
            results.append(
                SearchResult(
                    title=title or url,
                    url=url,
                    snippet=snippets[index - 1] if index - 1 < len(snippets) else "",
                    rank=index,
                    lang=lang,
                    source=source,
                )
            )
        return results


class BingRssClient:
    """Bing News/Web RSS — works from many cloud IPs when HTML SERPs are blocked."""

    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout

    async def search(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int = 10,
    ) -> list[SearchResult]:
        headers = {
            **_BROWSER_HEADERS,
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
            "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8" if lang == "fa" else "en-US,en;q=0.9",
        }
        market = "fa-IR" if lang == "fa" else "en-US"
        param_sets = [
            {"q": query, "format": "rss", "mkt": market, "setlang": market.split("-")[0], "cc": market.split("-")[-1]},
            {"q": query, "format": "rss", "mkt": market},
            {"q": query, "format": "rss"},
        ]
        endpoints = (
            "https://www.bing.com/news/search",
            "https://www.bing.com/search",
        )

        collected: list[SearchResult] = []
        seen: set[str] = set()
        async with _ipv4_client(self.timeout, headers=headers) as client:
            for endpoint in endpoints:
                for params in param_sets:
                    try:
                        response = await client.get(endpoint, params=params)
                        if response.status_code >= 400:
                            continue
                        batch = self._parse_rss(
                            response.text,
                            lang=lang,
                            source="bing_news" if "/news/" in endpoint else "bing_web",
                        )
                        for item in batch:
                            key = item.url.rstrip("/").lower()
                            if key in seen:
                                continue
                            seen.add(key)
                            collected.append(item)
                            if len(collected) >= num:
                                return [
                                    SearchResult(
                                        title=row.title,
                                        url=row.url,
                                        snippet=row.snippet,
                                        rank=index,
                                        lang=row.lang,
                                        source=row.source,
                                    )
                                    for index, row in enumerate(collected[:num], start=1)
                                ]
                    except Exception as exc:
                        logger.warning("Bing RSS attempt failed (%s %s): %s", endpoint, params, exc)
        return [
            SearchResult(
                title=row.title,
                url=row.url,
                snippet=row.snippet,
                rank=index,
                lang=row.lang,
                source=row.source,
            )
            for index, row in enumerate(collected[:num], start=1)
        ]

    @staticmethod
    def _parse_rss(xml_text: str, *, lang: Literal["fa", "en"], source: str) -> list[SearchResult]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            raise SearchError(f"Bing RSS parse failed: {exc}") from exc

        results: list[SearchResult] = []
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = _unwrap_bing_news_url(item.findtext("link") or "")
            snippet = _strip_tags(item.findtext("description") or "")
            domain = _domain(link)
            if not link or not domain or domain.endswith("bing.com") or domain.endswith("microsoft.com"):
                continue
            results.append(
                SearchResult(
                    title=title or link,
                    url=link,
                    snippet=snippet,
                    rank=len(results) + 1,
                    lang=lang,
                    source=source,
                )
            )
        return results


class WikipediaClient:
    """Last-resort structured results so the pipeline never ends completely empty."""

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = timeout

    async def search(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int = 10,
    ) -> list[SearchResult]:
        host = "https://fa.wikipedia.org" if lang == "fa" else "https://en.wikipedia.org"
        params = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "utf8": 1,
            "format": "json",
            "srlimit": min(max(num, 1), 10),
        }
        async with _ipv4_client(self.timeout) as client:
            response = await client.get(f"{host}/w/api.php", params=params)
            response.raise_for_status()
            payload = response.json()

        results: list[SearchResult] = []
        for index, item in enumerate(payload.get("query", {}).get("search", [])[:num], start=1):
            title = item.get("title") or ""
            if not title:
                continue
            page = title.replace(" ", "_")
            url = f"{host}/wiki/{page}"
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=_strip_tags(item.get("snippet") or ""),
                    rank=index,
                    lang=lang,
                    source="wikipedia",
                )
            )
        return results


class GoogleNewsClient:
    """Google News RSS — useful especially for English topical coverage."""

    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout

    async def search(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int = 10,
    ) -> list[SearchResult]:
        headers = {
            **_BROWSER_HEADERS,
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        }
        if lang == "fa":
            params = {"q": query, "hl": "fa", "gl": "IR", "ceid": "IR:fa"}
        else:
            params = {"q": query, "hl": "en-US", "gl": "DE", "ceid": "DE:en"}

        async with _ipv4_client(self.timeout, headers=headers) as client:
            response = await client.get("https://news.google.com/rss/search", params=params)
            response.raise_for_status()
            xml_text = response.text

            try:
                root = ET.fromstring(xml_text)
            except ET.ParseError as exc:
                raise SearchError(f"Google News RSS parse failed: {exc}") from exc

            results: list[SearchResult] = []
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                # Google News titles often end with " - Publisher"
                if " - " in title:
                    title = title.rsplit(" - ", 1)[0].strip()
                link = (item.findtext("link") or "").strip()
                snippet = _strip_tags(item.findtext("description") or "")
                source_name = (item.findtext("source") or "").strip()
                url = link
                href_match = re.search(r'href="(https?://[^"]+)"', item.findtext("description") or "")
                if href_match:
                    candidate = href_match.group(1)
                    if "news.google.com" not in candidate:
                        url = candidate
                if url and "news.google.com" in url:
                    url = await self._resolve_article_url(client, url) or url
                if not url:
                    continue
                # Skip unresolved aggregator/youtube shells that hurt diversity.
                if "news.google.com" in url or "youtube.com" in url or "youtu.be" in url:
                    continue
                results.append(
                    SearchResult(
                        title=title or url,
                        url=_normalize_url(url),
                        snippet=snippet or source_name,
                        rank=len(results) + 1,
                        lang=lang,
                        source="google_news",
                    )
                )
                if len(results) >= num:
                    break
            return results

    @staticmethod
    async def _resolve_article_url(client: httpx.AsyncClient, url: str) -> str:
        try:
            response = await client.head(url)
            final = str(response.url)
            if final and "news.google.com" not in final:
                return final
            response = await client.get(url)
            final = str(response.url)
            if final and "news.google.com" not in final:
                return final
        except Exception:
            return ""
        return ""


def expand_search_queries(query: str, lang: Literal["fa", "en"]) -> list[str]:
    """Build related queries so thin Bing-News indexes still yield enough pages."""
    q = (query or "").strip()
    if not q:
        return []
    variants = [q]
    lower = q.lower()

    if lang == "fa":
        if "آوسبیلدونگ" in q or "اوسبیلدونگ" in q or "آسبیلدونگ" in q:
            variants.extend(
                [
                    q.replace("آوسبیلدونگ", "آسبیلدونگ"),
                    q.replace("آوسبیلدونگ", "اوسبیلدونگ"),
                    f"{q} آلمان",
                    f"دوره {q}",
                    f"{q} مهاجرت",
                    "آوسبیلدونگ پرستاری آلمان",
                    "آوسبیلدونگ پرستار آلمان",
                    "Ausbildung پرستاری آلمان",
                    "پرستاری در آلمان آوسبیلدونگ",
                    "مهاجرت پرستاری آلمان آوسبیلدونگ",
                ]
            )
        else:
            variants.extend([f"{q} راهنما", f"{q} آلمان", f"بهترین {q}"])
    else:
        if "germany" not in lower:
            variants.append(f"{q} Germany")
        if "pflege" not in lower and "nursing" in lower:
            variants.append(f"{q} Pflege")
        variants.extend(
            [
                "nursing Ausbildung Germany",
                "Pflege Ausbildung Germany",
                "nurse apprenticeship Germany",
                "nursing apprenticeship Germany",
            ]
        )
        if "nursing" in lower and "ausbildung" in lower:
            variants.append("Ausbildung Pflegefachkraft")

    # Keep order, drop empties/dupes.
    seen: set[str] = set()
    out: list[str] = []
    for item in variants:
        clean = " ".join(item.split())
        key = clean.lower()
        if not clean or key in seen:
            continue
        seen.add(key)
        out.append(clean)
    return out[:8]


def _query_tokens(query: str) -> list[str]:
    tokens = re.findall(r"[A-Za-zÀ-ÿ0-9\u0600-\u06FF]{3,}", query.lower())
    extras = [
        "آوسبیلدونگ",
        "اوسبیلدونگ",
        "آسبیلدونگ",
        "پرستار",
        "پرستاری",
        "آلمان",
        "ausbildung",
        "nursing",
        "nurse",
        "pflege",
        "germany",
        "apprentice",
        "apprenticeship",
    ]
    for token in extras:
        if token in query.lower() or token in query:
            tokens.append(token)
    # unique preserve order
    seen: set[str] = set()
    out: list[str] = []
    for token in tokens:
        if token not in seen:
            seen.add(token)
            out.append(token)
    return out


def relevance_score(item: SearchResult, query: str) -> int:
    blob = f"{item.title} {item.snippet} {item.url}".lower()
    score = 0
    for token in _query_tokens(query):
        if token.lower() in blob:
            score += 2 if token.lower() in (item.title or "").lower() else 1
    # Strong topical boosts for Ausbildung/nursing family.
    for token in ("ausbildung", "pflege", "nursing", "پرستار", "آوسبیلدونگ", "آلمان", "germany"):
        if token in blob:
            score += 1
    return score


def filter_relevant_results(
    results: list[SearchResult],
    query: str,
    *,
    lang: Literal["fa", "en"],
    min_score: int | None = None,
) -> list[SearchResult]:
    threshold = min_score if min_score is not None else (1 if lang == "fa" else 2)
    scored = [(relevance_score(item, query), item) for item in results]
    kept = [item for score, item in scored if score >= threshold]
    if kept:
        kept.sort(key=lambda item: relevance_score(item, query), reverse=True)
        return kept
    # If everything was filtered out, keep best-scoring originals rather than empty.
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for score, item in scored if score > 0][:5] or results[:3]


def merge_results(*batches: list[SearchResult]) -> list[SearchResult]:
    merged: list[SearchResult] = []
    seen: set[str] = set()
    for batch in batches:
        for item in batch:
            key = item.url.rstrip("/").lower()
            if not key or key in seen:
                continue
            seen.add(key)
            merged.append(item)
    return merged


_AGGREGATOR_DOMAINS = {
    "news.google.com",
    "news.bing.com",
    "msn.com",
}


def select_top_results(
    results: list[SearchResult],
    lang: Literal["fa", "en"],
    limit: int = 5,
) -> list[SearchResult]:
    selected: list[SearchResult] = []
    seen_keys: set[str] = set()
    # Push wikipedia lower; keep provider rank otherwise.
    ordered = sorted(
        results,
        key=lambda item: (
            1 if item.source == "wikipedia" else 0,
            item.rank,
        ),
    )
    for item in ordered:
        if item.lang != lang:
            continue
        domain = _domain(item.url)
        if not domain:
            continue
        # Aggregators often share one domain; diversify by full URL instead.
        key = item.url.rstrip("/").lower() if domain in _AGGREGATOR_DOMAINS else domain
        if key in seen_keys:
            continue
        seen_keys.add(key)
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
        params = {
            "key": self.api_key,
            "cx": self.cx,
            "q": query,
            "num": min(max(num, 1), 10),
            "lr": "lang_fa" if lang == "fa" else "lang_en",
            "hl": "fa" if lang == "fa" else "en",
        }
        async with _ipv4_client(self.timeout) as client:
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


def _rank_slice(results: list[SearchResult], count: int) -> list[SearchResult]:
    return [
        SearchResult(
            title=item.title,
            url=item.url,
            snippet=item.snippet,
            rank=index,
            lang=item.lang,
            source=item.source,
        )
        for index, item in enumerate(results[:count], start=1)
    ]


class SearchService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.searxng = SearXNGClient(self.settings.searxng_base_url)
        self.duckduckgo = DuckDuckGoClient()
        self.bing_rss = BingRssClient()
        self.google_news = GoogleNewsClient()
        self.wikipedia = WikipediaClient()
        self.google_cse = GoogleCSEClient(
            api_key=self.settings.google_cse_api_key,
            cx=self.settings.google_cse_cx,
        )
        self.playwright = PlaywrightSearchClient(
            enabled=self.settings.playwright_enabled,
            headless=self.settings.playwright_headless,
            timeout_ms=self.settings.playwright_timeout_ms,
            max_concurrency=self.settings.playwright_max_concurrency,
            engine=self.settings.playwright_engine,
            channel=self.settings.playwright_channel,
            user_data_dir=self.settings.playwright_user_data_dir,
            user_data_dir_en=self.settings.playwright_user_data_dir_en,
            proxy_en=self.settings.playwright_proxy_en,
        )

    async def search_web(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int | None = None,
    ) -> list[SearchResult]:
        count = num or self.settings.search_results_per_lang
        provider = self.settings.search_provider
        errors: list[str] = []
        queries = expand_search_queries(query, lang)

        async def try_provider(name: str, coro) -> list[SearchResult] | None:
            try:
                results = await coro
                if results:
                    logger.info("Search via %s returned %s results for %r", name, len(results), query)
                    return results
                logger.warning("%s returned empty results for %r", name, query)
            except Exception as exc:
                errors.append(f"{name}: {exc}")
                logger.warning("%s failed (%s); falling back", name, exc)
            return None

        async def collect_variants(name: str, searcher, per_query: int) -> list[SearchResult]:
            batches: list[SearchResult] = []
            for variant in queries:
                batch = await try_provider(f"{name}:{variant}", searcher(variant, lang=lang, num=per_query)) or []
                batches = merge_results(batches, batch)
                if len(batches) >= count * 2:
                    break
            return batches

        if provider in ("auto", "google_cse") and self.google_cse.configured:
            # One probe first — expanding a broken CSE key only burns latency.
            cse_hit = await try_provider(
                "google_cse",
                self.google_cse.search(query, lang=lang, num=count),
            )
            if cse_hit:
                cse_hit = filter_relevant_results(cse_hit, query, lang=lang) or cse_hit
                return _rank_slice(cse_hit, count)
            if provider == "google_cse":
                raise SearchError(errors[-1] if errors else "Google CSE failed")

        # Preferred path on VPS: Google web SERP via headless Chromium.
        # Keep Google's own order — do NOT re-rank with relevance_score (that breaks SERP fidelity).
        if provider in ("auto", "playwright") and self.playwright.available:
            pw_hit = await try_provider(
                "playwright",
                self.playwright.search(query, lang=lang, num=max(count, 10)),
            ) or []
            # Only expand when Google returns almost nothing; expanding mixes SERPs and shuffles ranks.
            if not pw_hit:
                pw_hit = await collect_variants("playwright", self.playwright.search, count)
            if pw_hit:
                return _rank_slice(pw_hit, count)
            if provider == "playwright":
                raise SearchError(errors[-1] if errors else "Playwright search failed")

        if provider in ("auto", "searxng"):
            if await self.searxng.healthy():
                hit = await try_provider(
                    "searxng",
                    self.searxng.search(query, lang=lang, num=count),
                )
                if hit:
                    return filter_relevant_results(hit, query, lang=lang)[:count] or hit[:count]
            elif provider == "searxng":
                raise SearchError("SearXNG is not reachable")

        if provider in ("auto", "duckduckgo"):
            # Probe primary query first; only expand when the first hit is thin.
            ddg_hit = await try_provider(
                "duckduckgo",
                self.duckduckgo.search(query, lang=lang, num=count),
            ) or []
            if 0 < len(ddg_hit) < count:
                ddg_hit = merge_results(
                    ddg_hit,
                    await collect_variants("duckduckgo", self.duckduckgo.search, count),
                )
            ddg_hit = filter_relevant_results(ddg_hit, query, lang=lang) if ddg_hit else []
            if ddg_hit:
                return _rank_slice(ddg_hit, count)
            if provider == "duckduckgo":
                raise SearchError(errors[-1] if errors else "DuckDuckGo failed")

        # Cloud-friendly fallbacks when HTML SERPs / CSE are blocked.
        if provider == "auto":
            bing_merged = await collect_variants("bing_rss", self.bing_rss.search, count)
            # Google News is strong for EN; for FA it is often empty, so don't over-query.
            if lang == "en":
                news_merged = await collect_variants("google_news", self.google_news.search, count)
            else:
                news_merged = await try_provider(
                    "google_news",
                    self.google_news.search(query, lang=lang, num=count),
                ) or []
            wiki_merged = await try_provider(
                "wikipedia",
                self.wikipedia.search(query, lang=lang, num=count),
            ) or []

            merged = merge_results(bing_merged, news_merged, wiki_merged)
            merged = filter_relevant_results(merged, query, lang=lang)
            if merged:
                merged.sort(key=lambda item: (1 if item.source == "wikipedia" else 0, -relevance_score(item, query)))
                return _rank_slice(merged, count)

        if errors:
            logger.error("All search providers failed for %r: %s", query, " | ".join(errors))
        return []
