#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from packages.core.models import ResearchRun
from packages.core.storage import RunStorage
from packages.orchestrator.workflow import ResearchOrchestrator


async def main() -> int:
    keyword = "هزینه باز سازی خانه"
    keyword_en = "The cost of rebuilding the house"
    orchestrator = ResearchOrchestrator()
    run = ResearchRun(keyword=keyword, keyword_en=keyword_en)
    result = await orchestrator.execute(run)
    storage = RunStorage()
    path = storage.runs_dir / result.run_id / "result.json"
    print(
        json.dumps(
            {
                "run_id": result.run_id,
                "status": result.status.value,
                "fa": len(result.articles.fa),
                "en": len(result.articles.en),
                "errors": len(result.errors),
                "result_path": str(path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result.status.value == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
