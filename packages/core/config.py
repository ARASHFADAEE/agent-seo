from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_host: str = "127.0.0.1"
    app_port: int = 8000
    data_dir: Path = Path("./data")
    database_path: Path = Path("./data/agent_seo.db")
    log_level: str = "INFO"

    search_provider: Literal["auto", "searxng", "duckduckgo"] = "auto"
    searxng_base_url: str = "http://127.0.0.1:8080"
    search_results_per_lang: int = 10
    top_n_per_lang: int = 5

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
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    return settings
