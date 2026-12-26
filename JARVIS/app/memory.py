"""Local SQLite persistence for JARVIS repair runs, candidates, and approvals."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import load_settings


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MemoryStore:
    """Lightweight local SQLite store for repair run records."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or load_settings().sqlite_db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS repair_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    provider TEXT,
                    model TEXT,
                    target_file TEXT NOT NULL,
                    baseline_status TEXT,
                    selected_candidate_id TEXT,
                    approved_candidate_id TEXT,
                    export_files_json TEXT,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_run(self, run: dict[str, Any]) -> None:
        """Insert or update a repair run record."""
        export_files = run.get("export_files")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO repair_runs (
                    run_id, created_at, status, provider, model, target_file,
                    baseline_status, selected_candidate_id, approved_candidate_id,
                    export_files_json, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status = excluded.status,
                    selected_candidate_id = excluded.selected_candidate_id,
                    approved_candidate_id = excluded.approved_candidate_id,
                    export_files_json = excluded.export_files_json,
                    payload_json = excluded.payload_json
                """,
                (
                    run["run_id"],
                    run.get("created_at") or _utc_now(),
                    run["status"],
                    run.get("provider"),
                    run.get("model"),
                    run.get("target_file", "calculator.py"),
                    (run.get("baseline") or {}).get("status"),
                    run.get("selected_candidate_id"),
                    run.get("approved_candidate_id"),
                    json.dumps(export_files) if export_files is not None else None,
                    json.dumps(run),
                ),
            )
            conn.commit()

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """Fetch a single repair run payload by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM repair_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if not row:
            return None
        return json.loads(row["payload_json"])

    def list_runs(self, limit: int = 30) -> list[dict[str, Any]]:
        """List recent repair runs (compact summary)."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT run_id, created_at, status, provider, model, target_file,
                       baseline_status, selected_candidate_id, approved_candidate_id,
                       export_files_json
                FROM repair_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        items: list[dict[str, Any]] = []
        for row in rows:
            export_files = json.loads(row["export_files_json"]) if row["export_files_json"] else None
            items.append(
                {
                    "run_id": row["run_id"],
                    "created_at": row["created_at"],
                    "status": row["status"],
                    "provider": row["provider"],
                    "model": row["model"],
                    "target_file": row["target_file"],
                    "baseline_status": row["baseline_status"],
                    "selected_candidate_id": row["selected_candidate_id"],
                    "approved_candidate_id": row["approved_candidate_id"],
                    "export_files": export_files,
                }
            )
        return items
