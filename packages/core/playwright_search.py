from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, quote, unquote, urlparse, urlunparse

from packages.core.models import SearchResult
from packages.core.proxy_bridge import (
    needs_local_socks_bridge,
    start_local_socks_bridge,
    stop_local_socks_bridge,
)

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


def _crumb_is_truncated(crumb: str) -> bool:
    bit = (crumb or "").strip()
    if not bit:
        return True
    if "..." in bit or "…" in bit:
        return True
    # Lone ellipsis crumb Google inserts between host and breadcrumb tail.
    return bit in {".", "…", "···"}


def _cite_to_url(cite: str) -> str:
    """Turn Google cite crumbs into a usable URL when href is obfuscated (/goto).

    Truncated crumbs (ellipsis) are dropped — never invent a half path like
    ``.../how-much-does-it-cost-to-desi``. Prefer resolving /goto via HTTP.

    Examples:
      'https://namaplan.com › renovationcost' -> https://namaplan.com/renovationcost
      'https://gfivisa.com › https://gfivisa.com/page/' -> https://gfivisa.com/page/
      'https://digimaverix.com › how-much-does-it-cost-to-desi...' -> https://digimaverix.com
    """
    text = (cite or "").strip()
    if not text:
        return ""
    # Strip date/noise suffixes: "https://www.aparat.com · ۲ بهمن ۱۴۰۱"
    text = text.split(" · ")[0].split(" • ")[0].strip()
    crumbs = [part.strip() for part in text.split("›")]
    crumbs = [part for part in crumbs if part]
    if not crumbs:
        return ""

    # If any crumb is a full URL later in the trail, prefer the longest http(s) one.
    http_crumbs = [c.rstrip("/") for c in crumbs if c.startswith("http://") or c.startswith("https://")]
    if len(http_crumbs) >= 2:
        return _normalize_url(max(http_crumbs, key=len))
    if len(http_crumbs) == 1 and len(crumbs) == 1:
        return _normalize_url(http_crumbs[0])

    base = http_crumbs[0] if http_crumbs else ""
    if not base:
        host = crumbs[0].split()[0].strip("/")
        if "." not in host:
            return ""
        base = host if host.startswith("http") else f"https://{host}"
        path_crumbs = crumbs[1:]
    else:
        path_crumbs = [c for c in crumbs[1:] if not c.startswith("http")]

    path_bits: list[str] = []
    for crumb in path_crumbs:
        if _crumb_is_truncated(crumb):
            # Truncation means remaining display crumbs are unreliable — stop.
            break
        bit = crumb.strip().strip("/")
        # Spaces in cite are display text; keep as single segment (encoded later).
        if bit:
            path_bits.append(quote(bit, safe="/:@-._~!$&'()*+,;="))
    if path_bits:
        return _normalize_url(base.rstrip("/") + "/" + "/".join(path_bits))
    return _normalize_url(base)


def _is_encrypted_google_token(value: str) -> bool:
    return bool(value) and value.startswith("CAES")


def _needs_google_resolve(href: str) -> bool:
    href = (href or "").strip()
    if not href:
        return False
    if href.startswith("/goto") or "/goto?" in href:
        return True
    if href.startswith("/url?") or ("/url?" in href and "google." in (_domain(href) or "google.com")):
        qs = parse_qs(urlparse(href if "://" in href else f"https://www.google.com{href}").query)
        for key in ("q", "url", "u"):
            values = qs.get(key) or []
            if values and values[0].startswith("http"):
                return False
            if values and _is_encrypted_google_token(values[0]):
                return True
        return True
    return False


def _unwrap_google_href(href: str, cite: str = "") -> str:
    """Resolve Google redirect wrappers; fall back to cite when /goto is opaque."""
    href = (href or "").strip()
    cite_url = _cite_to_url(cite)

    if href.startswith("/url?") or ("/url?" in href and "google." in (_domain(href) or "google.com")):
        qs = parse_qs(urlparse(href if "://" in href else f"https://www.google.com{href}").query)
        for key in ("q", "url", "u"):
            values = qs.get(key) or []
            if values and values[0].startswith("http"):
                return _normalize_url(unquote(values[0]))
        # Encrypted CAES... tokens are not usable — prefer cite.
        if cite_url:
            return cite_url

    if "/goto" in href or href.startswith("/goto"):
        return cite_url

    if href.startswith("http"):
        host = _domain(href)
        if host and ("google." in host or host.endswith("googleusercontent.com")):
            qs = parse_qs(urlparse(href).query)
            for key in ("q", "url", "u"):
                values = qs.get(key) or []
                if values and values[0].startswith("http"):
                    return _normalize_url(unquote(values[0]))
            return cite_url
        return _normalize_url(href)

    if cite_url:
        return cite_url
    return ""


