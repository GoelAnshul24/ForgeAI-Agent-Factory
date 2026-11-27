"""Step 10: full factory pipeline (mocked LLM, real embedder), resume, failure, budget, API + SSE."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from forgeai import db
from forgeai.config import get_settings
from forgeai.pipeline import FactoryOptions, STAGES, run_factory
from tests.fake_factory_llm import FactoryFakeLLM

DOCS = Path(__file__).parent / "fixtures" / "docs"
BRIEF = ("An assistant for visitors and staff of the research station that explains water "
         "recycling, power systems, quiet hours and visitor arrival rules.")
FAST = dict(eval_target=8, max_iterations=1, summarize_docs=False)


@pytest.fixture
def env(tmp_path: Path, monkeypatch) -> dict:
    s = get_settings()
    monkeypatch.setattr(s, "chroma_dir", tmp_path / "chroma")
    return {"runs": tmp_path / "runs", "db": tmp_path / "t.sqlite3"}


@pytest.fixture(scope="module")
def embedder_ready() -> None:
    from forgeai.docproc.indexer import get_embedder

    try:
        get_embedder().embed(["warm-up"])
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"embedding model unavailable: {exc}")


def _run(env: dict, run_id: str, llm=None, **opts):
    events: list[dict] = []
    res = run_factory(BRIEF, DOCS, run_id=run_id, options=FactoryOptions(**{**FAST, **opts}),
                      llm=llm or FactoryFakeLLM(), on_event=events.append,
                      runs_dir=env["runs"], db_path=env["db"])
    return res, events


def test_full_pipeline_writes_the_fixed_layout_and_resumes(env, embedder_ready) -> None:
    res, events = _run(env, "e2e")
    assert res.status == "completed", res.error
    d = res.run_dir
    for f in ("brief.txt", "inventory.json", "requirements.json", "requirements.md",
              "groundability.json", "agent_config.json", "agent_config.md", "evals.json",
              "evals.md", "eval_generation_log.json", "iter_0/scorecard.json",
              "iter_0/failures.json", "iterations.json", "iterations.md", "final_report.md",
              "logs/events.jsonl", "logs/pipeline.log"):
        assert (d / f).is_file(), f
    stages = {s["stage"]: s for s in res.stages}
    assert list(stages) == list(STAGES) and all(s["status"] == "done" for s in stages.values())
    assert all(s["seconds"] >= 0 for s in stages.values())
    assert [e["type"] for e in events][0] == "run_started" and events[-1]["type"] == "run_finished"
    assert "Final report" in (d / "final_report.md").read_text("utf-8")

    llm2 = FactoryFakeLLM()
    res2, events2 = _run(env, "e2e", llm=llm2)             # resume: nothing left to do
    assert res2.status == "completed" and llm2.n == 0
    assert sum(e["type"] == "stage_skipped" for e in events2) == len(STAGES)


def test_failed_stage_gives_partial_report_and_resume_continues(env, embedder_ready,
                                                                monkeypatch) -> None:
    import forgeai.generator as gen

    real = gen.run_generate
    monkeypatch.setattr(gen, "run_generate", lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("simulated generator crash")))
    res, events = _run(env, "crash")
    assert res.status == "failed" and "simulated generator crash" in res.error
    st = {s["stage"]: s["status"] for s in res.stages}
    assert st["intake"] == "done" and st["generate"] == "failed" and st["report"] == "skipped"
    report = (res.run_dir / "final_report.md").read_text("utf-8")
    assert "PARTIAL" in report and "simulated generator crash" in report
    conn = db.connect(env["db"])
    assert db.get_run(conn, "crash")["status"] == "failed"

    monkeypatch.setattr(gen, "run_generate", real)       # fix and resume
    llm = FactoryFakeLLM()
    res2, events2 = _run(env, "crash", llm=llm)
    assert res2.status == "completed"
    assert {"stage_skipped"} == {e["type"] for e in events2 if e.get("stage") == "intake"}


def test_budget_stops_cleanly(env, embedder_ready) -> None:
    res, events = _run(env, "budget", max_llm_calls=3)
    assert res.status == "budget_exhausted" and res.budget["exhausted"]
    assert "PARTIAL" in (res.run_dir / "final_report.md").read_text("utf-8")
    assert events[-1]["type"] == "run_finished" and events[-1]["status"] == "budget_exhausted"


def test_missing_docs_folder_is_a_clear_error(env) -> None:
    with pytest.raises(ValueError, match="document folder not found"):
        run_factory(BRIEF, env["runs"] / "nope", run_id="x", llm=FactoryFakeLLM(),
                    runs_dir=env["runs"], db_path=env["db"])


# --- API ----------------------------------------------------------------------------------------

def test_api_flow_with_sse(env, embedder_ready) -> None:
    from fastapi.testclient import TestClient

    from forgeai.api.app import create_app

    client = TestClient(create_app(env["runs"], env["db"], llm_factory=FactoryFakeLLM))
    assert client.post("/runs", json={"brief": "too short"}).status_code == 422
    r = client.post("/runs", json={"brief": BRIEF, "run_id": "api-run"})
    assert r.status_code == 201 and r.json()["run_id"] == "api-run"
    assert client.post("/runs", json={"brief": BRIEF, "run_id": "api-run"}).status_code == 409
    assert client.post("/runs/api-run/start").status_code == 409          # no documents yet

    bad = client.post("/runs/api-run/documents", files=[("files", ("x.exe", b"MZ", "x"))])
    assert bad.status_code == 415
    up = client.post("/runs/api-run/documents", files=[
        ("files", (p.name, p.read_bytes(), "text/plain")) for p in sorted(DOCS.iterdir())])
    assert up.status_code == 200 and len(up.json()["saved"]) == 3

    qs = client.get("/runs/api-run/questions").json()["questions"]
    assert qs and qs[0]["question"]
    assert client.post("/runs/api-run/answers", json={"answers": ["a", "b", "c", "d", "e"]}) \
        .status_code == 422
    assert client.post("/runs/api-run/answers", json={"answers": ["Visitors."]}).status_code == 200

    start = client.post("/runs/api-run/start", json={"eval_target": 8, "max_iterations": 1,
                                                     "summarize_docs": False})
    assert start.status_code == 202
    with client.stream("GET", "/runs/api-run/events") as stream:    # SSE until run_finished
        body = "".join(stream.iter_text())
    types = [json.loads(l[6:])["type"] for l in body.splitlines() if l.startswith("data: ")]
    assert types[0] == "run_started" and types[-1] == "run_finished"
    assert "stage_finished" in types and "event: stage_started" in body

    for _ in range(50):
        st = client.get("/runs/api-run/status").json()
        if not st["running"]:
            break
        time.sleep(0.1)
    assert st["status"] == "completed" and st["report_ready"]
    assert {s["stage"] for s in st["stages"]} == set(STAGES)
    req = json.loads((env["runs"] / "api-run" / "requirements.json").read_text("utf-8"))
    assert req["clarifying_qa"][0]["source"] == "answers_file"       # API answers were used

    files = [f["path"] for f in client.get("/runs/api-run/files").json()["files"]]
    assert "final_report.md" in files and "docs/station_handbook.md" in files
    rep = client.get("/runs/api-run/files/final_report.md")
    assert rep.status_code == 200 and "Final report" in rep.text
    assert client.get("/runs/api-run/files/../../t.sqlite3").status_code == 404
    assert client.get("/runs/bad id/status").status_code in (400, 404)

    c1 = client.post("/runs/api-run/chat", json={"message": "How is grey water recycled?"}).json()
    assert c1["session_id"] and "answer" in c1
    c2 = client.post("/runs/api-run/chat", json={"message": "And the power?",
                                                 "session_id": c1["session_id"]}).json()
    assert c2["session_id"] == c1["session_id"]
