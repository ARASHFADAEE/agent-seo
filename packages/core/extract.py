from __future__ import annotations

from bs4 import BeautifulSoup

from packages.core.models import Article, Headings, SearchResult, utc_now


def _clean_text(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.split()).strip()


def extract_article_structure(
    html: str,
    *,
    url: str,
    lang: str,
    rank: int,
    source_title: str = "",
    source_snippet: str = "",
) -> Article:
    soup = BeautifulSoup(html or "", "lxml")

    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()

    title = ""
    if soup.title and soup.title.string:
        title = _clean_text(soup.title.string)
    if not title:
        h1 = soup.find("h1")
        title = _clean_text(h1.get_text(" ", strip=True) if h1 else "")
    if not title:
        title = source_title or url

    description = ""
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        description = _clean_text(meta.get("content"))
    if not description:
        og = soup.find("meta", attrs={"property": "og:description"})
        if og and og.get("content"):
            description = _clean_text(og.get("content"))
    if not description:
        description = _clean_text(source_snippet)

    headings = Headings()
    for level in range(1, 7):
        key = f"h{level}"
        values = [
            _clean_text(node.get_text(" ", strip=True))
            for node in soup.find_all(key)
            if _clean_text(node.get_text(" ", strip=True))
        ]
        setattr(headings, key, values)

    return Article(
        url=url,
        lang=lang,  # type: ignore[arg-type]
        rank=rank,
        title=title,
        description=description,
        headings=headings,
        crawled_at=utc_now(),
        source_title=source_title,
        source_snippet=source_snippet,
    )


def article_from_search_fallback(result: SearchResult) -> Article:
    """Used when crawl fails but we still want a structured row."""
    return Article(
        url=result.url,
        lang=result.lang,
        rank=result.rank,
        title=result.title,
        description=result.snippet,
        headings=Headings(),
        crawled_at=utc_now(),
        source_title=result.title,
        source_snippet=result.snippet,
    )
