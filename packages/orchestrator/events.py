from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

from packages.core.models import WorkflowEvent


class EventBus:
    def __init__(self) -> None:
        self._queues: dict[str, list[asyncio.Queue[WorkflowEvent | None]]] = defaultdict(list)
        self._history: dict[str, list[WorkflowEvent]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def publish(self, event: WorkflowEvent) -> None:
        async with self._lock:
            self._history[event.run_id].append(event)
            subscribers = list(self._queues.get(event.run_id, []))
        for queue in subscribers:
            await queue.put(event)

    async def subscribe(self, run_id: str) -> asyncio.Queue[WorkflowEvent | None]:
        queue: asyncio.Queue[WorkflowEvent | None] = asyncio.Queue()
        async with self._lock:
            for event in self._history.get(run_id, []):
                await queue.put(event)
            self._queues[run_id].append(queue)
        return queue

    async def unsubscribe(self, run_id: str, queue: asyncio.Queue[WorkflowEvent | None]) -> None:
        async with self._lock:
            listeners = self._queues.get(run_id, [])
            if queue in listeners:
                listeners.remove(queue)

    async def close(self, run_id: str) -> None:
        async with self._lock:
            listeners = list(self._queues.get(run_id, []))
        for queue in listeners:
            await queue.put(None)

    def history(self, run_id: str) -> list[dict[str, Any]]:
        return [event.model_dump(mode="json") for event in self._history.get(run_id, [])]


event_bus = EventBus()
