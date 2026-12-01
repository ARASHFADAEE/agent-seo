from __future__ import annotations

import logging
import re

import httpx

from packages.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class TranslateError(RuntimeError):
    pass


_PERSIAN_RE = re.compile(r"[\u0600-\u06FF]")


def looks_persian(text: str) -> bool:
    return bool(_PERSIAN_RE.search(text or ""))


class TranslateService:
    """Translation via One-API Microsoft Translate endpoint."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def translate(
        self,
        text: str,
        *,
        source: str = "fa",
        target: str = "en",
    ) -> dict[str, str]:
        cleaned = (text or "").strip()
        if not cleaned:
            raise TranslateError("empty text")

        token = (self.settings.one_api_token or "").strip()
        if not token:
            raise TranslateError("ONE_API_TOKEN is not set in .env")

        headers = {
            "one-api-token": token,
            "Content-Type": "application/json",
        }
        body = {
            "source": source,
            "target": target,
            "text": cleaned,
        }

        transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0")
        async with httpx.AsyncClient(timeout=20.0, transport=transport) as client:
            response = await client.post(
                self.settings.one_api_translate_url,
                headers=headers,
                json=body,
            )
            response.raise_for_status()
            payload = response.json()

        status = payload.get("status")
        translated = (payload.get("result") or "").strip()
        if status != 200 or not translated:
            raise TranslateError(f"One-API translate failed: {payload}")

        return {
            "text": translated,
            "provider": "one_api_microsoft",
            "source": source,
            "target": target,
        }

    async def ensure_english_keyword(self, keyword: str, keyword_en: str | None = None) -> dict[str, str]:
        if keyword_en and keyword_en.strip():
            return {
                "text": keyword_en.strip(),
                "provider": "user_provided",
                "source": "manual",
                "target": "en",
            }
        if not looks_persian(keyword):
            return {
                "text": keyword.strip(),
                "provider": "passthrough",
                "source": "same",
                "target": "en",
            }
        return await self.translate(keyword, source="fa", target="en")
