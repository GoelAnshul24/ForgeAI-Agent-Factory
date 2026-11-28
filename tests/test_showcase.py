"""Public showcase mode (FORGEAI_SHOWCASE_MODE): read-only UI over committed demos, no model,
no factory runs, no live chat. Full local mode must stay unchanged. No LLM, no network."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from forgeai.config import PROJECT_ROOT, Settings, get_settings  # noqa: E402
from forgeai.ui import backend as B  # noqa: E402

DEMOS = PROJECT_ROOT / "demos"


@pytest.fixture
def showcase(monkeypatch):
    """Showcase mode on, and any attempt to reach a model server fails the test."""
    import httpx

    monkeypatch.setattr(get_settings(), "showcase_mode", True)

    def no_network(*a, **k):
        raise AssertionError("showcase mode must not contact a model server")

    monkeypatch.setattr(httpx, "get", no_network)
    monkeypatch.setattr(httpx, "post", no_network)
    yield


def _page(page_fn: str):
    from streamlit.testing.v1 import AppTest

    from tests.test_ui import _page_script

    return AppTest.from_function(_page_script, args=(page_fn,), default_timeout=120)


def _iterations(name: str) -> dict:
    return json.loads((DEMOS / name / "run" / "iterations.json").read_text("utf-8"))


# --- configuration -------------------------------------------------------------------------

def test_default_mode_is_full(monkeypatch) -> None:
    monkeypatch.delenv("FORGEAI_SHOWCASE_MODE", raising=False)
    assert Settings(_env_file=None).showcase_mode is False
    assert B.showcase_mode() is False


def test_env_variable_enables_showcase(monkeypatch) -> None:
    monkeypatch.setenv("FORGEAI_SHOWCASE_MODE", "true")
    assert Settings(_env_file=None).showcase_mode is True


# --- pages work without any model -----------------------------------------------------------

def test_overview_in_showcase_without_ollama(showcase) -> None:
    at = _page("overview_page").run()
    assert not at.exception, at.exception
    m = {x.label: x.value for x in at.metric}
    assert m["Model runtime"] == "Not needed"
    assert any(c.value == "Read-only demo" for c in at.sidebar.caption)


@pytest.mark.parametrize("name", ["hr", "procurement"])
def test_demo_results_in_showcase(showcase, name: str) -> None:
    from streamlit.testing.v1 import AppTest

    from tests.test_ui import _summary_script

    at = AppTest.from_function(_summary_script, args=(name,), default_timeout=120).run()
    assert not at.exception, at.exception
    fin = _iterations(name)["final"]
    assert {x.label: x.value for x in at.metric}["Passed"] == f"{fin['passed']}/{fin['total']}"


@pytest.mark.parametrize("page_fn, title", [
    ("demo_results_page", "Demo results"), ("inspector_page", "Run inspector"),
    ("artifacts_page", "Artifact explorer"), ("compare_page", "Compare runs"),
    ("system_page", "System status"),
])
def test_public_pages_render(showcase, page_fn: str, title: str) -> None:
    at = _page(page_fn).run()
    assert not at.exception, at.exception
    assert at.title[0].value == title


def test_system_status_describes_showcase_without_probing(showcase) -> None:
    info = B.system_status()
    assert info["mode"] == "showcase" and info["ollama_reachable"] is None
    at = _page("system_page").run()
    vals = {x.label: x.value for x in at.metric}
    assert vals == {"Mode": "Showcase", "Model runtime": "Not needed", "Factory": "Disabled",
                    "Live chat": "Disabled"}
    assert not at.warning                                  # no scary "Ollama down" warning


def test_showcase_lists_committed_demos_only(showcase, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "runs_dir", tmp_path)
    (tmp_path / "local-run").mkdir()
    (tmp_path / "local-run" / "brief.txt").write_text("b", "utf-8")
    assert all(r.is_demo for r in B.list_all_runs())
    monkeypatch.setattr(get_settings(), "showcase_mode", False)
    assert any(not r.is_demo for r in B.list_all_runs())


def test_artifact_access_stays_path_restricted(showcase) -> None:
    run = DEMOS / "hr" / "run"
    assert B.read_artifact(run, "final_report.md").startswith("# Final report")
    for bad in ("../docs/leave_policy.md", "../../../README.md", str(PROJECT_ROOT / "README.md")):
        with pytest.raises(B.ArtifactError):
            B.read_artifact(run, bad)


def test_compare_works_in_showcase(showcase) -> None:
    c = B.compare_run_dirs(DEMOS / "hr" / "run", DEMOS / "procurement" / "run")
    assert c["compatible"] is False and c["a"]["eval_cases"]


# --- disabled actions --------------------------------------------------------------------------

def test_factory_execution_is_disabled(showcase, tmp_path) -> None:
    with pytest.raises(B.ShowcaseDisabled):
        B.prepare_run("An assistant answering questions about the station water systems.",
                      [("notes.md", b"# Water")], run_id="x", runs_dir=tmp_path)
    assert not (tmp_path / "x").exists()
    with pytest.raises(B.ShowcaseDisabled):
        B.start_factory(tmp_path / "x", runner=lambda *a, **k: None)
    at = _page("factory_page").run()
    assert not at.exception, at.exception
    assert not at.get("file_uploader")                     # no public uploads accepted
    build = [b for b in at.button if b.label == "Build Agent"]
    assert build and build[0].disabled
    assert any("available when ForgeAI is run locally" in i.value for i in at.info)


def test_live_chat_never_calls_a_model(showcase, monkeypatch) -> None:
    import forgeai.runtime.agent as agent_mod

    def boom(*a, **k):
        raise AssertionError("no agent may be built in showcase mode")

    monkeypatch.setattr(agent_mod.Agent, "from_config", classmethod(boom))
    with pytest.raises(B.ShowcaseDisabled):
        B.load_agent(DEMOS / "hr" / "run" / "final_agent_config.json")
    with pytest.raises(B.ShowcaseDisabled):
        B.chat_turn(object(), "hi", [])
    at = _page("chat_page").run()
    assert not at.exception, at.exception
    assert not at.get("chat_input")
    assert at.title[0].value == "Recorded Agent Examples"
    notice = " ".join(i.value for i in at.info)
    assert "not live model responses" in notice
    assert "Live Chat is available in local/full mode with a configured model provider" in notice
    examples = B.recorded_examples(DEMOS / "hr" / "run")
    text = " ".join(m.value for m in at.markdown)
    assert examples and all(e["question"] in text for e in examples)
    assert any(e["refused"] for e in examples)
    assert any(e["answer"][:40] in w.value for w in at.warning for e in examples if e["refused"])


def test_showcase_examples_switch_to_procurement_and_show_tool_calls(showcase) -> None:
    at = _page("chat_page")
    at.session_state["examples_demo"] = "Procurement demo"
    at.run()
    assert not at.exception, at.exception
    text = " ".join(m.value for m in at.markdown)
    ex = B.recorded_examples(DEMOS / "procurement" / "run")
    assert all(e["question"] in text for e in ex)
    captions = " ".join(c.value for c in at.caption)
    assert "Tool calls:" in captions and "csv_lookup" in captions
    assert "runtime prefetch" in captions


def test_recorded_examples_are_real_committed_answers() -> None:
    from forgeai.evals.gates import trivially_bad

    for name in ("hr", "procurement"):
        run = DEMOS / name / "run"
        its = _iterations(name)
        rows = {r["result"]["case_id"]: r for r in json.loads(
            (run / f"iter_{its['final_iteration']}" / "results.json").read_text("utf-8"))}
        ex = B.recorded_examples(run)
        answers = [e for e in ex if not e["refused"]]
        refusals = [e for e in ex if e["refused"]]
        assert 1 <= len(answers) <= 4 and 1 <= len(refusals) <= 2
        assert len({e["refusal_kind"] for e in refusals}) == len(refusals)
        for e in ex:                                  # every field copied, nothing generated
            row = rows[e["case_id"]]
            res, ag = row["result"], row["agent"]
            assert e["answer"] == res["answer"] and e["question"] == res["question"]
            assert e["sources"] == res["sources"] and e["passed"] is True
            assert e["confidence"] == ag.get("confidence")
            assert e["refusal_kind"] == ag.get("refusal_kind")
            assert len(e["tools"]) == len(ag.get("tool_calls", []))
            assert trivially_bad(e["question"]) is None
        assert ex[0]["artifact"] == f"iter_{its['final_iteration']}/results.json"
    proc = B.recorded_examples(DEMOS / "procurement" / "run")
    assert any(t["tool"] == "csv_lookup" for e in proc for t in e["tools"])


# --- full mode unchanged ----------------------------------------------------------------------

def test_full_mode_keeps_factory_and_chat(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "showcase_mode", False)
    at = _page("factory_page").run()
    assert not at.exception and at.get("file_uploader")
    assert not any(b.label == "Build Agent" and b.disabled for b in at.button)


# --- entry point and dependencies -------------------------------------------------------------

def _run_isolated(code: str) -> str:
    env = {**os.environ, "FORGEAI_SHOWCASE_MODE": "true", "PYTHONWARNINGS": "ignore"}
    out = subprocess.run([sys.executable, "-c", code], cwd=PROJECT_ROOT, env=env,
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    return out.stdout


def test_showcase_entrypoint_runs_and_needs_no_heavy_dependencies() -> None:
    code = """
