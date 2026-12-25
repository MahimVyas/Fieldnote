"""Persistent SQLite storage for research runs (WAL mode, atomic, thread-safe)."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .models import ResearchRun, ResearchRunSummary


class RunStore:
    def __init__(self, db_path: Path, max_runs: int = 300) -> None:
        self.db_path = db_path
        self.max_runs = max_runs
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    question TEXT NOT NULL,
                    status TEXT NOT NULL,
                    depth TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    payload_json TEXT NOT NULL
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_runs_created_at ON runs(created_at DESC);"
            )
            conn.commit()

    def save(self, run: ResearchRun) -> None:
        payload = run.model_dump_json()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (id, question, status, depth, created_at, completed_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = excluded.status,
                    completed_at = excluded.completed_at,
                    payload_json = excluded.payload_json;
                """,
                (
                    run.id,
                    run.question,
                    run.status,
                    run.depth,
                    run.created_at,
                    run.completed_at,
                    payload,
                ),
            )
            conn.execute(
                """
                DELETE FROM runs WHERE id NOT IN (
                    SELECT id FROM runs ORDER BY created_at DESC LIMIT ?
                );
                """,
                (self.max_runs,),
            )
            conn.commit()

    def get(self, run_id: str) -> ResearchRun | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM runs WHERE id = ?;", (run_id,)
            ).fetchone()
        if not row:
            return None
        return ResearchRun.model_validate_json(row["payload_json"])

    def list_summaries(self, limit: int = 100) -> list[ResearchRunSummary]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM runs ORDER BY created_at DESC LIMIT ?;",
                (limit,),
            ).fetchall()
        summaries: list[ResearchRunSummary] = []
        for row in rows:
            try:
                data = json.loads(row["payload_json"])
                sources = data.get("sources") or []
                brief = data.get("brief") or {}
                summaries.append(
                    ResearchRunSummary(
                        id=data["id"],
                        question=data["question"],
                        status=data["status"],
                        depth=data.get("depth", "thorough"),
                        requested_sources=data.get("requested_sources", []),
                        source_count=len(sources),
                        pdf_count=sum(1 for s in sources if s.get("pdf_url")),
                        youtube_count=sum(1 for s in sources if s.get("kind") == "youtube"),
                        synthesis_engine=brief.get("synthesis_engine"),
                        created_at=data["created_at"],
                        completed_at=data.get("completed_at"),
                    )
                )
            except Exception:
                continue
        return summaries

    def delete(self, run_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM runs WHERE id = ?;", (run_id,))
            conn.commit()
            return cur.rowcount > 0

    def count(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM runs;").fetchone()
            return int(row["cnt"]) if row else 0
