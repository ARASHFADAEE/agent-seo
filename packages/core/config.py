from __future__ import annotations

import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _is_serverless() -> bool:
    return os.getenv("VERCEL") == "1" or bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


def _default_data_dir() -> Path:
    """Prefer writable storage. On Vercel/serverless use /tmp."""
    configured = os.getenv("DATA_DIR")
    if configured:
        return Path(configured)
    if _is_serverless():
        return Path(tempfile.gettempdir()) / "agent-seo"
    local = Path("./data")
    try:
        local.mkdir(parents=True, exist_ok=True)
        probe = local / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return local
    except OSError:
        return Path(tempfile.gettempdir()) / "agent-seo"


def _default_playwright_enabled() -> bool:
    """Chromium headless works on VPS/Docker; skip on serverless by default."""
    raw = os.getenv("PLAYWRIGHT_ENABLED")
    if raw is not None:
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return not _is_serverless()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_host: str = "127.0.0.1"
    app_port: int = 8000
    data_dir: Path = Field(default_factory=_default_data_dir)
    database_path: Path | None = None
    log_level: str = "INFO"

    search_provider: Literal["auto", "playwright", "searxng", "duckduckgo", "google_cse"] = "auto"
    searxng_base_url: str = "http://127.0.0.1:8080"
    search_results_per_lang: int = 10
    top_n_per_lang: int = 5

    # Headless Chromium Google SERP. Prefer on VPS; off on Vercel.
    playwright_enabled: bool = Field(default_factory=_default_playwright_enabled)
    playwright_headless: bool = True
    playwright_timeout_ms: int = 45000
    playwright_max_concurrency: int = 1
    playwright_engine: Literal["google"] = "google"
    # Empty = bundled Chromium. Use "chrome" / "msedge" for a system browser.
    playwright_channel: str = ""
    # Persist cookies after solving Google captcha once (e.g. ./data/pw-profile).
    playwright_user_data_dir: str = ""
    # Optional SOCKS/HTTP proxy used ONLY for English Playwright Google SERP.
    # Example: socks5://user:pass@host:443
    playwright_proxy_en: str = ""
    # Separate profile for EN+proxy (defaults to {playwright_user_data_dir}-en).
    playwright_user_data_dir_en: str = ""

    crawl_concurrency: int = 3
    crawl_timeout_seconds: int = 45
    crawl_provider: Literal["auto", "crawl4ai", "http"] = "auto"

    google_cse_api_key: str = ""
    google_cse_cx: str = ""

    # Translation via One-API (Microsoft Translate)
    one_api_token: str = ""
    one_api_translate_url: str = "https://api.one-api.ir/translate/v1/microsoft/"

    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    if settings.database_path is None:
        settings.database_path = settings.data_dir / "agent_seo.db"
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    return settings
