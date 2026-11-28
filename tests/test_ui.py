"""Streamlit UI: adapter functions and headless page smoke tests (no LLM, no network).

The demo assertions compare the UI's numbers with the committed artifacts themselves, so they
stay correct if the demos are ever re-run.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from forgeai.config import PROJECT_ROOT  # noqa: E402
from forgeai.ui import backend as B  # noqa: E402

DEMOS = PROJECT_ROOT / "demos"
FIX = Path(__file__).parent / "fixtures"


def _iterations(name: str) -> dict:
    return json.loads((DEMOS / name / "run" / "iterations.json").read_text("utf-8"))


# --- imports and discovery --------------------------------------------------------------------

def test_ui_modules_import() -> None:
    from forgeai.ui import views

    assert callable(views.overview_page) and callable(views.render_summary)


def test_demos_are_discovered_first() -> None:
    runs = B.list_all_runs()
    demos = [r for r in runs if r.is_demo]
    assert {r.key for r in demos} >= {"demo:hr", "demo:procurement"}
    assert runs[: len(demos)] == demos


@pytest.mark.parametrize("name", ["hr", "procurement"])
def test_demo_summary_matches_committed_artifacts(name: str) -> None:
    ref = next(r for r in B.list_demos() if r.key == f"demo:{name}")
    s = B.load_summary(ref.path)
    its = _iterations(name)
    evals = json.loads((ref.path / "evals.json").read_text("utf-8"))
    assert s.status == "completed" and s.has_report
    assert s.eval_count == len(evals["cases"]) >= 20
    assert (s.final["passed"], s.final["total"]) == (its["final"]["passed"],
                                                     its["final"]["total"])
    assert s.baseline["passed"] == its["baseline"]["passed"]
    assert B.pass_rate(s.scorecard) == pytest.approx(its["final"]["passed"]
                                                     / its["final"]["total"])
    assert len(s.iterations) == len(its["entries"])
    assert [i.accepted for i in s.iterations] == [e["accepted"] for e in its["entries"]]
    assert sorted(f.case_id for f in s.failed) == sorted(its["final_failures"])
    assert all(f.category for f in s.failed)          # deterministic classifier, no LLM
    assert s.config_is_final and s.agent_name
    assert s.requirements["must_answer_topics"]
    assert len(s.tool_decisions) == 4                 # one reasoned decision per registry tool


def test_procurement_tools_and_hr_tools() -> None:
    hr = B.load_summary(DEMOS / "hr" / "run", classify=False)
    pr = B.load_summary(DEMOS / "procurement" / "run", classify=False)
    cfg = json.loads((DEMOS / "procurement" / "run" / "final_agent_config.json").read_text("utf-8"))
    assert pr.tools == cfg["tools"] and "csv_lookup" in pr.tools
    assert hr.tools == json.loads((DEMOS / "hr" / "run" / "final_agent_config.json")
                                  .read_text("utf-8"))["tools"]


def test_capability_evidence_reads_disk(tmp_path: Path) -> None:
    rows = B.capability_evidence(B.list_demos())
    assert rows and all(r["ok"] for r in rows)
    empty = B.RunRef(key="run:x", label="x", kind="run", path=tmp_path)
    assert not any(r["ok"] for r in B.capability_evidence([empty]))


def test_final_agent_config_is_preferred(tmp_path: Path) -> None:
    assert B.agent_config_path(tmp_path) is None
    (tmp_path / "agent_config.json").write_text("{}", "utf-8")
    assert B.agent_config_path(tmp_path).name == "agent_config.json"
    (tmp_path / "final_agent_config.json").write_text("{}", "utf-8")
    assert B.agent_config_path(tmp_path).name == "final_agent_config.json"
    assert B.agent_config_path(DEMOS / "hr" / "run").name == "final_agent_config.json"


# --- safe artifact access ---------------------------------------------------------------------

def test_safe_artifact_paths(tmp_path: Path) -> None:
    run = tmp_path / "run"
    (run / "iter_0").mkdir(parents=True)
    (run / "final_report.md").write_text("# ok", "utf-8")
    (run / "iter_0" / "scorecard.md").write_text("score", "utf-8")
    (run / "docs.pdf").write_bytes(b"%PDF")
    (tmp_path / "secret.txt").write_text("nope", "utf-8")
    assert B.read_artifact(run, "final_report.md") == "# ok"
    assert B.read_artifact(run, "iter_0/scorecard.md") == "score"
    for bad in ["../secret.txt", "iter_0/../../secret.txt", str(tmp_path / "secret.txt"),
                "missing.md", "docs.pdf", "", "a\x00b"]:
        with pytest.raises(B.ArtifactError):
            B.read_artifact(run, bad)
    listed = B.list_artifacts(run)
    assert listed[0] == "final_report.md" and "docs.pdf" not in listed


def test_list_local_runs_skips_internal_folders(tmp_path: Path) -> None:
    for name in ("r1", "_archive", "chroma"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "brief.txt").write_text("b", "utf-8")
    (tmp_path / "no-brief").mkdir()
    assert [r.label for r in B.list_local_runs(tmp_path)] == ["r1"]


# --- factory adapter --------------------------------------------------------------------------

BRIEF = "Answer staff questions about the station's water systems and supplies."


def test_prepare_run_validates_uploads(tmp_path: Path) -> None:
    d = B.prepare_run(BRIEF, [("notes.md", b"# Water\nTank A holds 500 L."),
                              ("sub/../table.csv", b"a,b\n1,2\n")], run_id="ui-1",
                      runs_dir=tmp_path)
    assert (d / "brief.txt").read_text("utf-8").strip() == BRIEF
    assert sorted(p.name for p in (d / "docs").iterdir()) == ["notes.md", "table.csv"]
    cases = [("short", [("a.md", b"x")], "ui-2"), (BRIEF, [], "ui-3"),
             (BRIEF, [("evil.exe", b"x")], "ui-4"), (BRIEF, [(".hidden.md", b"x")], "ui-5"),
             (BRIEF, [("a.md", b"")], "ui-6"), (BRIEF, [("a.md", b"x"), ("A.md", b"y")], "ui-7"),
             (BRIEF, [("a.md", b"x")], "../escape"), (BRIEF, [("a.md", b"x")], "ui-1")]
    for brief, files, rid in cases:
        with pytest.raises(ValueError):
            B.prepare_run(brief, files, run_id=rid, runs_dir=tmp_path)
    assert not (tmp_path / "ui-2").exists() and not (tmp_path.parent / "escape").exists()


def test_start_factory_calls_the_existing_pipeline(tmp_path: Path) -> None:
    d = B.prepare_run(BRIEF, [("notes.md", b"# Water\nTank A holds 500 L.")], run_id="ui-run",
                      runs_dir=tmp_path)
    seen = {}
    gate = threading.Event()

    def fake_run_factory(brief, docs, run_id, options, llm, runs_dir, db_path):
        seen.update(brief=brief, docs=docs, run_id=run_id, options=options, runs_dir=runs_dir)
        gate.wait(5)

    t = B.start_factory(d, B.FactorySettings(eval_target=8, max_iterations=1),
                        runner=fake_run_factory)
    assert B.is_running("ui-run")
    with pytest.raises(RuntimeError):
        B.start_factory(d, runner=fake_run_factory)     # one worker per run
    gate.set()
    t.join(5)
    assert not B.is_running("ui-run")
    assert seen["run_id"] == "ui-run" and seen["docs"] == d / "docs" and seen["brief"] is None
    assert seen["runs_dir"] == tmp_path
    o = seen["options"]
    assert (o.mode, o.eval_target, o.max_iterations) == ("auto", 8, 1)


def test_start_factory_records_a_crash(tmp_path: Path) -> None:
    d = B.prepare_run(BRIEF, [("notes.md", b"x")], run_id="ui-crash", runs_dir=tmp_path)

    def boom(*a, **k):
        raise RuntimeError("model server down")

    B.start_factory(d, runner=boom).join(5)
    _, fin = B.stage_progress(d)
    assert fin["status"] == "failed" and "model server down" in fin["error"]


def test_stage_progress_uses_the_latest_attempt(tmp_path: Path) -> None:
    (tmp_path / "logs").mkdir()
    ev = [{"type": "run_started"}, {"type": "stage_started", "stage": "intake"},
          {"type": "stage_failed", "stage": "intake", "error": "boom"},
          {"type": "run_finished", "status": "failed"},
          {"type": "run_started", "resumed": True},
          {"type": "stage_finished", "stage": "intake", "seconds": 12.5, "llm_calls": 4},
          {"type": "stage_started", "stage": "generate"}]
    (tmp_path / "logs" / "events.jsonl").write_text(
        "\n".join(json.dumps(e) for e in ev) + "\nnot json\n", "utf-8")
    stages, fin = B.stage_progress(tmp_path)
    st = {s.stage: s for s in stages}
    assert st["intake"].status == "done" and st["intake"].llm_calls == 4
    assert st["generate"].status == "running" and st["report"].status == "pending"
    assert fin is None                                  # the resumed attempt is still going


# --- chat adapter -----------------------------------------------------------------------------

def test_chat_turn_uses_the_generic_runtime(scripted) -> None:
    from forgeai.docproc.models import Chunk, RetrievedChunk

    cfg = FIX / "agents" / "library_agent.json"
    text = "Books may be borrowed for 21 days."
    chunk = Chunk(chunk_id="l1", text=text, source="loans.md", file_type="md", char_start=0,
                  char_end=len(text))
    reply = json.dumps({"answer": "Books can be borrowed for 21 days.", "sources": ["loans.md"],
                        "confidence": "high", "refused": False, "refusal_reason": None})
    agent = B.load_agent(cfg, llm=scripted([reply]),
                         retriever=lambda q, k: [RetrievedChunk(chunk=chunk, score=0.7)],
                         docs_dir=FIX / "docs_library")
    r = B.chat_turn(agent, "How long can I borrow a book?", [])
    assert r["answer"].startswith("Books can be borrowed") and r["sources"] == ["loans.md"]
    assert r["refused"] is False and r["citations_verified"] is True
    assert r["debug"]["retrieved"][0]["source"] == "loans.md"
    off = B.chat_turn(agent, "What is the capital of France?", [])
    assert off["refused"] is True and off["refusal_kind"]


def test_system_status_never_returns_secrets(monkeypatch) -> None:
    from forgeai.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "cloud_api_key", "sk-test-secret-value")
    monkeypatch.setattr(s, "ollama_base_url", "http://127.0.0.1:9")   # nothing listens
    info = B.system_status(timeout_s=0.5)
    assert info["cloud_key_configured"] is True and not info["ollama_reachable"]
    assert "sk-test-secret-value" not in json.dumps(info)


# --- headless Streamlit pages -----------------------------------------------------------------

APP = str(PROJECT_ROOT / "forgeai" / "ui" / "app.py")


def _app():
    from streamlit.testing.v1 import AppTest

    return AppTest.from_file(APP, default_timeout=120)


def test_app_overview_renders() -> None:
    at = _app().run()
    assert not at.exception
    assert at.title[0].value == "ForgeAI"
    metrics = {m.label: m.value for m in at.metric}
    chk = B.checklist_status()
    assert metrics["Core requirements"] == f"{chk['passed']}/{chk['total']} PASS"
    assert metrics["Real demo runs"].endswith("done")


def _page_script(page_fn: str) -> None:
    import streamlit as st  # noqa: F401
    from forgeai.ui import views

    views.sidebar()
    getattr(views, page_fn)()


def _page(page_fn: str):
    from streamlit.testing.v1 import AppTest

    return AppTest.from_function(_page_script, args=(page_fn,), default_timeout=120)


@pytest.mark.parametrize("page_fn, title", [
    ("demo_results_page", "Demo results"), ("factory_page", "Agent factory"),
    ("inspector_page", "Run inspector"), ("artifacts_page", "Artifact explorer"),
    ("system_page", "System status"),
])
def test_app_pages_render(page_fn: str, title: str) -> None:
    at = _page(page_fn).run()
    assert not at.exception, at.exception
    assert at.title[0].value == title


def _summary_script(name: str) -> None:
    from forgeai.ui import backend, views

    ref = next(r for r in backend.list_demos() if r.key == f"demo:{name}")
    views.render_summary(backend.load_summary(ref.path), key=ref.key)


@pytest.mark.parametrize("name", ["hr", "procurement"])
def test_demo_results_show_artifact_numbers(name: str) -> None:
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(_summary_script, args=(name,), default_timeout=120).run()
    assert not at.exception, at.exception
    m = {x.label: x.value for x in at.metric}
    its = _iterations(name)
    evals = json.loads((DEMOS / name / "run" / "evals.json").read_text("utf-8"))
    assert m["Passed"] == f"{its['final']['passed']}/{its['final']['total']}"
    assert m["Eval cases"] == str(len(evals["cases"]))
    assert m["Iterations"] == str(len(its["entries"]))
    words = " ".join(str(x.value) for x in at.markdown)
    for e in its["entries"]:
        assert e["operator"] in words


def test_demo_page_has_a_demo_selector() -> None:
    at = _page("demo_results_page").run()
    assert not at.exception
    assert at.title[0].value == "Demo results"


def test_chat_page_offers_grounded_suggestions() -> None:
    at = _page("chat_page").run()                 # default selection: the first demo (HR)
    assert not at.exception, at.exception
    expected = B.suggested_questions(DEMOS / "hr" / "run")
    labels = [b.label for b in at.button]
    assert expected and all(q in labels for q in expected)


def test_suggested_questions_are_passing_answerable_eval_questions() -> None:
    for name in ("hr", "procurement"):
        run = DEMOS / name / "run"
        qs = B.suggested_questions(run)
        evals = json.loads((run / "evals.json").read_text("utf-8"))["cases"]
        its = _iterations(name)
        rows = json.loads((run / f"iter_{its['final_iteration']}" / "results.json")
                          .read_text("utf-8"))
        passed = {r["result"]["case_id"] for r in rows if r["result"]["passed"]}
        by_q = {c["question"]: c for c in evals}
        assert 1 <= len(qs) <= 4
        assert all(by_q[q]["type"] == "answerable" and by_q[q]["id"] in passed for q in qs)


def test_checklist_status_and_artifact_categories(tmp_path: Path) -> None:
    chk = B.checklist_status()
    assert chk["total"] == 9 and chk["passed"] <= 9 and chk["tests_passed"]
    assert B.checklist_status(tmp_path / "missing.md") == {"passed": 0, "total": 0,
                                                           "tests_passed": None}
    cases = {"final_report.md": "Final report", "requirements.md": "Requirements",
             "groundability_report.json": "Groundability", "final_agent_config.json":
             "Agent config", "iter_1/agent_config.json": "Agent config", "evals.md":
             "Evaluations", "iter_0/results.json": "Evaluations", "iter_2/scorecard.md":
             "Scorecards", "iterations.md": "Iterations", "logs/events.jsonl": "Logs"}
    for rel, cat in cases.items():
        assert B.artifact_category(rel) == cat, rel
    groups = B.grouped_artifacts(DEMOS / "hr" / "run")
    assert list(groups)[0] == "Final report" and "Scorecards" in groups
    assert sum(map(len, groups.values())) == len(B.list_artifacts(DEMOS / "hr" / "run"))


def test_factory_form_rejects_a_bad_submission() -> None:
    at = _page("factory_page").run()
    at.text_area[0].input("too short")
    at.button[0].click().run()          # the form's "Build Agent" submit
    assert not at.exception
    assert any("at least 20 characters" in e.value for e in at.error)


# --- Step 12 UI additions -----------------------------------------------------------------------

def test_compare_run_dirs_refuses_different_eval_sets() -> None:
    c = B.compare_run_dirs(DEMOS / "hr" / "run", DEMOS / "procurement" / "run")
    assert c["compatible"] is False and c["regression"] is None
    assert "different eval cases" in c["compatibility"]
    assert c["a"]["eval_cases"] == 22 or c["a"]["eval_cases"] == len(json.loads(
        (DEMOS / "hr" / "run" / "evals.json").read_text("utf-8"))["cases"])
    assert any(d.startswith("tools") or d.startswith("chunking") for d in c["config_diff"])


def test_compare_run_dirs_on_the_same_eval_set(tmp_path: Path) -> None:
    import shutil

    src = DEMOS / "hr" / "run"
    cand = tmp_path / "cand"
    shutil.copytree(src, cand, ignore=shutil.ignore_patterns("logs"))
    (cand / "iterations.json").unlink()                      # -> compares iter_0 results
    shutil.copyfile(src / "iter_1" / "results.json", cand / "iter_0" / "results.json")
    shutil.copyfile(src / "iter_1" / "agent_config.json", cand / "final_agent_config.json")
    c = B.compare_run_dirs(src, cand)
    e1 = _iterations("hr")["entries"][0]
    assert c["compatible"] and c["regression"]["summary"]["fixed"] == e1["fixed"]
    assert c["regression"]["summary"]["regressed"] == e1["regressions"]
    assert c["config_diff"]                                  # the iteration-1 prompt rule


def test_compare_page_and_inspector_panels_render() -> None:
    at = _page("compare_page").run()
    assert not at.exception, at.exception
    assert at.title[0].value == "Compare runs"
    at = _page("inspector_page").run()                       # HR demo: events -> telemetry
    assert not at.exception, at.exception
    assert any("Run telemetry" in e.label for e in at.expander)


def test_engineering_panel_data_helpers(tmp_path: Path) -> None:
    assert B.observability_for(tmp_path) is None and B.budget_info(tmp_path) is None
    assert B.checkpoint_decisions(tmp_path) == []
    (tmp_path / "checkpoints.json").write_text(json.dumps({"decisions": [
        {"name": "requirements", "key": "intake", "action": "approve"}]}), "utf-8")
    assert B.checkpoint_decisions(tmp_path)[0]["action"] == "approve"
    o = B.observability_for(DEMOS / "hr" / "run")
    assert o is not None and o["optimizer"]["iterations"] == len(_iterations("hr")["entries"])
