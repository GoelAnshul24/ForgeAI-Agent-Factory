"""SQLite run-tracking helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from forgeai import db


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = db.connect(tmp_path / "sub" / "t.sqlite3")
    yield c
    c.close()


def test_create_and_get_run(conn: sqlite3.Connection) -> None:
    run_id = db.create_run(conn, "brief text", "docs/x", meta={"model": "m"})
    run = db.get_run(conn, run_id)
    assert run is not None
    assert run["status"] == "created" and run["meta"] == {"model": "m"}
    assert db.get_run(conn, "missing") is None
    assert [r["id"] for r in db.list_runs(conn)] == [run_id]


def test_update_status(conn: sqlite3.Connection) -> None:
    run_id = db.create_run(conn, "b", "d")
    db.update_run_status(conn, run_id, "evaluating")
    assert db.get_run(conn, run_id)["status"] == "evaluating"
    with pytest.raises(ValueError):
        db.update_run_status(conn, run_id, "dancing")
    with pytest.raises(ValueError):
        db.update_run_status(conn, "missing", "completed")


def test_iterations_and_scores(conn: sqlite3.Connection) -> None:
    run_id = db.create_run(conn, "b", "d")
    db.record_iteration(conn, run_id, 0, config_path="runs/x/agent.v0.json", tokens=100)
    db.record_iteration(conn, run_id, 1, changes=[{"what": "top_k 5->8"}], latency_s=2.5)
    db.record_score(conn, run_id, 1, total=20, passed=15)
    db.record_score(conn, run_id, 0, total=20, passed=12, detail={"answerable": 10})
    db.record_score(conn, run_id, 1, total=20, passed=16)  # replace

    scores = db.get_scores(conn, run_id)
    assert [s["iteration"] for s in scores] == [0, 1]
    assert scores[0]["pass_rate"] == pytest.approx(0.6) and scores[0]["detail"] == {"answerable": 10}
    assert scores[1]["passed"] == 16

    its = db.get_iterations(conn, run_id)
    assert its[1]["changes"] == [{"what": "top_k 5->8"}] and its[0]["tokens"] == 100


def test_invalid_score_rejected(conn: sqlite3.Connection) -> None:
    run_id = db.create_run(conn, "b", "d")
    with pytest.raises(ValueError):
        db.record_score(conn, run_id, 0, total=5, passed=6)


def test_foreign_key_enforced(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.record_iteration(conn, "no-such-run", 0)
