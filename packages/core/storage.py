from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from packages.core.config import Settings, get_settings
from packages.core.models import ResearchRun, RunStatus


class RunStorage:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.db_path = self.settings.database_path
        self.runs_dir = self.settings.runs_dir
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    keyword TEXT NOT NULL,
                    title TEXT,
                    keyword_en TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(runs)").fetchall()
            }
            if "title" not in columns:
                conn.execute("ALTER TABLE runs ADD COLUMN title TEXT")
            conn.commit()

    def _run_path(self, run_id: str) -> Path:
        path = self.runs_dir / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_run(self, run: ResearchRun) -> ResearchRun:
        run.touch()
        payload = run.model_dump(mode="json")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (run_id, keyword, title, keyword_en, status, created_at, updated_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    keyword=excluded.keyword,
                    title=excluded.title,
                    keyword_en=excluded.keyword_en,
                    status=excluded.status,
                    updated_at=excluded.updated_at,
                    payload_json=excluded.payload_json
                """,
                (
                    run.run_id,
                    run.keyword,
                    run.title,
                    run.keyword_en,
                    run.status.value,
                    run.created_at.isoformat(),
                    run.updated_at.isoformat(),
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
            conn.commit()

        run_dir = self._run_path(run.run_id)
        (run_dir / "result.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return run

    def get_run(self, run_id: str) -> ResearchRun | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if not row:
            # Fallback to filesystem for resilience
            result_path = self.runs_dir / run_id / "result.json"
            if result_path.exists():
                return ResearchRun.model_validate_json(result_path.read_text(encoding="utf-8"))
            return None
        return ResearchRun.model_validate_json(row["payload_json"])

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT run_id, keyword, title, keyword_en, status, created_at, updated_at
                FROM runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_status(self, run_id: str, status: RunStatus) -> ResearchRun | None:
        run = self.get_run(run_id)
        if not run:
            return None
        run.status = status
        return self.save_run(run)

    def append_artifact(self, run_id: str, name: str, payload: Any) -> Path:
        path = self._run_path(run_id) / name
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path
