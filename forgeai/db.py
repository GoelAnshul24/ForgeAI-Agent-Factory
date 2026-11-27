"""SQLite run tracking: runs, optimizer iterations and per-iteration scores.

Artifacts themselves (requirements, configs, evals, reports) live as files under
`runs/<run_id>/`; this database indexes them and records progress/metrics.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id          TEXT PRIMARY KEY,
    brief       TEXT NOT NULL,
    docs_dir    TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'created',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    meta_json   TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS iterations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    iteration    INTEGER NOT NULL,
    config_path  TEXT,
    changes_json TEXT NOT NULL DEFAULT '[]',
    tokens       INTEGER NOT NULL DEFAULT 0,
    latency_s    REAL NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    UNIQUE (run_id, iteration)
);
CREATE TABLE IF NOT EXISTS scores (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    iteration   INTEGER NOT NULL,
    total       INTEGER NOT NULL,
    passed      INTEGER NOT NULL,
    pass_rate   REAL NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL,
    UNIQUE (run_id, iteration)
);
CREATE TABLE IF NOT EXISTS stages (
    run_id      TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    stage       TEXT NOT NULL,
    status      TEXT NOT NULL,
    started_at  TEXT,
    finished_at TEXT,
    seconds     REAL NOT NULL DEFAULT 0,
    llm_calls   INTEGER NOT NULL DEFAULT 0,
    error       TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (run_id, stage)
);
"""

RUN_STATUSES = frozenset({
    "created", "intake", "intake_done", "blocked", "generating", "generated", "evals_generated",
    "evaluating", "evaluated",
    "optimizing",
    "completed", "failed", "running", "budget_exhausted", "partial",
})
STAGE_STATUSES = frozenset({"pending", "running", "done", "failed", "skipped"})


def set_stage(conn: sqlite3.Connection, run_id: str, stage: str, status: str,
              seconds: float = 0.0, llm_calls: int = 0, error: str = "") -> None:
    """Insert or update one pipeline stage's status and timing."""
    if status not in STAGE_STATUSES:
        raise ValueError(f"unknown stage status {status!r}")
    ts = _now()
    with transaction(conn):
        conn.execute(
            "INSERT INTO stages (run_id, stage, status, started_at, finished_at, seconds, "
            "llm_calls, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(run_id, stage) DO UPDATE SET status=excluded.status, "
            "started_at=COALESCE(CASE WHEN excluded.status='running' THEN excluded.started_at END,"
            " stages.started_at), finished_at=excluded.finished_at, seconds=excluded.seconds, "
            "llm_calls=excluded.llm_calls, error=excluded.error",
            (run_id, stage, status, ts if status == "running" else None,
             ts if status in ("done", "failed", "skipped") else None, seconds, llm_calls, error))


def get_stages(conn: sqlite3.Connection, run_id: str) -> list[dict[str, Any]]:
    """All recorded stages of a run, in insertion order."""
    rows = conn.execute("SELECT stage, status, started_at, finished_at, seconds, llm_calls, error "
                        "FROM stages WHERE run_id = ? ORDER BY rowid", (run_id,)).fetchall()
    return [dict(r) for r in rows]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(db_path: Path | str) -> sqlite3.Connection:
    """Open (and initialise if needed) the ForgeAI database at `db_path`."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Commit on success, roll back on exception."""
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def new_run_id() -> str:
    """A sortable, unique run id like `20261127-101500-a1b2c3`."""
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


def create_run(
    conn: sqlite3.Connection,
    brief: str,
    docs_dir: str,
    meta: dict[str, Any] | None = None,
    run_id: str | None = None,
) -> str:
    """Insert a new run and return its id (generated unless `run_id` is given).

    Raises `sqlite3.IntegrityError` if `run_id` already exists.
    """
    run_id = run_id or new_run_id()
    ts = _now()
    with transaction(conn):
        conn.execute(
            "INSERT INTO runs (id, brief, docs_dir, status, created_at, updated_at, meta_json) "
            "VALUES (?, ?, ?, 'created', ?, ?, ?)",
            (run_id, brief, docs_dir, ts, ts, json.dumps(meta or {})),
        )
    return run_id


def update_run_status(conn: sqlite3.Connection, run_id: str, status: str) -> None:
    """Set a run's status. Raises `ValueError` for unknown status or run id."""
    if status not in RUN_STATUSES:
        raise ValueError(f"unknown status {status!r}; expected one of {sorted(RUN_STATUSES)}")
    with transaction(conn):
        cur = conn.execute(
            "UPDATE runs SET status = ?, updated_at = ? WHERE id = ?", (status, _now(), run_id)
        )
    if cur.rowcount == 0:
        raise ValueError(f"run {run_id!r} not found")


def get_run(conn: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    """Return a run as a dict (with parsed `meta`), or None if absent."""
    row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    out = dict(row)
    out["meta"] = json.loads(out.pop("meta_json"))
    return out


def list_runs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all runs, newest first (without meta)."""
    rows = conn.execute(
        "SELECT id, brief, status, created_at FROM runs ORDER BY created_at DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def record_iteration(
    conn: sqlite3.Connection,
    run_id: str,
    iteration: int,
    config_path: str | None = None,
    changes: list[dict[str, Any]] | None = None,
    tokens: int = 0,
    latency_s: float = 0.0,
) -> None:
    """Insert or replace the record for one optimizer iteration (0 = baseline)."""
    with transaction(conn):
        conn.execute(
            "INSERT OR REPLACE INTO iterations "
            "(run_id, iteration, config_path, changes_json, tokens, latency_s, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, iteration, config_path, json.dumps(changes or [], default=str),
             tokens, latency_s, _now()),
        )


def record_score(
    conn: sqlite3.Connection,
    run_id: str,
    iteration: int,
    total: int,
    passed: int,
    detail: dict[str, Any] | None = None,
) -> None:
    """Insert or replace the score for one iteration."""
    if total < 0 or passed < 0 or passed > total:
        raise ValueError(f"invalid score passed={passed} total={total}")
    rate = passed / total if total else 0.0
    with transaction(conn):
        conn.execute(
            "INSERT OR REPLACE INTO scores "
            "(run_id, iteration, total, passed, pass_rate, detail_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, iteration, total, passed, rate, json.dumps(detail or {}), _now()),
        )


def get_scores(conn: sqlite3.Connection, run_id: str) -> list[dict[str, Any]]:
    """Return per-iteration scores for a run, ordered by iteration."""
    rows = conn.execute(
        "SELECT iteration, total, passed, pass_rate, detail_json FROM scores "
        "WHERE run_id = ? ORDER BY iteration",
        (run_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["detail"] = json.loads(d.pop("detail_json"))
        out.append(d)
    return out


def get_iterations(conn: sqlite3.Connection, run_id: str) -> list[dict[str, Any]]:
    """Return iteration records for a run, ordered by iteration."""
    rows = conn.execute(
        "SELECT iteration, config_path, changes_json, tokens, latency_s FROM iterations "
        "WHERE run_id = ? ORDER BY iteration",
        (run_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["changes"] = json.loads(d.pop("changes_json"))
        out.append(d)
    return out