import sys
from streamlit.testing.v1 import AppTest
at = AppTest.from_file("showcase/streamlit_app.py", default_timeout=120).run()
assert not at.exception, at.exception
assert at.title[0].value == "ForgeAI"
heavy = [m for m in ("torch", "sentence_transformers", "chromadb", "pypdf", "docx", "fastapi",
                     "uvicorn", "transformers") if m in sys.modules]
print("HEAVY", heavy)
"""
    assert "HEAVY []" in _run_isolated(code)


def test_showcase_requirements_cover_the_ui_imports() -> None:
    import re

    lines = [l.split("#")[0].strip() for l in (PROJECT_ROOT / "showcase" / "requirements.txt")
             .read_text("utf-8").splitlines()]
    pkgs = {re.split(r"[<>=!~\[ ]", l, maxsplit=1)[0].lower() for l in lines if l}
    assert {"streamlit", "pydantic", "pydantic-settings", "httpx", "tzdata"} <= pkgs
    assert not pkgs & {"torch", "sentence-transformers", "chromadb", "fastapi", "uvicorn"}


def test_deployment_files_contain_no_secrets() -> None:
    for f in ("Dockerfile", ".dockerignore", "showcase/requirements.txt",
              "showcase/streamlit_app.py", ".streamlit/config.toml"):
        t = (PROJECT_ROOT / f).read_text("utf-8")
        assert "API_KEY=" not in t and "sk-" not in t, f
    docker = (PROJECT_ROOT / "Dockerfile").read_text("utf-8")
    assert "FORGEAI_SHOWCASE_MODE=true" in docker and ".env" not in docker
    assert ".env" in (PROJECT_ROOT / ".dockerignore").read_text("utf-8")
    cfg = (PROJECT_ROOT / ".streamlit" / "config.toml").read_text("utf-8")
    assert not any(l.strip().startswith("address") for l in cfg.splitlines())
