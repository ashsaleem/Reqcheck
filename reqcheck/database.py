"""SQLite storage for analysis history.

One table, `runs`. Each row keeps:
  - the analysis result (as JSON)
  - the original uploaded file (so we can rebuild the improved document later)
  - the reference text (PRD mode), so re-verification still works after a restart
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing

from . import config
from .models import AnalysisResult


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                mode TEXT NOT NULL,
                filename TEXT NOT NULL,
                reference_name TEXT DEFAULT '',
                result_json TEXT NOT NULL,
                file_bytes BLOB,
                reference_text TEXT DEFAULT ''
            )"""
        )


def save_run(result: AnalysisResult, file_bytes: bytes, reference_text: str = "") -> int:
    with closing(_connect()) as conn, conn:
        cursor = conn.execute(
            "INSERT INTO runs (created_at, mode, filename, reference_name, result_json, file_bytes, reference_text) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (result.created_at, result.mode, result.filename, result.reference_name,
             json.dumps(result.to_dict()), file_bytes, reference_text),
        )
        result.run_id = cursor.lastrowid
        # store the id inside the JSON as well
        conn.execute("UPDATE runs SET result_json = ? WHERE id = ?",
                     (json.dumps(result.to_dict()), result.run_id))
        return result.run_id


def update_run(result: AnalysisResult) -> None:
    """Save changed decisions / verification for an existing run."""
    if result.run_id is None:
        return
    with closing(_connect()) as conn, conn:
        conn.execute("UPDATE runs SET result_json = ? WHERE id = ?",
                     (json.dumps(result.to_dict()), result.run_id))


def list_runs() -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT id, created_at, mode, filename, reference_name, result_json FROM runs ORDER BY id DESC"
        ).fetchall()
    runs = []
    for row in rows:
        data = json.loads(row["result_json"])
        runs.append({
            "id": row["id"], "created_at": row["created_at"], "mode": row["mode"],
            "filename": row["filename"], "reference": row["reference_name"],
            "findings": len(data.get("findings", [])),
            "verified": bool(data.get("verification")),
        })
    return runs


def load_run(run_id: int) -> tuple[AnalysisResult, bytes, str] | None:
    with closing(_connect()) as conn:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    result = AnalysisResult.from_dict(json.loads(row["result_json"]))
    result.run_id = row["id"]
    return result, row["file_bytes"] or b"", row["reference_text"] or ""


def delete_run(run_id: int) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
