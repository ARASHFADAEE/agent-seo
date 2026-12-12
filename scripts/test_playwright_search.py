"""Smoke-test headless SERP search.

Usage:
  python -m scripts.test_playwright_search "آوسبیلدونگ پرستاری آلمان"
  python -m scripts.test_playwright_search "nursing Ausbildung Germany" --lang en
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from packages.core.config import get_settings
from packages.core.playwright_search import PLAYWRIGHT_IMPORT_OK, PlaywrightSearchClient


async def main() -> int:
    parser = argparse.ArgumentParser(description="Test Playwright SERP search")
    parser.add_argument("query", nargs="?", default="آوسبیلدونگ پرستاری آلمان")
    parser.add_argument("--lang", choices=("fa", "en"), default="fa")
    parser.add_argument("--num", type=int, default=5)
    args = parser.parse_args()

    get_settings.cache_clear()
    settings = get_settings()
    print(
        json.dumps(
            {
                "playwright_import_ok": PLAYWRIGHT_IMPORT_OK,
                "playwright_enabled": settings.playwright_enabled,
                "engine": settings.playwright_engine,
                "proxy_en_configured": bool(settings.playwright_proxy_en),
                "lang": args.lang,
            },
            ensure_ascii=False,
        )
    )

    client = PlaywrightSearchClient(
        enabled=settings.playwright_enabled,
        headless=settings.playwright_headless,
        timeout_ms=settings.playwright_timeout_ms,
        max_concurrency=settings.playwright_max_concurrency,
        engine=settings.playwright_engine,
        channel=settings.playwright_channel,
        user_data_dir=settings.playwright_user_data_dir,
        user_data_dir_en=settings.playwright_user_data_dir_en,
        proxy_en=settings.playwright_proxy_en,
    )
    if not client.available:
        print("Playwright client unavailable — install with: pip install playwright && playwright install chromium", file=sys.stderr)
        return 1

    results = await client.search(args.query, lang=args.lang, num=args.num)
    print(json.dumps([item.model_dump() for item in results], ensure_ascii=False, indent=2))
    print(f"\ncount={len(results)}")
    return 0 if results else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
