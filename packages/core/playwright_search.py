from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, quote, unquote, urlparse

from packages.core.models import SearchResult

logger = logging.getLogger(__name__)

try:
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError
    from playwright.async_api import async_playwright

    PLAYWRIGHT_IMPORT_OK = True
except ImportError:  # pragma: no cover - optional dependency on Vercel
    PlaywrightTimeoutError = Exception  # type: ignore[misc, assignment]
    async_playwright = None  # type: ignore[assignment]
    PLAYWRIGHT_IMPORT_OK = False


def _normalize_url(url: str) -> str:
    url = (url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    return url


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


def _unwrap_google_href(href: str) -> str:
    """Resolve Google redirect wrappers like /url?q=https://..."""
    href = (href or "").strip()
    if not href:
        return ""
    if href.startswith("/url?") or "google." in _domain(href) and "/url" in href:
        qs = parse_qs(urlparse(href).query)
        for key in ("q", "url", "u"):
            values = qs.get(key) or []
            if values and values[0].startswith("http"):
                return _normalize_url(unquote(values[0]))
    if href.startswith("http"):
        host = _domain(href)
        if host.endswith("google.com") or host.endswith("google.co.uk") or "google." in host:
            qs = parse_qs(urlparse(href).query)
            for key in ("q", "url", "u"):
                values = qs.get(key) or []
                if values and values[0].startswith("http"):
                    return _normalize_url(unquote(values[0]))
            return ""
        return _normalize_url(href)
    if href.startswith("/"):
        return ""
    return ""


class PlaywrightSearchClient:
    """Headless Chromium Google SERP scraper for VPS deployments."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        headless: bool = True,
        timeout_ms: int = 35000,
        max_concurrency: int = 1,
        engine: Literal["google"] = "google",
        channel: str = "",
        user_data_dir: str = "",
    ) -> None:
        self.enabled = enabled
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.engine = engine or "google"
        self.channel = (channel or "").strip()
        self.user_data_dir = (user_data_dir or "").strip()
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))

    @property
    def available(self) -> bool:
        return bool(self.enabled and PLAYWRIGHT_IMPORT_OK and async_playwright is not None)

    async def search(
        self,
        query: str,
        lang: Literal["fa", "en"],
        num: int = 10,
    ) -> list[SearchResult]:
        if not self.available:
            raise RuntimeError("Playwright is not available (disabled or not installed)")

        async with self._semaphore:
            results = await self._search_google(query, lang=lang, num=num)
            if results:
                return results
            logger.warning("Playwright google returned 0 results for %r", query)
            return []

    async def _launch(self, lang: Literal["fa", "en"]):
        assert async_playwright is not None
        playwright = await async_playwright().start()
        locale = "fa-IR" if lang == "fa" else "en-US"
        accept_lang = "fa-IR,fa;q=0.9,en;q=0.8" if lang == "fa" else "en-US,en;q=0.9"
        context_kwargs: dict = {
            "locale": locale,
            "user_agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            "viewport": {"width": 1365, "height": 900},
            "extra_http_headers": {"Accept-Language": accept_lang},
        }
        launch_args = [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled",
        ]
        # On macOS, channel=chrome + headless still shows a Dock bounce but uses
        # --no-startup-window (no visible UI). Headed mode needs a real window.
        if not self.headless:
            launch_args.extend(["--start-maximized", "--window-position=80,60"])

        # Persistent profile keeps cookies after you solve Google captcha once.
        if self.user_data_dir:
            Path(self.user_data_dir).mkdir(parents=True, exist_ok=True)
            persistent_kwargs = dict(context_kwargs)
            if not self.headless:
                persistent_kwargs.pop("viewport", None)
            launch_kwargs: dict = {
                "user_data_dir": self.user_data_dir,
                "headless": self.headless,
                "args": launch_args,
                **persistent_kwargs,
            }
            if self.channel:
                launch_kwargs["channel"] = self.channel
            if not self.headless:
                launch_kwargs["no_viewport"] = True
            context = await playwright.chromium.launch_persistent_context(**launch_kwargs)
            page = context.pages[0] if context.pages else await context.new_page()
            page.set_default_timeout(self.timeout_ms)
            return playwright, None, context, page

        launch_kwargs = {
            "headless": self.headless,
            "args": launch_args,
        }
        if self.channel:
            launch_kwargs["channel"] = self.channel
        browser = await playwright.chromium.launch(**launch_kwargs)
        context = await browser.new_context(**context_kwargs)
        page = await context.new_page()
        page.set_default_timeout(self.timeout_ms)
        return playwright, browser, context, page

    async def _close(self, playwright, browser, context) -> None:
        closers = []
        if context is not None:
            closers.append(context.close)
        if browser is not None:
            closers.append(browser.close)
        closers.append(playwright.stop)
        for closer in closers:
            try:
                await closer()
            except Exception:
                pass

    async def _dismiss_consent(self, page) -> None:
        selectors = (
            'button:has-text("Accept all")',
            'button:has-text("I agree")',
            'button:has-text("Accept")',
            'button:has-text("موافقم")',
            'button:has-text("پذیرش همه")',
            "#L2AGLb",
            'form[action*="consent"] button',
        )
        for selector in selectors:
            try:
                loc = page.locator(selector).first
                if await loc.count():
                    await loc.click(timeout=1500)
                    await page.wait_for_timeout(500)
                    return
            except Exception:
                continue

    async def _search_google(
        self,
        query: str,
        *,
        lang: Literal["fa", "en"],
        num: int,
    ) -> list[SearchResult]:
        playwright, browser, context, page = await self._launch(lang)
        try:
            if lang == "fa":
                url = (
                    f"https://www.google.com/search?q={quote(query)}"
                    f"&hl=fa&gl=ir&lr=lang_fa&num={min(max(num, 1), 10)}&pws=0"
                )
            else:
                url = (
                    f"https://www.google.com/search?q={quote(query)}"
                    f"&hl=en&gl=us&lr=lang_en&num={min(max(num, 1), 10)}&pws=0"
                )

            await page.goto(url, wait_until="domcontentloaded")
            await self._dismiss_consent(page)

            html = await page.content()
            blocked = self._looks_blocked(html) or "/sorry/" in (page.url or "")
            if blocked:
                if self.headless:
                    raise RuntimeError(
                        "Google captcha/sorry page in headless mode — "
                        "on Mac set PLAYWRIGHT_HEADLESS=false (window must be visible) "
                        "and PLAYWRIGHT_USER_DATA_DIR=./data/pw-profile, solve once, then reuse"
                    )
                # Headed: keep the window open and wait for manual captcha solve.
                logger.warning(
                    "Google captcha/consent detected — waiting up to 120s for manual solve"
                )
                try:
                    await page.wait_for_selector(
                        "#search a h3, div#rso h3, div.g a h3",
                        timeout=120_000,
                    )
                except PlaywrightTimeoutError as exc:
                    raise RuntimeError(
                        "Google captcha not solved within 120s — "
                        "complete the challenge in the Chrome window that opened"
                    ) from exc
            else:
                try:
                    await page.wait_for_selector(
                        "#search a h3, div#rso h3, div.g a h3",
                        timeout=min(self.timeout_ms, 25000),
                    )
                except PlaywrightTimeoutError:
                    html = await page.content()
                    if self._looks_blocked(html) or "/sorry/" in (page.url or ""):
                        raise RuntimeError(
                            "Google captcha/consent wall detected — "
                            "solve captcha with headed browser + persistent profile"
                        )
                    return []

            raw = await page.evaluate(
                """() => {
                  const out = [];
                  const seen = new Set();
                  const blocks = document.querySelectorAll('div.g, div[data-sokoban-container], div#rso > div');
                  for (const block of blocks) {
                    const h3 = block.querySelector('h3');
                    if (!h3) continue;
                    const a = h3.closest('a') || block.querySelector('a[href]');
                    if (!a) continue;
                    const href = (a.getAttribute('href') || a.href || '').trim();
                    if (!href || seen.has(href)) continue;
                    seen.add(href);
                    const sn = block.querySelector('.VwiC3b, .IsZvec, .aCOpRe, span[style*="-webkit-line-clamp"]');
                    out.push({
                      title: (h3.innerText || '').trim(),
                      href,
                      snippet: (sn && sn.innerText || '').trim(),
                    });
                  }
                  // Fallback: any #search h3 links
                  if (!out.length) {
                    for (const h3 of document.querySelectorAll('#search a h3, div#rso a h3')) {
                      const a = h3.closest('a');
                      if (!a) continue;
                      const href = (a.getAttribute('href') || a.href || '').trim();
                      if (!href || seen.has(href)) continue;
                      seen.add(href);
                      out.push({
                        title: (h3.innerText || '').trim(),
                        href,
                        snippet: '',
                      });
                    }
                  }
                  return out;
                }"""
            )

            results: list[SearchResult] = []
            seen: set[str] = set()
            for item in raw:
                title = (item.get("title") or "").strip()
                href = _unwrap_google_href(item.get("href") or "")
                host = _domain(href)
                if not href or not host:
                    continue
                if "google." in host or host.endswith("googleusercontent.com"):
                    continue
                if host in {"webcache.googleusercontent.com", "translate.google.com", "maps.google.com"}:
                    continue
                key = href.rstrip("/").lower()
                if key in seen:
                    continue
                seen.add(key)
                results.append(
                    SearchResult(
                        title=title or href,
                        url=href,
                        snippet=(item.get("snippet") or "").strip(),
                        rank=len(results) + 1,
                        lang=lang,
                        source="playwright_google",
                    )
                )
                if len(results) >= num:
                    break
            return results
        finally:
            await self._close(playwright, browser, context)

    @staticmethod
    def _looks_blocked(html: str) -> bool:
        blob = (html or "").lower()
        markers = (
            "unusual traffic",
            "detected unusual traffic",
            "our systems have detected",
            "recaptcha",
            "g-recaptcha",
            "captcha-form",
            "enablejs",
            "before you continue to google",
            "sorry, but your computer or network may be sending automated queries",
            "/sorry/index",
            "nocaptcha",
            "درخواست غیرعادی",
            "ترافیک غیرعادی",
        )
        return any(marker in blob for marker in markers)
