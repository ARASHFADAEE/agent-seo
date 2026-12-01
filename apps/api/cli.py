from __future__ import annotations

import asyncio
import json
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from packages.core.models import ResearchRun
from packages.core.storage import RunStorage
from packages.orchestrator.workflow import ResearchOrchestrator

app = typer.Typer(help="Agent SEO CLI")
console = Console()


@app.command("research")
def research(
    keyword: str = typer.Argument(..., help="Primary keyword / topic"),
    title: Optional[str] = typer.Option(
        None,
        "--title",
        help="Optional article/title intent",
    ),
    keyword_en: Optional[str] = typer.Option(
        None,
        "--keyword-en",
        help="Optional English keyword (auto-translated from FA if omitted)",
    ),
) -> None:
    """Run the phase-1 research workflow and print the result path."""

    async def _run() -> ResearchRun:
        orchestrator = ResearchOrchestrator()
        run = ResearchRun(keyword=keyword, title=title, keyword_en=keyword_en)
        return await orchestrator.execute(run)

    result = asyncio.run(_run())
    storage = RunStorage()
    path = storage.runs_dir / result.run_id / "result.json"

    table = Table(title="Research Run")
    table.add_column("Field")
    table.add_column("Value")
    table.add_row("run_id", result.run_id)
    table.add_row("status", result.status.value)
    table.add_row("fa_articles", str(len(result.articles.fa)))
    table.add_row("en_articles", str(len(result.articles.en)))
    table.add_row("errors", str(len(result.errors)))
    table.add_row("result", str(path))
    console.print(table)

    if result.errors:
        console.print("[yellow]Errors:[/yellow]")
        console.print(json.dumps([e.model_dump() for e in result.errors], ensure_ascii=False, indent=2))

    raise typer.Exit(code=0 if result.status.value == "completed" else 1)


@app.command("show")
def show(run_id: str) -> None:
    storage = RunStorage()
    run = storage.get_run(run_id)
    if not run:
        console.print(f"[red]Run not found:[/red] {run_id}")
        raise typer.Exit(code=1)
    console.print_json(run.model_dump_json())


if __name__ == "__main__":
    app()
