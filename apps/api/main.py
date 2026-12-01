from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException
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
    allow_origins=settings.cors_origin_list,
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
    return {
        "status": "ok",
        "search_provider": settings.search_provider,
        "crawl_provider": settings.crawl_provider,
    }


@app.get("/workflow")
async def get_workflow() -> dict[str, Any]:
    return workflow_graph()


@app.get("/runs")
async def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    return storage.list_runs(limit=limit)


@app.post("/runs")
async def create_run(payload: CreateRunRequest, background: BackgroundTasks) -> dict[str, Any]:
    keyword = payload.keyword.strip()
    if not keyword:
        raise HTTPException(status_code=400, detail="keyword is required")

    title = (payload.title or "").strip() or None
    run = ResearchRun(
        keyword=keyword,
        title=title,
        keyword_en=(payload.keyword_en or None),
    )
    storage.save_run(run)

    async def _runner() -> None:
        try:
            await orchestrator.execute(run)
        finally:
            _running_tasks.pop(run.run_id, None)

    task = asyncio.create_task(_runner())
    _running_tasks[run.run_id] = task
    return {"run_id": run.run_id, "status": run.status.value}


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

    async def event_generator():
        queue = await event_bus.subscribe(run_id)
        try:
            # If run already finished before subscribe completed history drain,
            # still keep connection until sentinel/close.
            while True:
                event = await queue.get()
                if event is None:
                    yield "event: end\ndata: {}\n\n"
                    break
                payload = json.dumps(event.model_dump(mode="json"), ensure_ascii=False)
                yield f"event: {event.type}\ndata: {payload}\n\n"
                if event.type in {"run.completed", "run.failed"}:
                    yield "event: end\ndata: {}\n\n"
                    break
        finally:
            await event_bus.unsubscribe(run_id, queue)

    return StreamingResponse(
        event_generator(),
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