async def _resolve_google_destination(context, href: str, *, timeout_ms: int = 15000) -> str:
    """Follow Google /goto (or encrypted /url) redirects to the real destination URL."""
    path = (href or "").strip()
    if not path or not _needs_google_resolve(path):
        return ""
    url = path if path.startswith("http") else f"https://www.google.com{path}"
    try:
        response = await context.request.get(url, max_redirects=12, timeout=timeout_ms)
        final = _normalize_url(response.url or "")
        host = _domain(final)
        if not host or "google." in host or host.endswith("googleusercontent.com"):
            return ""
        return final
    except Exception as exc:
        logger.debug("Google destination resolve failed for %s: %s", path[:80], exc)
        return ""


def _contains_persian(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" for ch in (text or ""))


_FA_JUNK_HOST_SUFFIXES = (
    "pinterest.com",
    "pin.it",
    "youtube.com",
    "youtu.be",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "reddit.com",
)


def _is_fa_junk_host(host: str) -> bool:
    host = (host or "").lower()
    return any(host == suf or host.endswith("." + suf) for suf in _FA_JUNK_HOST_SUFFIXES)


def _filter_fa_serp_results(results: list[SearchResult], query: str) -> list[SearchResult]:
    """Drop English social junk that leaks into FA SERPs when egress IP is abroad (VPN)."""
    if not results or not _contains_persian(query):
        return results
    kept: list[SearchResult] = []
    for item in results:
        host = _domain(item.url)
        if _is_fa_junk_host(host):
            continue
        blob = f"{item.title} {item.snippet}"
        if _contains_persian(blob) or host.endswith(".ir"):
            kept.append(item)
    return kept or results


def _fa_serp_polluted(results: list[SearchResult]) -> bool:
    """True when FA SERP looks like an English/international mix (typical with VPN on)."""
    sample = results[:8]
    if not sample:
        return True
    good = 0
    for item in sample:
        host = _domain(item.url)
        if _is_fa_junk_host(host):
            continue
        if _contains_persian(item.title) or host.endswith(".ir"):
            good += 1
    return good < max(2, (len(sample) + 1) // 2)


def parse_proxy_url(raw: str) -> dict[str, str] | None:
    """Parse socks5://user:pass@host:port into Playwright proxy dict."""
    value = (raw or "").strip()
    if not value:
        return None
    if "://" not in value:
        value = f"socks5://{value}"
    parsed = urlparse(value)
    if not parsed.hostname or not parsed.port:
        raise ValueError(f"Invalid proxy URL (need host and port): {raw!r}")
    scheme = (parsed.scheme or "socks5").lower()
    if scheme not in {"socks5", "socks4", "http", "https"}:
        raise ValueError(f"Unsupported proxy scheme: {scheme}")
    server = urlunparse((scheme, f"{parsed.hostname}:{parsed.port}", "", "", "", ""))
    proxy: dict[str, str] = {"server": server}
    if parsed.username:
        proxy["username"] = unquote(parsed.username)
    if parsed.password:
        proxy["password"] = unquote(parsed.password)
    return proxy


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
        user_data_dir_en: str = "",
        proxy_en: str = "",
    ) -> None:
        self.enabled = enabled
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.engine = engine or "google"
        self.channel = (channel or "").strip()
        self.user_data_dir = (user_data_dir or "").strip()
        self.user_data_dir_en = (user_data_dir_en or "").strip()
        self.proxy_en = (proxy_en or "").strip()
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))

    def _profile_dir(self, lang: Literal["fa", "en"]) -> str:
        if lang == "en":
            if self.user_data_dir_en:
                return self.user_data_dir_en
            if self.user_data_dir:
                return f"{self.user_data_dir.rstrip('/')}-en"
        return self.user_data_dir

    def _proxy_for_lang(self, lang: Literal["fa", "en"]) -> dict[str, str] | None:
        if lang != "en":
            return None
        return parse_proxy_url(self.proxy_en)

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

    async def _launch(self, lang: Literal["fa", "en"], *, ephemeral: bool = False):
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

        proxy = self._proxy_for_lang(lang)
        bridge_proc = None
        if needs_local_socks_bridge(proxy):
            assert proxy is not None
            proxy, bridge_proc = start_local_socks_bridge(proxy)
        if proxy:
            logger.info("Playwright using EN proxy server=%s", proxy.get("server"))

        # Ephemeral = ignore persistent profile (used to escape VPN-polluted Google prefs).
        profile_dir = "" if ephemeral else self._profile_dir(lang)
        try:
            # Persistent profile keeps cookies after you solve Google captcha once.
            if profile_dir:
                Path(profile_dir).mkdir(parents=True, exist_ok=True)
                persistent_kwargs = dict(context_kwargs)
                if not self.headless:
                    persistent_kwargs.pop("viewport", None)
                launch_kwargs: dict = {
                    "user_data_dir": profile_dir,
                    "headless": self.headless,
                    "args": launch_args,
                    **persistent_kwargs,
                }
                if self.channel:
                    launch_kwargs["channel"] = self.channel
                if not self.headless:
                    launch_kwargs["no_viewport"] = True
                if proxy:
                    launch_kwargs["proxy"] = proxy
                context = await playwright.chromium.launch_persistent_context(**launch_kwargs)
                page = context.pages[0] if context.pages else await context.new_page()
                page.set_default_timeout(self.timeout_ms)
                return playwright, None, context, page, bridge_proc

            launch_kwargs = {
                "headless": self.headless,
                "args": launch_args,
            }
            if self.channel:
                launch_kwargs["channel"] = self.channel
            if proxy:
                launch_kwargs["proxy"] = proxy
            browser = await playwright.chromium.launch(**launch_kwargs)
            context = await browser.new_context(**context_kwargs)
            page = await context.new_page()
            page.set_default_timeout(self.timeout_ms)
            return playwright, browser, context, page, bridge_proc
        except Exception:
            stop_local_socks_bridge(bridge_proc)
            raise

    async def _close(self, playwright, browser, context, bridge_proc=None) -> None:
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
        stop_local_socks_bridge(bridge_proc)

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
        results = await self._search_google_once(query, lang=lang, num=max(num, 10), ephemeral=False)
        if lang == "fa" and _fa_serp_polluted(results):
            logger.warning(
                "FA Google SERP looks polluted (VPN/locale mix) for %r — retrying without profile",
                query,
            )
            retry = await self._search_google_once(query, lang=lang, num=max(num, 10), ephemeral=True)
            if retry and not _fa_serp_polluted(retry):
                results = retry
            elif retry:
                results = retry
        results = _filter_fa_serp_results(results, query) if lang == "fa" else results
        # Re-number after filters and trim to requested size.
        trimmed: list[SearchResult] = []
        for item in results[:num]:
            trimmed.append(
                SearchResult(
                    title=item.title,
                    url=item.url,
                    snippet=item.snippet,
                    rank=len(trimmed) + 1,
                    lang=item.lang,
                    source=item.source,
                )
            )
        return trimmed

    async def _search_google_once(
        self,
        query: str,
        *,
        lang: Literal["fa", "en"],
        num: int,
        ephemeral: bool,
    ) -> list[SearchResult]:
        playwright, browser, context, page, bridge_proc = await self._launch(lang, ephemeral=ephemeral)
        try:
            if lang == "fa":
                url = (
                    f"https://www.google.com/search?q={quote(query)}"
                    f"&hl=fa&gl=ir&lr=lang_fa&cr=countryIR&num={min(max(num, 1), 10)}&pws=0"
                )
                pref = "hl=fa&gl=IR"
            else:
                url = (
                    f"https://www.google.com/search?q={quote(query)}"
                    f"&hl=en&gl=us&lr=lang_en&cr=countryUS&num={min(max(num, 1), 10)}&pws=0"
                )
                pref = "hl=en&gl=US"
            try:
                await context.add_cookies(
                    [
                        {
                            "name": "PREF",
                            "value": pref,
                            "domain": ".google.com",
                            "path": "/",
                        }
                    ]
                )
            except Exception:
                pass

            await page.goto(url, wait_until="domcontentloaded")
            await self._dismiss_consent(page)

            html = await page.content()
            blocked = self._looks_blocked(html, page_url=page.url or "")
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
                    if self._looks_blocked(html, page_url=page.url or ""):
                        raise RuntimeError(
                            "Google captcha/consent wall detected — "
                            "solve captcha with headed browser + persistent profile"
                        )
                    return []

            raw = await page.evaluate(
                """() => {
                  const out = [];
                  const seen = new Set();
                  const pushFrom = (h3) => {
                    if (!h3) return;
                    const a = h3.closest('a');
                    if (!a) return;
                    // Skip ads / nested duplicate h3s inside the same result card.
                    const root = a.closest('div.g, div[data-sokoban-container], div[data-hveid]') || a.parentElement;
                    if (root && root.closest && root.closest('#tads, #tadsb, [data-text-ad], .uEierd')) return;
                    if (root && root.getAttribute && root.getAttribute('data-agent-seo-seen') === '1') return;
                    if (root && root.setAttribute) root.setAttribute('data-agent-seo-seen', '1');
                    const href = (a.getAttribute('href') || a.href || '').trim();
                    if (!href || seen.has(href)) return;
                    seen.add(href);
                    const block = root || a.parentElement;
                    const cite = block && block.querySelector('cite');
                    const sn = block && block.querySelector('.VwiC3b, .IsZvec, .aCOpRe, span[style*="-webkit-line-clamp"]');
                    const title = (h3.innerText || '').trim();
                    if (!title) return;
                    out.push({
                      title,
                      href,
                      cite: (cite && cite.innerText || '').trim(),
                      snippet: (sn && sn.innerText || '').trim(),
                    });
                  };

                  // Document order under #rso / #search matches on-screen organic ranking best.
                  const scope = document.querySelector('#rso') || document.querySelector('#search') || document;
                  for (const h3 of scope.querySelectorAll('a h3')) {
                    pushFrom(h3);
                  }
                  return out;
                }"""
            )

            # Prefer real destinations by following /goto redirects (cite crumbs are often truncated).
            resolve_timeout = min(12000, max(4000, self.timeout_ms // 3))
            sem = asyncio.Semaphore(4)

            async def _dest(item: dict) -> str:
                raw_href = (item.get("href") or "").strip()
                cite = item.get("cite") or ""
                if _needs_google_resolve(raw_href):
                    async with sem:
                        resolved = await _resolve_google_destination(
                            context,
                            raw_href,
                            timeout_ms=resolve_timeout,
                        )
                    if resolved:
                        return resolved
                return _unwrap_google_href(raw_href, cite)

            destinations = await asyncio.gather(*[_dest(item) for item in raw])

            results: list[SearchResult] = []
            seen: set[str] = set()
            for item, href in zip(raw, destinations, strict=False):
                title = (item.get("title") or "").strip()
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
            await self._close(playwright, browser, context, bridge_proc)

    @staticmethod
    def _looks_blocked(html: str, page_url: str = "") -> bool:
        """Detect real Google sorry/captcha pages — not false positives in normal SERP HTML."""
        url = (page_url or "").lower()
        if "/sorry/" in url:
            return True
        blob = (html or "").lower()
        # Normal SERP pages embed enablejs /sorry/index in scripts — ignore when organic results exist.
        has_organic = 'id="rso"' in blob or "id='rso'" in blob or 'id="search"' in blob
        strong = (
            "our systems have detected unusual traffic",
            "detected unusual traffic from your computer network",
            "sorry, but your computer or network may be sending automated queries",
            "before you continue to google",
            "ترافیک غیرعادی",
            "درخواست غیرعادی",
        )
        if any(marker in blob for marker in strong):
            return True
        if has_organic:
            return False
        soft = ("g-recaptcha", "recaptcha", "nocaptcha", "captcha-form")
        return any(marker in blob for marker in soft)
