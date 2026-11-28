"""Step 12 stretch features: budgets, checkpoints, prompt tournament, regression command,
review package, observability. No real LLM, no network (scripted / fake clients, fixtures)."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

import pytest

from forgeai.checkpoints import (
    CheckpointError,
    CheckpointManager,
    CheckpointRequest,
    ConsoleReviewer,
    FileReviewer,
    ReviewResult,
    changed_fields,
    parse_checkpoints,
    validate_requirements,
)
from forgeai.config import PROJECT_ROOT, get_settings
from forgeai.llm.base import LLMClient
from forgeai.llm.budget import BudgetedClient, BudgetExceeded, usage_window
from forgeai.pipeline import FactoryOptions, run_factory
from forgeai.schemas.agent_config import AgentConfig
from forgeai.schemas.judge import CaseResult
from tests.fake_factory_llm import FactoryFakeLLM
from tests.test_optimizer import ANS, ANS2, OOS, FakeEval, _cfg, _res, _run_dir

DEMOS = PROJECT_ROOT / "demos"
DOCS = Path(__file__).parent / "fixtures" / "docs"
BRIEF = ("An assistant for visitors and staff of the research station that explains water "
         "recycling, power systems, quiet hours and visitor arrival rules.")
FAST = dict(eval_target=8, max_iterations=1, summarize_docs=False)


class TokenLLM(LLMClient):
    """Fake provider: fixed reply, fixed token counts (0 = provider reports no usage)."""

    provider_name = "fake"

    def __init__(self, prompt_tokens: int = 100, completion_tokens: int = 20) -> None:
        super().__init__(model="fake")
        self.p, self.c, self.n = prompt_tokens, completion_tokens, 0

    def _chat_raw(self, messages, temperature, json_schema):
        self.n += 1
        return "ok", self.p, self.c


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


def _run(env: dict, run_id: str, llm=None, reviewer=None, **opts):
    events: list[dict] = []
    res = run_factory(BRIEF, DOCS, run_id=run_id, options=FactoryOptions(**{**FAST, **opts}),
                      llm=llm or FactoryFakeLLM(), on_event=events.append,
                      runs_dir=env["runs"], db_path=env["db"], reviewer=reviewer)
    return res, events


# === 1. execution budget ======================================================================

def test_token_budget_is_enforced_when_the_provider_reports_tokens() -> None:
    b = BudgetedClient(TokenLLM(100, 20), max_tokens=300)
    for _ in range(3):
        b.chat([{"role": "user", "content": "x"}])
    assert b.exhausted and "token budget" in b.reason
    with pytest.raises(BudgetExceeded):
        b.chat([{"role": "user", "content": "x"}])
    s = b.summary()
    assert s["token_limit_enforced"] and s["tokens"] == 360 and s["prompt_tokens"] == 300


def test_token_budget_is_not_faked_when_no_usage_is_reported() -> None:
    b = BudgetedClient(TokenLLM(0, 0), max_tokens=10)
    for _ in range(5):
        b.chat([{"role": "user", "content": "x"}])
    assert not b.exhausted
    s = b.summary()
    assert not s["tokens_reported"] and not s["token_limit_enforced"]


def test_shared_budget_counts_a_separate_judge_client() -> None:
    agent, judge = TokenLLM(), TokenLLM()
    b = BudgetedClient(agent, max_calls=3)
    j = b.share(judge)
    assert b.share(b) is b and b.share(agent) is b
    b.chat([{"role": "user", "content": "a"}])
    j.chat([{"role": "user", "content": "j"}])
    j.chat([{"role": "user", "content": "j"}])
    assert b.calls_made == 3 and b.exhausted and j.exhausted
    with pytest.raises(BudgetExceeded):
        j.chat([{"role": "user", "content": "j"}])
    assert judge.n == 2 and b.remaining_calls() == 0


def test_usage_window_counts_a_stage() -> None:
    b = BudgetedClient(TokenLLM(7, 3))
    b.chat([{"role": "user", "content": "x"}])
    start = len(b.usage.calls)
    b.chat([{"role": "user", "content": "x"}])
    b.chat([{"role": "user", "content": "x"}])
    w = usage_window(b.usage, start)
    assert w["llm_calls"] == 2 and w["prompt_tokens"] == 14 and w["completion_tokens"] == 6


def test_budget_stop_writes_budget_json_report_section_and_observability(env, embedder_ready
                                                                        ) -> None:
    res, events = _run(env, "budget12", max_llm_calls=3)
    assert res.status == "budget_exhausted"
    b = json.loads((res.run_dir / "budget.json").read_text("utf-8"))
    assert b["stopped_by_budget"] and b["configured"]["max_llm_calls"] == 3
    assert b["used"]["llm_calls"] >= 3 and b["configured"]["max_optimizer_iterations"] == 1
    rep = (res.run_dir / "final_report.md").read_text("utf-8")
    assert "PARTIAL" in rep and "## Execution budget" in rep and "budget was exhausted" in rep
    obs = json.loads((res.run_dir / "observability.json").read_text("utf-8"))
    assert obs["final_status"] == "budget_exhausted" and obs["budget"]["stopped_by_budget"]


def test_completed_run_reports_budget_and_per_stage_usage(env, embedder_ready) -> None:
    res, events = _run(env, "done12", max_tokens=10_000_000)
    assert res.status == "completed", res.error
    fin = [e for e in events if e["type"] == "stage_finished"]
    assert fin and all("prompt_tokens" in e and "failed_calls" in e for e in fin)
    rep = (res.run_dir / "final_report.md").read_text("utf-8")
    assert "## Execution budget" in rep and "completed within its budget" in rep
    b = json.loads((res.run_dir / "budget.json").read_text("utf-8"))
    assert b["status"] == "completed" and b["token_limit_enforced"]
    obs = json.loads((res.run_dir / "observability.json").read_text("utf-8"))
    assert obs["per_stage"]["intake"]["prompt_tokens"] > 0
    assert obs["totals"]["llm_calls"] == sum(e["llm_calls"] for e in fin)
    assert (res.run_dir / "observability.md").is_file()


# === 2. checkpoints ===========================================================================

class CountingReviewer:
    name = "test"

    def __init__(self, results: list[ReviewResult]) -> None:
        self.results, self.calls = list(results), 0

    def review(self, request: CheckpointRequest, problem: str | None = None) -> ReviewResult:
        self.calls += 1
        return self.results.pop(0)


class FailIfAsked:
    name = "must-not-ask"

    def review(self, request, problem=None):
        raise AssertionError(f"asked again for {request.name}")


REQ = {"brief": "b", "scope": "Answer staff questions.", "audience": "staff", "tone": "plain",
       "must_answer_topics": ["leave"], "must_refuse_topics": []}


def test_parse_checkpoints() -> None:
    assert parse_checkpoints(None) == set()
    assert parse_checkpoints("all") == {"requirements", "agent_config", "optimizer_proposal"}
    assert parse_checkpoints("requirements, agent_config") == {"requirements", "agent_config"}
    with pytest.raises(ValueError):
        parse_checkpoints("everything")


def test_disabled_checkpoints_approve_silently(tmp_path: Path) -> None:
    m = CheckpointManager(tmp_path)
    assert m.check("requirements", "k", REQ, validate_requirements) == ("approve", REQ)
    assert not (tmp_path / "checkpoints.json").exists()
    with pytest.raises(ValueError):
        CheckpointManager(tmp_path, {"requirements"})          # enabled without a reviewer


def test_edit_is_validated_recorded_and_not_asked_again(tmp_path: Path) -> None:
    bad = dict(REQ, scope="")                                   # violates the schema
    good = dict(REQ, must_refuse_topics=["salaries"])
    rev = CountingReviewer([ReviewResult("edit", bad), ReviewResult("edit", good, "add refusal")])
    m = CheckpointManager(tmp_path, {"requirements"}, rev)
    action, final = m.check("requirements", "intake", REQ, validate_requirements)
    assert action == "edit" and final["must_refuse_topics"] == ["salaries"] and rev.calls == 2
    d = m.decisions()[0]
    assert d.action == "edit" and d.decided_by == "test" and d.note == "add refusal"
    assert d.changed_fields == ["must_refuse_topics"] and d.original_sha256 != d.final_sha256
    again = CheckpointManager(tmp_path, {"requirements"}, FailIfAsked())
    assert again.check("requirements", "intake", REQ, validate_requirements) == ("edit", final)


def test_repeated_invalid_edits_raise(tmp_path: Path) -> None:
    rev = CountingReviewer([ReviewResult("edit", {"x": 1})] * 3)
    with pytest.raises(CheckpointError):
        CheckpointManager(tmp_path, {"requirements"}, rev).check(
            "requirements", "intake", REQ, validate_requirements)


def test_file_reviewer_patch_reject_and_default() -> None:
    fr = FileReviewer(decisions={"requirements": {"action": "edit",
                                                  "patch": {"tone": "formal"}},
                                 "optimizer_proposal:iteration-1-x": {"action": "reject",
                                                                      "note": "no"}})
    r = fr.review(CheckpointRequest("requirements", "intake", "t", "", REQ))
    assert r.action == "edit" and r.payload["tone"] == "formal" and r.payload["scope"]
    r = fr.review(CheckpointRequest("optimizer_proposal", "iteration-1-x", "t", "", {}))
    assert r.action == "reject" and r.note == "no"
    r = fr.review(CheckpointRequest("agent_config", "generate", "t", "", {}))
    assert r.action == "approve" and "no entry" in r.note


def test_console_reviewer_without_a_terminal(tmp_path: Path) -> None:
    out: list[str] = []
    answers = iter(["a", "looks fine"])
    r = ConsoleReviewer(tmp_path, read=lambda _: next(answers), write=out.append).review(
        CheckpointRequest("requirements", "intake", "Requirements", "Scope: x", REQ))
    assert r.action == "approve" and r.note == "looks fine" and any("Scope: x" in o for o in out)

    def read(prompt: str) -> str:                               # the "user" edits the file
        if prompt.startswith("[a]pprove"):
            return "e"
        if prompt.startswith("Edit "):
            p = tmp_path / "requirements.edit.json"
            p.write_text(json.dumps(dict(REQ, tone="formal")), "utf-8")
        return ""

    r = ConsoleReviewer(tmp_path, read=read, write=out.append).review(
        CheckpointRequest("requirements", "intake", "Requirements", "", REQ))
    assert r.action == "edit" and r.payload["tone"] == "formal"


def test_changed_fields_walks_nested_dicts() -> None:
    assert changed_fields({"a": 1, "b": {"c": 1, "d": 2}}, {"a": 1, "b": {"c": 2, "d": 2},
                                                           "e": 3}) == ["b.c", "e"]


def test_pipeline_requirements_edit_and_agent_config_reject(env, embedder_ready) -> None:
    rev = FileReviewer(decisions={
        "requirements": {"action": "edit", "patch": {"tone": "formal and brief"},
                         "note": "house style"},
        "agent_config": {"action": "reject", "note": "not this config"}})
    res, events = _run(env, "cp1", reviewer=rev,
                       checkpoints=("requirements", "agent_config"))
    assert res.status == "stopped_at_checkpoint"
    req = json.loads((res.run_dir / "requirements.json").read_text("utf-8"))
    assert req["tone"] == "formal and brief"
    assert "formal and brief" in (res.run_dir / "requirements.md").read_text("utf-8")
    log = json.loads((res.run_dir / "checkpoints.json").read_text("utf-8"))["decisions"]
    assert [(d["name"], d["action"]) for d in log] == [("requirements", "edit"),
                                                       ("agent_config", "reject")]
    assert log[0]["changed_fields"] == ["tone"] and log[0]["decided_by"] == "decisions-file"
    assert not (res.run_dir / "evals.json").exists()             # stopped before evalgen
    rep = (res.run_dir / "final_report.md").read_text("utf-8")
    assert "stopped_at_checkpoint" in rep
    assert [e["checkpoint"] for e in events if e["type"] == "checkpoint"] == [
        "requirements", "agent_config"]
    from forgeai.__main__ import EXIT

    assert EXIT["stopped_at_checkpoint"] == 5


def test_auto_mode_never_checkpoints(env, embedder_ready) -> None:
    res, events = _run(env, "auto12")
    assert res.status == "completed"
    assert not (res.run_dir / "checkpoints.json").exists()
    assert not any(e["type"] == "checkpoint" for e in events)


def test_optimizer_proposal_reject_tries_next_operator_and_edit_applies(tmp_path: Path) -> None:
    cases = [ANS, ANS2, OOS]
    plan = {0: {"a1": True, "a2": False, "o1": False},
            1: {"a1": True, "a2": False, "o1": True}}
    seen: list[str] = []

    def approve(it, op, desc, diff, proposed):
        seen.append(op)
        if op == "question_support":
            return "reject", proposed
        edited = dict(proposed, description="edited by a human")
        return "edit", AgentConfig.model_validate(edited).model_dump(mode="json")

    out = run_optimization(_run_dir(tmp_path, cases), max_iterations=1, target=0.99,
                           eval_fn=FakeEval(plan, cases), approve_fn=approve,
                           db_path=tmp_path / "t.sqlite3")
    e = out.entries[0]
    assert seen[0] == "question_support" and e.operator == seen[1] != "question_support"
    assert "edited at checkpoint" in e.what_changed
    assert any("rejected at checkpoint" in d for d in e.config_diff)


from forgeai.optimizer import run_optimization  # noqa: E402


# === 3. prompt tournament =====================================================================

from forgeai.optimizer.tournament import (  # noqa: E402
    Candidate,
    prompt_candidates,
    run_tournament,
    select_cases,
    tournament_operator,
)


def _results(passing: list[str], failing: list[str]) -> list[CaseResult]:
    out = []
    for cid in passing + failing:
        out.append(_res(ANS.model_copy(update={"id": cid}), cid in passing))
    return out


def test_select_cases_is_deterministic_and_mixes_failures_and_passes() -> None:
    res = _results([f"p{i}" for i in range(10)], [f"f{i}" for i in range(6)])
    a, b = select_cases(res, max_cases=8), select_cases(list(reversed(res)), max_cases=8)
    assert a == b and len(a) == 8
    assert sum(x.startswith("f") for x in a) == 4 and sum(x.startswith("p") for x in a) == 4


def test_prompt_candidates_are_bounded_distinct_and_generic(scripted) -> None:
    cfg = _cfg()
    fail = [_res(ANS, False, facts_missing=["21 days"])]
    llm = scripted([json.dumps({"rule": "Answer every part of the question explicitly."})])
    c = prompt_candidates(cfg, fail, {"a1": ANS}, llm, max_candidates=3)
    assert 1 <= len(c) <= 3 and len({x.config.system_prompt for x in c}) == len(c)
    assert all(x.config.system_prompt != cfg.system_prompt for x in c)
    leak = scripted([json.dumps({"rule": "Always say books are lent for 21 days."})])
    notes: list[str] = []
    c2 = prompt_candidates(cfg, fail, {"a1": ANS}, leak, notes=notes)
    assert all(x.name != "llm_rule" for x in c2) and any("expected fact" in n for n in notes)


def _evaluator(scores: dict[str, set[str]]):
    """config file name -> set of passing case ids."""
    def ev(path: Path, ids: list[str]) -> dict[str, CaseResult]:
        key = next(k for k in scores if k in path.name)
        return {i: _res(ANS.model_copy(update={"id": i}), i in scores[key]) for i in ids}
    return ev


def test_tournament_selects_only_a_measurable_improvement(tmp_path: Path) -> None:
    cfg = _cfg()
    ids = ["c1", "c2", "c3", "c4"]
    cands = [Candidate("A", "a", cfg.model_copy(update={"system_prompt": cfg.system_prompt + " A"})),
             Candidate("B", "b", cfg.model_copy(update={"system_prompt": cfg.system_prompt + " B"}))]
    r = run_tournament(cfg, cands, ids, _evaluator(
        {"baseline": {"c1", "c2"}, "_A": {"c1", "c2", "c3"}, "_B": {"c1"}}), tmp_path / "t1")
    assert r.selected is not None and r.selected.name == "A"
    data = json.loads((tmp_path / "t1" / "tournament.json").read_text("utf-8"))
    assert data["selected"] == "A" and data["cases"] == ids and data["baseline"]["passed"] == 2
    assert "Decision" in (tmp_path / "t1" / "tournament.md").read_text("utf-8")
    tie = run_tournament(cfg, [Candidate("A", "a", cands[0].config)], ids,
                         _evaluator({"baseline": {"c1", "c2"}, "_A": {"c3", "c4"}}),
                         tmp_path / "t2")
    assert tie.selected is None and "keeping the current config" in tie.reason
    trade = run_tournament(cfg, [Candidate("A", "a", cands[0].config)], ids,
                           _evaluator({"baseline": {"c1", "c2"}, "_A": {"c3", "c4", "c1"}}),
                           tmp_path / "t3")
    assert trade.selected is not None                       # 3 > 2 and broke 1 < fixed 2


def test_tournament_respects_the_budget(tmp_path: Path) -> None:
    cfg = _cfg()
    budget = BudgetedClient(TokenLLM(), max_calls=10)
    calls = {"n": 0}

    def ev(path, ids):
        calls["n"] += 1
        return {i: _res(ANS.model_copy(update={"id": i}), True) for i in ids}

    r = run_tournament(cfg, [Candidate("A", "a", cfg)], ["c1", "c2", "c3", "c4"], ev,
                       tmp_path / "t", budget=budget)                      # needs 16 calls
    assert calls["n"] == 0 and r.selected is None and "budget" in r.reason


def test_tournament_operator_in_the_optimizer_context(tmp_path: Path) -> None:
    from forgeai.optimizer.fixes import FixContext

    cfg = _cfg()
    results = [_res(ANS, False, facts_missing=["21 days"]), _res(ANS2, True)]

    def ev(path: Path, ids: list[str]) -> dict[str, CaseResult]:   # every candidate fixes a1
        ok = "baseline" not in path.name
        return {i: _res(ANS if i == "a1" else ANS2, ok or i == "a2") for i in ids}

    ctx = FixContext(iteration=1, failures=results[:1], cases={"a1": ANS, "a2": ANS2},
                     run_dir=tmp_path, results=results, subset_eval=ev)
    out = tournament_operator(cfg, ctx)
    assert out is not None and "tournament winner" in out[1]
    assert {"prompt_tournament", "llm_prompt_patch"} <= ctx.tried
    assert (tmp_path / "iter_1" / "tournament" / "tournament.json").is_file()
    assert tournament_operator(cfg, FixContext(iteration=1, failures=[], cases={})) is None


# === 4. regression ============================================================================

from forgeai.regression import (  # noqa: E402
    RegressionError,
    compare,
    load_results,
    run_regression,
)


def test_regression_on_committed_demo_iterations_matches_the_optimizer(tmp_path: Path) -> None:
    report, paths = run_regression(DEMOS / "hr" / "run" / "iter_0",
                                   DEMOS / "hr" / "run" / "iter_1", out_dir=tmp_path)
    its = json.loads((DEMOS / "hr" / "run" / "iterations.json").read_text("utf-8"))
    e1 = its["entries"][0]
    s = report["summary"]
    assert report["compatible"] and s["fixed"] == e1["fixed"]
    assert s["regressed"] == e1["regressions"] and report["verdict"]["accept"] == e1["accepted"]
    assert len(s["unchanged_pass"]) + len(s["unchanged_fail"]) + len(s["fixed"]) \
        + len(s["regressed"]) == s["cases"]
    assert set(report["dimensions"]) == {"refusal_correct", "grounded", "sources_ok"}
    assert paths["json"].is_file() and "Verdict" in paths["md"].read_text("utf-8")


def test_regression_run_folder_uses_its_final_iteration() -> None:
    side = load_results(DEMOS / "procurement" / "run", "x")
    its = json.loads((DEMOS / "procurement" / "run" / "iterations.json").read_text("utf-8"))
    assert side.source.endswith(f"iter_{its['final_iteration']}/results.json")
    assert sum(r.passed for r in side.results.values()) == its["final"]["passed"]


def test_regression_refuses_incompatible_eval_sets(tmp_path: Path) -> None:
    report, paths = run_regression(DEMOS / "hr" / "run", DEMOS / "procurement" / "run",
                                   out_dir=tmp_path)
    assert not report["compatible"] and not report["verdict"]["accept"]
    assert "Not comparable" in paths["md"].read_text("utf-8")
    with pytest.raises(RegressionError):
        load_results(tmp_path / "nothing", "x")


def test_regression_compare_counts_and_policy() -> None:
    from forgeai.regression import Side

    def side(label, passed, tools=None):
        res = {c: _res(ANS.model_copy(update={"id": c}), c in passed) for c in
               ("c1", "c2", "c3", "c4")}
        return Side(label, label, res, rows={c: {"tool_calls": [{"tool": t}] for t in
                                                 (tools or {}).get(c, [])} for c in res},
                    questions={c: r.question for c, r in res.items()})

    r = compare(side("b", {"c1"}), side("c", {"c1", "c2", "c3"}, {"c2": ["csv_lookup"]}))
    s = r["summary"]
    assert s["fixed"] == ["c2", "c3"] and s["regressed"] == [] and r["verdict"]["accept"]
    assert r["tool_behaviour_changes"] == [{"case": "c2", "baseline": [],
                                            "candidate": ["csv_lookup"]}]
    worse = compare(side("b", {"c1", "c2"}), side("c", {"c3", "c4"}))
    assert not worse["verdict"]["accept"]


def test_regression_live_mode_evaluates_configs_with_the_existing_judge(tmp_path: Path,
                                                                        monkeypatch) -> None:
    import forgeai.judge.runner as runner

    run = DEMOS / "hr" / "run"
    calls = []

    def fake_eval_cases(run_dir, config_path, case_ids, llm=None, evals_path=None,
                        rows_out=None, **kw):
        calls.append(Path(config_path).name)
        rows = json.loads((run / "iter_0" / "results.json").read_text("utf-8"))
        out = {}
        for r in rows:
            res = CaseResult.model_validate(r["result"])
            out[res.case_id] = res
            if rows_out is not None:
                rows_out.append(r)
        return out

    monkeypatch.setattr(runner, "eval_cases", fake_eval_cases)
    report, _ = run_regression(run / "agent_config.json", run / "final_agent_config.json",
                               evals=run, out_dir=tmp_path)
    assert calls == ["agent_config.json", "final_agent_config.json"]
    assert report["compatible"] and report["baseline"]["evaluated_now"]
    assert report["summary"]["fixed"] == [] and not report["verdict"]["accept"]
    with pytest.raises(RegressionError):
        run_regression(run / "agent_config.json", run / "final_agent_config.json",
                       out_dir=tmp_path)                              # --evals missing


def test_regress_cli_exit_codes(tmp_path: Path) -> None:
    from forgeai.__main__ import main

    run = DEMOS / "hr" / "run"
    assert main(["regress", "--baseline", str(run / "iter_0"), "--candidate",
                 str(run / "iter_1"), "--out", str(tmp_path / "a")]) == 6
    assert main(["regress", "--baseline", str(run), "--candidate",
                 str(DEMOS / "procurement" / "run"), "--out", str(tmp_path / "b")]) == 2


# === 5. review package ========================================================================

from forgeai.review_package import (  # noqa: E402
    PackageError,
    build_package,
    default_out_dir,
    select_files,
)


def test_review_package_selection_and_contents(tmp_path: Path) -> None:
    run = DEMOS / "procurement" / "run"
    meta = build_package(run, tmp_path / "pkg")
    names = {f["path"] for f in meta["files"]}
    assert {"requirements.md", "final_agent_config.json", "final_report.md", "iterations.md",
            "eval_summary.md"} <= names
    assert not any(n.startswith("logs/") or n.endswith("results.json") or "chroma" in n
                   for n in names)
    assert all(not n.endswith((".sqlite3", ".pdf", ".csv")) for n in names)
    root = str(PROJECT_ROOT)
    for f in (tmp_path / "pkg").rglob("*"):
        if f.is_file():
            t = f.read_text("utf-8")
            assert root not in t and root.replace("\\", "/") not in t
    md = json.loads((tmp_path / "pkg" / "run_metadata.json").read_text("utf-8"))
    assert md["source_run"] == "demos/procurement/run" and md["agent"]
    assert select_files(run) == select_files(run)                       # deterministic


def test_review_package_zip_is_reproducible_and_secrets_are_refused(tmp_path: Path) -> None:
    run = DEMOS / "hr" / "run"
    build_package(run, tmp_path / "a", make_zip=True)
    build_package(run, tmp_path / "b", make_zip=True)
    za, zb = (tmp_path / "a.zip").read_bytes(), (tmp_path / "b.zip").read_bytes()
    assert za == zb
    with zipfile.ZipFile(tmp_path / "a.zip") as z:
        assert "final_report.md" in z.namelist()
    bad = tmp_path / "badrun"
    shutil.copytree(run, bad, ignore=shutil.ignore_patterns("iter_*", "logs"))
    (bad / "final_report.md").write_text("key: sk-" + "A" * 30, "utf-8")
    with pytest.raises(PackageError):
        build_package(bad, tmp_path / "c")
    with pytest.raises(PackageError):
        build_package(tmp_path / "empty-run-folder", tmp_path / "d")


def test_review_package_never_writes_into_demo_folders(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "runs_dir", tmp_path / "runs")
    out = default_out_dir(DEMOS / "hr" / "run")
    assert out == tmp_path / "runs" / "_review" / "hr"
    local = tmp_path / "runs" / "r1"
    assert default_out_dir(local) == local.resolve() / "review"


# === 6. observability =========================================================================

from forgeai.observability import build_observability, write_observability  # noqa: E402


def test_observability_from_synthetic_events(tmp_path: Path) -> None:
    (tmp_path / "logs").mkdir()
    ev = [{"type": "run_started", "ts": 0},
          {"type": "stage_finished", "stage": "intake", "seconds": 10, "llm_calls": 4,
           "prompt_tokens": 400, "completion_tokens": 40, "failed_calls": 1,
           "llm_latency_s": 8.5},
          {"type": "stage_finished", "stage": "eval", "seconds": 20, "llm_calls": 6,
           "prompt_tokens": 600, "completion_tokens": 60, "failed_calls": 0,
           "llm_latency_s": 12.0},
          {"type": "run_finished", "ts": 35, "status": "completed",
           "budget": {"calls": 10, "tokens": 1100, "prompt_tokens": 1000,
                      "completion_tokens": 100, "failed_calls": 1, "llm_latency_s": 20.5}}]
    (tmp_path / "logs" / "events.jsonl").write_text("\n".join(map(json.dumps, ev)), "utf-8")
    (tmp_path / "iter_0").mkdir()
    rows = [{"result": {"llm_votes": {"grounded": ["no", "no", "yes"]}},
             "agent": {"tool_calls": [{"tool": "csv_lookup", "prefetched": True},
                                      {"tool": "calculator"}]}}]
    (tmp_path / "iter_0" / "results.json").write_text(json.dumps(rows), "utf-8")
    o = build_observability(tmp_path)
    assert o["totals"] == {"llm_calls": 10, "total_tokens": 1100, "prompt_tokens": 1000,
                           "completion_tokens": 100, "failed_calls": 1, "llm_latency_s": 20.5}
    assert o["wall_time_s"] == 35 and o["per_stage"]["intake"]["failed_calls"] == 1
    assert o["tools"] == {"calls": 2, "by_tool": {"calculator": 1, "csv_lookup": 1},
                          "prefetched_by_runtime": 1, "requested_by_model": 1,
                          "evaluations_scanned": 1}
    assert o["judge"] == {"llm_judge_calls": 3, "cases_with_llm_votes": 1}
    paths = write_observability(tmp_path)
    assert "csv_lookup" in paths["md"].read_text("utf-8")


def test_observability_on_a_committed_demo_marks_missing_data_instead_of_inventing() -> None:
    o = build_observability(DEMOS / "hr" / "run")
    its = json.loads((DEMOS / "hr" / "run" / "iterations.json").read_text("utf-8"))
    assert o["optimizer"]["iterations"] == len(its["entries"])
    assert o["per_stage"]["intake"]["prompt_tokens"] is None
    assert any("per-stage tokens" in x for x in o["not_recorded"])
    assert o["totals"]["llm_calls"] == sum(v["llm_calls"] for v in o["per_stage"].values())


def test_observe_and_package_cli(tmp_path: Path) -> None:
    from forgeai.__main__ import main

    src = DEMOS / "hr" / "run"
    run = tmp_path / "hr-copy"
    shutil.copytree(src, run)
    assert main(["observe", str(run)]) == 0 and (run / "observability.json").is_file()
    assert main(["package", str(run), "--out", str(tmp_path / "pkg")]) == 0
    assert (tmp_path / "pkg" / "observability.md").is_file()
    assert main(["observe", str(tmp_path / "missing")]) == 1
