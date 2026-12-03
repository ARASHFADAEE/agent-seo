from __future__ import annotations

import logging
from typing import Any

from packages.core.models import (
    WORKFLOW_EDGES,
    WORKFLOW_NODES,
    NodeStatus,
    ResearchRun,
    RunError,
    RunStatus,
    WorkflowEvent,
)
from packages.core.storage import RunStorage
from packages.core.translate import TranslateService
from packages.mcp_server.tools import ToolService
from packages.orchestrator.events import EventBus, event_bus

logger = logging.getLogger(__name__)


class ResearchOrchestrator:
    def __init__(
        self,
        tools: ToolService | None = None,
        storage: RunStorage | None = None,
        bus: EventBus | None = None,
        translator: TranslateService | None = None,
    ) -> None:
        self.tools = tools or ToolService()
        self.storage = storage or RunStorage()
        self.bus = bus or event_bus
        self.translator = translator or TranslateService()

    async def _emit(
        self,
        run: ResearchRun,
        event_type: str,
        *,
        node_id: str | None = None,
        edge_id: str | None = None,
        message: str | None = None,
        progress: float | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        event = WorkflowEvent(
            type=event_type,
            run_id=run.run_id,
            node_id=node_id,
            edge_id=edge_id,
            message=message,
            progress=progress,
            data=data or {},
        )
        await self.bus.publish(event)

    async def _set_node(self, run: ResearchRun, node_id: str, status: NodeStatus, message: str | None = None) -> None:
        run.node_states[node_id] = status
        event_type = {
            NodeStatus.running: "node.started",
            NodeStatus.succeeded: "node.succeeded",
            NodeStatus.failed: "node.failed",
            NodeStatus.skipped: "node.succeeded",
            NodeStatus.idle: "node.progress",
        }[status]
        await self._emit(run, event_type, node_id=node_id, message=message)
        if message:
            await self._emit(run, "log.append", node_id=node_id, message=message)

    async def _activate_edge(self, run: ResearchRun, source: str, target: str) -> None:
        edge_id = f"{source}->{target}"
        await self._emit(run, "edge.activated", edge_id=edge_id, data={"source": source, "target": target})

    async def execute(self, run: ResearchRun) -> ResearchRun:
        for node in WORKFLOW_NODES:
            run.node_states.setdefault(node, NodeStatus.idle)

        run.status = RunStatus.running
        self.storage.save_run(run)
        await self._emit(
            run,
            "run.created",
            message=f"Run created for '{run.keyword}'",
            data={"run_id": run.run_id, "keyword": run.keyword, "title": run.title},
        )

        try:
            # input
            await self._set_node(run, "input", NodeStatus.running, "دریافت کلمه کلیدی و عنوان")
            await self._emit(
                run,
                "node.progress",
                node_id="input",
                message="Keyword and title received",
                data={
                    "keyword": run.keyword,
                    "title": run.title,
                    "keyword_en": run.keyword_en,
                },
            )
            await self._set_node(run, "input", NodeStatus.succeeded, "ورودی آماده است")
            await self._activate_edge(run, "input", "analyze")

            # analyze (deterministic, LLM-ready hook)
            await self._set_node(run, "analyze", NodeStatus.running, "تحلیل هدف و آماده‌سازی کوئری‌ها")
            query_fa = run.keyword
            title = (run.title or "").strip() or None
            run.meta["title"] = title
            run.meta["queries"] = {"fa": query_fa, "en": run.keyword_en}
            await self._emit(
                run,
                "node.progress",
                node_id="analyze",
                message="Goal analyzed",
                data={"keyword": query_fa, "title": title},
            )
            await self._set_node(run, "analyze", NodeStatus.succeeded, "هدف مشخص شد")
            await self._activate_edge(run, "analyze", "translate")

            # translate FA → EN via One-API Microsoft Translate when needed
            await self._set_node(run, "translate", NodeStatus.running, "ترجمه فارسی به انگلیسی")
            translation = await self.translator.ensure_english_keyword(query_fa, run.keyword_en)
            query_en = translation["text"]
            # Enrich thin/ambiguous EN queries for better SERP coverage.
            q_fa_l = query_fa.lower()
            q_en_l = query_en.lower()
            if any(token in query_fa for token in ("آوسبیلدونگ", "اوسبیلدونگ", "آسبیلدونگ")):
                if "germany" not in q_en_l and "deutschland" not in q_en_l:
                    query_en = f"{query_en} Germany".strip()
                if "nursing" in q_en_l or "پرستار" in query_fa:
                    if "pflege" not in q_en_l:
                        query_en = f"{query_en} Pflege".strip()
            run.keyword_en = query_en
            run.meta["translation"] = translation
            run.meta["queries"] = {"fa": query_fa, "en": query_en}
            self.storage.save_run(run)
            self.storage.append_artifact(run.run_id, "translation.json", translation)
            await self._emit(
                run,
                "node.progress",
                node_id="translate",
                message=f"EN: {query_en}",
                data=translation,
            )
            await self._set_node(
                run,
                "translate",
                NodeStatus.succeeded,
                f"ترجمه شد با {translation.get('provider')}",
            )
            await self._activate_edge(run, "translate", "search_fa")

            # search_fa
            await self._set_node(run, "search_fa", NodeStatus.running, f"جستجوی فارسی: {query_fa}")
            fa_raw = await self.tools.search_web(query_fa, lang="fa")
            self.storage.append_artifact(run.run_id, "search_fa.json", fa_raw)
            await self._emit(
                run,
                "node.progress",
                node_id="search_fa",
                progress=1.0,
                message=f"{len(fa_raw)} نتیجه فارسی",
                data={"count": len(fa_raw)},
            )
            await self._set_node(run, "search_fa", NodeStatus.succeeded, f"{len(fa_raw)} نتیجه فارسی")
            if not fa_raw:
                run.errors.append(
                    RunError(
                        stage="search_fa",
                        message=f"هیچ نتیجه‌ای برای کوئری فارسی پیدا نشد: {query_fa}",
                    )
                )
            await self._activate_edge(run, "search_fa", "search_en")

            # search_en
            await self._set_node(run, "search_en", NodeStatus.running, f"جستجوی انگلیسی: {query_en}")
            en_raw = await self.tools.search_web(query_en, lang="en")
            self.storage.append_artifact(run.run_id, "search_en.json", en_raw)
            await self._emit(
                run,
                "node.progress",
                node_id="search_en",
                progress=1.0,
                message=f"{len(en_raw)} نتیجه انگلیسی",
                data={"count": len(en_raw)},
            )
            await self._set_node(run, "search_en", NodeStatus.succeeded, f"{len(en_raw)} نتیجه انگلیسی")
            if not en_raw:
                run.errors.append(
                    RunError(
                        stage="search_en",
                        message=f"هیچ نتیجه‌ای برای کوئری انگلیسی پیدا نشد: {query_en}",
                    )
                )
            await self._activate_edge(run, "search_en", "select")

            # select
            await self._set_node(run, "select", NodeStatus.running, "انتخاب Top-5 برای هر زبان")
            fa_selected = self.tools.select_top_results(fa_raw, lang="fa", limit=5)
            en_selected = self.tools.select_top_results(en_raw, lang="en", limit=5)
            selected = {"fa": fa_selected, "en": en_selected}
            self.storage.append_artifact(run.run_id, "selected.json", selected)
            await self._emit(
                run,
                "node.progress",
                node_id="select",
                message="Selected top results",
                data={"fa": len(fa_selected), "en": len(en_selected)},
            )
            await self._set_node(
                run,
                "select",
                NodeStatus.succeeded,
                f"انتخاب شد: FA={len(fa_selected)} / EN={len(en_selected)}",
            )
            await self._activate_edge(run, "select", "crawl")

            # crawl + extract combined for efficiency, but nodes reported separately
            await self._set_node(run, "crawl", NodeStatus.running, "شروع کرال صفحات")
            from packages.core.models import SearchResult

            selected_models = [SearchResult.model_validate(item) for item in fa_selected + en_selected]
            articles, crawl_errors = await self.tools.crawl.crawl_and_extract(selected_models)
            for err in crawl_errors:
                run.errors.append(RunError(**err))
                await self._emit(
                    run,
                    "log.append",
                    node_id="crawl",
                    message=f"Crawl warning: {err.get('url')} → {err.get('message')}",
                )
            await self._set_node(run, "crawl", NodeStatus.succeeded, f"کرال انجام شد ({len(articles)} صفحه)")
            await self._activate_edge(run, "crawl", "extract")

            await self._set_node(run, "extract", NodeStatus.running, "استخراج title/description/h1-h6")
            fa_articles = [a for a in articles if a.lang == "fa"]
            en_articles = [a for a in articles if a.lang == "en"]
            run.articles.fa = fa_articles
            run.articles.en = en_articles
            self.storage.append_artifact(
                run.run_id,
                "articles.json",
                {
                    "fa": [a.model_dump(mode="json") for a in fa_articles],
                    "en": [a.model_dump(mode="json") for a in en_articles],
                },
            )
            await self._set_node(
                run,
                "extract",
                NodeStatus.succeeded,
                f"استخراج شد: FA={len(fa_articles)} / EN={len(en_articles)}",
            )
            await self._activate_edge(run, "extract", "store")

            # store
            await self._set_node(run, "store", NodeStatus.running, "ذخیره SQLite + JSON")
            run.status = RunStatus.completed
            saved = self.storage.save_run(run)
            await self._set_node(run, "store", NodeStatus.succeeded, "ذخیره شد")
            await self._activate_edge(run, "store", "done")

            await self._set_node(run, "done", NodeStatus.running, "جمع‌بندی")
            await self._set_node(run, "done", NodeStatus.succeeded, "پایان موفق")
            await self._emit(
                run,
                "run.completed",
                message="Research completed",
                data={
                    "fa": len(saved.articles.fa),
                    "en": len(saved.articles.en),
                    "errors": len(saved.errors),
                },
            )
            await self.bus.close(run.run_id)
            return saved
        except Exception as exc:
            logger.exception("Run %s failed", run.run_id)
            run.status = RunStatus.failed
            run.errors.append(RunError(stage="orchestrator", message=str(exc)))
            # mark current running node as failed if any
            for node_id, status in list(run.node_states.items()):
                if status == NodeStatus.running:
                    await self._set_node(run, node_id, NodeStatus.failed, str(exc))
            self.storage.save_run(run)
            await self._emit(run, "run.failed", message=str(exc))
            await self.bus.close(run.run_id)
            return run


def workflow_graph() -> dict[str, Any]:
    return {
        "nodes": [{"id": node_id, "label": node_id} for node_id in WORKFLOW_NODES],
        "edges": [
            {"id": f"{source}->{target}", "source": source, "target": target}
            for source, target in WORKFLOW_EDGES
        ],
    }
