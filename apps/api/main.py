from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from packages.core.config import get_settings
from packages.core.models import CreateRunRequest, ResearchRun, RunStatus
from packages.core.storage import RunStorage
from packages.orchestrator.events import event_bus
from packages.orchestrator.workflow import ResearchOrchestrator, workflow_graph

settings = get_settings()
logging.basicConfig(level=settings.log_level)
logger = logging.getLogger("agent-seo.api")

app = FastAPI(title="Agent SEO", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list or ["*"],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

storage = RunStorage(settings)
orchestrator = ResearchOrchestrator(storage=storage, bus=event_bus)
_running_tasks: dict[str, asyncio.Task[Any]] = {}


@app.get("/")
async def root() -> dict[str, Any]:
    return {
        "name": "Agent SEO",
        "phase": 1,
        "docs": "/docs",
        "health": "/health",
        "workflow": "/workflow",
    }


@app.get("/health")
async def health() -> dict[str, Any]:
    from packages.core.config import get_settings
    from packages.core.playwright_search import PLAYWRIGHT_IMPORT_OK

    live = get_settings()
    return {
        "status": "ok",
        "search_provider": live.search_provider,
        "crawl_provider": live.crawl_provider,
        "playwright_enabled": live.playwright_enabled,
        "playwright_import_ok": PLAYWRIGHT_IMPORT_OK,
        "playwright_engine": live.playwright_engine,
        "playwright_proxy_en": bool(live.playwright_proxy_en),
        "data_dir": str(live.data_dir),
    }


@app.get("/workflow")
async def get_workflow() -> dict[str, Any]:
    return workflow_graph()


@app.get("/runs")
async def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    return storage.list_runs(limit=limit)


def _start_run_task(run: ResearchRun) -> asyncio.Task[Any]:
    async def _runner() -> None:
        try:
            await orchestrator.execute(run)
        except Exception:
            logger.exception("Run %s crashed", run.run_id)
        finally:
            _running_tasks.pop(run.run_id, None)

    task = asyncio.create_task(_runner())
    _running_tasks[run.run_id] = task
    return task


async def _sse_for_run(run_id: str, ensure_started: ResearchRun | None = None):
    if ensure_started is not None and run_id not in _running_tasks:
        if ensure_started.status in {RunStatus.pending, RunStatus.running}:
            _start_run_task(ensure_started)

    queue = await event_bus.subscribe(run_id)
    try:
        while True:
            event = await queue.get()
            if event is None:
                yield "event: end\ndata: {}\n\n"
                break
            payload = json.dumps(event.model_dump(mode="json"), ensure_ascii=False)
            yield f"event: {event.type}\ndata: {payload}\n\n"
            if event.type in {"run.completed", "run.failed"}:
                # Attach final run snapshot for serverless hosts without shared disk.
                final_run = storage.get_run(run_id)
                if final_run:
                    body = json.dumps(final_run.model_dump(mode="json"), ensure_ascii=False)
                    yield f"event: run.snapshot\ndata: {body}\n\n"
                yield "event: end\ndata: {}\n\n"
                break
    finally:
        await event_bus.unsubscribe(run_id, queue)


@app.post("/runs")
async def create_run(payload: CreateRunRequest) -> dict[str, Any]:
    keyword = payload.keyword.strip()
    keyword_en = payload.keyword_en.strip()
    if not keyword:
        raise HTTPException(status_code=400, detail="keyword is required")
    if not keyword_en:
        raise HTTPException(status_code=400, detail="keyword_en is required")

    title = (payload.title or "").strip() or None
    try:
        run = ResearchRun(
            keyword=keyword,
            keyword_en=keyword_en,
            title=title,
        )
        storage.save_run(run)
        _start_run_task(run)
        return {"run_id": run.run_id, "status": run.status.value}
    except Exception as exc:
        logger.exception("Failed to create run")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/runs/live")
async def live_run(
    keyword: str = Query(..., min_length=1),
    keyword_en: str = Query(..., min_length=1),
    title: str | None = None,
) -> StreamingResponse:
    """Create + execute + stream in one request (Vercel-friendly)."""
    clean_keyword = unquote(keyword).strip()
    clean_keyword_en = unquote(keyword_en).strip()
    clean_title = unquote(title).strip() if title else None
    if not clean_keyword:
        raise HTTPException(status_code=400, detail="keyword is required")
    if not clean_keyword_en:
        raise HTTPException(status_code=400, detail="keyword_en is required")

    run = ResearchRun(
        keyword=clean_keyword,
        keyword_en=clean_keyword_en,
        title=clean_title or None,
    )
    storage.save_run(run)

    return StreamingResponse(
        _sse_for_run(run.run_id, ensure_started=run),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Run-Id": run.run_id,
        },
    )


@app.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    run = storage.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="run not found")
    return run.model_dump(mode="json")


@app.get("/runs/{run_id}/events")
async def stream_events(run_id: str) -> StreamingResponse:
    run = storage.get_run(run_id)
    if not run and run_id not in _running_tasks:
        raise HTTPException(status_code=404, detail="run not found")

    return StreamingResponse(
        _sse_for_run(run_id, ensure_started=run),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str) -> dict[str, str]:
    task = _running_tasks.get(run_id)
    if not task:
        raise HTTPException(status_code=404, detail="running task not found")
    task.cancel()
    storage.update_status(run_id, RunStatus.failed)
    return {"status": "cancelled", "run_id": run_id}
