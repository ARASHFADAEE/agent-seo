from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RunStatus(str, Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


class NodeStatus(str, Enum):
    idle = "idle"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str = ""
    rank: int
    lang: Literal["fa", "en"]
    source: str = "search"


class Headings(BaseModel):
    h1: list[str] = Field(default_factory=list)
    h2: list[str] = Field(default_factory=list)
    h3: list[str] = Field(default_factory=list)
    h4: list[str] = Field(default_factory=list)
    h5: list[str] = Field(default_factory=list)
    h6: list[str] = Field(default_factory=list)


class Article(BaseModel):
    url: str
    lang: Literal["fa", "en"]
    rank: int
    title: str = ""
    description: str = ""
    headings: Headings = Field(default_factory=Headings)
    crawled_at: datetime = Field(default_factory=utc_now)
    source_title: str = ""
    source_snippet: str = ""


class RunError(BaseModel):
    stage: str
    message: str
    url: str | None = None


class ArticlesByLang(BaseModel):
    fa: list[Article] = Field(default_factory=list)
    en: list[Article] = Field(default_factory=list)


class ResearchRun(BaseModel):
    run_id: str = Field(default_factory=lambda: str(uuid4()))
    keyword: str
    title: str | None = None
    keyword_en: str | None = None
    status: RunStatus = RunStatus.pending
    articles: ArticlesByLang = Field(default_factory=ArticlesByLang)
    errors: list[RunError] = Field(default_factory=list)
    node_states: dict[str, NodeStatus] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    meta: dict[str, Any] = Field(default_factory=dict)

    def touch(self) -> None:
        self.updated_at = utc_now()


class WorkflowEvent(BaseModel):
    type: str
    run_id: str
    ts: datetime = Field(default_factory=utc_now)
    node_id: str | None = None
    edge_id: str | None = None
    message: str | None = None
    progress: float | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class CreateRunRequest(BaseModel):
    keyword: str
    title: str | None = None
    keyword_en: str | None = None


WORKFLOW_NODES = [
    "input",
    "analyze",
    "translate",
    "search_fa",
    "search_en",
    "select",
    "crawl",
    "extract",
    "store",
    "done",
]

WORKFLOW_EDGES = [
    ("input", "analyze"),
    ("analyze", "translate"),
    ("translate", "search_fa"),
    ("search_fa", "search_en"),
    ("search_en", "select"),
    ("select", "crawl"),
    ("crawl", "extract"),
    ("extract", "store"),
    ("store", "done"),
]
