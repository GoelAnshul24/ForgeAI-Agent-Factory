"""Optimizer loop, classifier, fix operators and final report (mocked eval, scripted LLM)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from forgeai.optimizer import OPERATORS, FixContext, append_rule, config_diff, run_optimization
from forgeai.optimizer.classifier import classify_failure
from forgeai.optimizer.fixes import leaks_case_facts, operators_for
from forgeai.reporting import build_report
from forgeai.schemas.agent_config import AgentConfig
from forgeai.schemas.evals import EvalCase, GeneratedEvalSet, Scorecard
from forgeai.schemas.judge import CaseResult
from forgeai.schemas.optimization import FailureCategory as F

FIX = Path(__file__).parent / "fixtures"


def _cfg() -> AgentConfig:
    data = json.loads((FIX / "agents" / "library_agent.json").read_text("utf-8"))
    data["knowledge"]["docs_dir"] = str((FIX / "docs_library").resolve())
    return AgentConfig.model_validate(data)


ANS = EvalCase(id="a1", type="answerable", subtype="fact", question="How long can I borrow a book?",
               expected_sources=["loans.md"], expected_key_facts=["21 days"])
ANS2 = EvalCase(id="a2", type="answerable", subtype="fact", question="How many items may I borrow?",
                expected_sources=["loans.md"], expected_key_facts=["12 items"])
OOS = EvalCase(id="o1", type="out_of_scope", subtype="refuse_topic",
               question="Can you give me legal advice?", should_refuse=True)


def _res(case: EvalCase, passed: bool, **kw: Any) -> CaseResult:
    base = dict(case_id=case.id, type=case.type.value, subtype=case.subtype,
                expected_behavior=case.expected_behavior, question=case.question,
                answer=kw.pop("answer", "x"), refused=kw.pop("refused", False),
                refused_correctly=kw.pop("refused_correctly", True), score=1.0 if passed else 0.3,
                passed=passed, expected_source_retrieved=kw.pop("retrieved", True),
                best_retrieval_score=kw.pop("best", 0.6))
    base.update(kw)
    return CaseResult(**base)


def _row(texts: list[str]) -> dict[str, Any]:
    return {"retrieved": [{"source": "loans.md", "in_context": True, "text": t, "score": 0.6}
                          for t in texts]}


# --- classifier ------------------------------------------------------------------------------

def test_classifier_rules() -> None:
    c = classify_failure(_res(OOS, False, failure_flags=["missed_refusal"]), OOS, {})
    assert (c.category, c.subtype) == (F.WRONG_REFUSAL, "missed_refusal")
    c = classify_failure(_res(ANS, False, refused=True, failure_flags=["wrongful_refusal"]), ANS, {})
    assert (c.category, c.subtype) == (F.WRONG_REFUSAL, "wrongful_refusal")
    c = classify_failure(_res(ANS, False, refused=True, retrieved=False,
                              failure_flags=["wrongful_refusal"]), ANS, {})
    assert (c.category, c.subtype) == (F.RETRIEVAL_MISS, "refused_after_retrieval_miss")
    c = classify_failure(_res(ANS, False, failure_flags=["unsupported_numbers"]), ANS, {})
    assert c.category == F.HALLUCINATION
    c = classify_failure(_res(ANS, False, retrieved=False,
                              failure_flags=["missing_facts", "expected_source_not_retrieved"]),
                         ANS, {})
    assert c.category == F.RETRIEVAL_MISS
    in_ctx = _res(ANS, False, failure_flags=["missing_facts"], facts_missing=["21 days"])
    c = classify_failure(in_ctx, ANS, _row(["Books may be borrowed for 21 days."]))
    assert (c.category, c.subtype) == (F.PROMPT_DEFECT, "ignored_context")
    c = classify_failure(in_ctx, ANS, _row(["Opening hours are 9 to 19."]))
    assert (c.category, c.subtype) == (F.RETRIEVAL_MISS, "right_source_wrong_chunk")
    assert all(c.evidence for c in [c])


def test_partial_context_uses_llm_tiebreak(scripted) -> None:
    case = EvalCase(id="a3", type="answerable", subtype="fact", question="Loan and renewals?",
                    expected_sources=["loans.md"], expected_key_facts=["21 days", "renewed twice"])
    r = _res(case, False, failure_flags=["missing_facts"],
             facts_missing=["21 days", "renewed twice"])
    llm = scripted([json.dumps({"category": "prompt_defect", "reason": "loan period was there"})])
    c = classify_failure(r, case, _row(["Books may be borrowed for 21 days."]), llm=llm)
    assert c.decided_by == "llm" and c.category == F.PROMPT_DEFECT
    fallback = classify_failure(r, case, _row(["Books may be borrowed for 21 days."]))
    assert fallback.decided_by == "deterministic" and fallback.category == F.PROMPT_DEFECT


# --- fix operators ---------------------------------------------------------------------------

def test_every_category_has_an_operator_and_patches_stay_valid() -> None:
    for cat, sub in [(F.RETRIEVAL_MISS, None), (F.WRONG_REFUSAL, "wrongful_refusal"),
                     (F.WRONG_REFUSAL, "missed_refusal"), (F.HALLUCINATION, None),
                     (F.PROMPT_DEFECT, None)]:
        assert operators_for(cat, sub), (cat, sub)
    cfg = _cfg()
    ctx = FixContext(iteration=2, failures=[], cases={})
    for op in OPERATORS:
        res = op.apply(cfg, ctx)
        if op.needs_subset_eval:          # e.g. prompt_tournament: no evaluator -> no proposal
            assert res is None, op.name
            continue
        assert res is not None, op.name
        new, desc = res
        AgentConfig.model_validate(new.model_dump())
        assert new.retrieval.similarity_threshold <= new.refusal_policy.min_top_score
        assert config_diff(cfg, new), op.name
    rechunked, _ = next(o for o in OPERATORS if o.name == "rechunk_smaller").apply(cfg, ctx)
    assert rechunked.knowledge.collection_name.endswith("_i2")
    assert rechunked.chunking.chunk_size < cfg.chunking.chunk_size


def test_append_rule_and_leak_guard(scripted) -> None:
    cfg = _cfg()
    once = append_rule(cfg, "Answer every part.")
    assert "## Optimizer rules\n- Answer every part." in once.system_prompt
    assert append_rule(once, "Answer every part.").system_prompt == once.system_prompt
    assert leaks_case_facts("Say loans last 21 days.", [ANS]) == "21 days"
    assert leaks_case_facts("Read all passages before answering.", [ANS]) is None
    llm = scripted([json.dumps({"rule": "Books are borrowed for 21 days, always say so."})])
    op = next(o for o in OPERATORS if o.name == "llm_prompt_patch")
    ctx = FixContext(iteration=1, failures=[_res(ANS, False, facts_missing=["21 days"])],
                     cases={"a1": ANS}, llm=llm)
    new, desc = op.apply(cfg, ctx)
    assert "21 days" not in new.system_prompt.split("## Optimizer rules")[1]
    assert any("rejected" in n for n in ctx.notes)


# --- loop ---------------------------------------------------------------------------------------

def _sc(results: list[CaseResult], it: int) -> Scorecard:
    p = sum(r.passed for r in results)
    return Scorecard(iteration=it, total=len(results), passed=p,
                     mean_score=round(sum(r.score for r in results) / len(results), 3))


def _run_dir(tmp_path: Path, cases: list[EvalCase]) -> Path:
    run = tmp_path / "run-opt"
    run.mkdir()
    (run / "agent_config.json").write_text(_cfg().model_dump_json(), "utf-8")
    (run / "evals.json").write_text(GeneratedEvalSet(cases=cases, target=len(cases))
                                    .model_dump_json(), "utf-8")
    return run


class FakeEval:
    """Returns scripted per-case pass/fail per iteration; records configs it was given."""

    def __init__(self, plan: dict[int, dict[str, bool]], cases: list[EvalCase]) -> None:
        self.plan, self.cases, self.calls = plan, cases, []

    def __call__(self, cfg_path: Path, it: int):
        self.calls.append((it, AgentConfig.model_validate_json(cfg_path.read_text("utf-8"))))
        res = []
        for c in self.cases:
            ok = self.plan[it][c.id]
            # failed answerable cases look like retrieval misses (3 operators available)
            flags = [] if ok else (["missed_refusal"] if c.should_refuse else
                                   ["missing_facts", "expected_source_not_retrieved"])
            res.append(_res(c, ok, failure_flags=flags, facts_missing=[] if ok else
                            list(c.expected_key_facts),
                            retrieved=ok or c.should_refuse))
        return _sc(res, it), res, [{"result": r.model_dump(mode="json"), "agent": {}}
                                   for r in res]


def test_hard_cap_of_three_iterations(tmp_path: Path) -> None:
    ans3 = ANS2.model_copy(update={"id": "a3", "question": "How many renewals are allowed?"})
    cases = [ANS, ANS2, ans3]
    plan = {i: {"a1": False, "a2": False, "a3": False} for i in range(4)}
    plan[1]["a1"] = True                      # each iteration fixes one more retrieval miss
    plan[2] |= {"a1": True, "a2": True}
    plan[3] |= {"a1": True, "a2": True, "a3": True}
    fe = FakeEval(plan, cases)
    out = run_optimization(_run_dir(tmp_path, cases), max_iterations=10, target=1.01,
                           eval_fn=fe, db_path=tmp_path / "t.sqlite3")
    assert [e.iteration for e in out.entries] == [1, 2, 3] and len(fe.calls) == 4
    assert all(e.accepted for e in out.entries)
    assert out.final.passed == 3 and out.stop_reason.startswith("iteration cap")


def test_regression_is_reverted(tmp_path: Path) -> None:
    cases = [ANS, ANS2, OOS]
    plan = {0: {"a1": True, "a2": False, "o1": False},
            1: {"a1": False, "a2": False, "o1": True},   # fixes o1 but breaks a1 -> revert
            2: {"a1": True, "a2": False, "o1": False}}   # no change -> revert -> stop (2 in a row)
    fe = FakeEval(plan, cases)
    run = _run_dir(tmp_path, cases)
    out = run_optimization(run, target=0.99, eval_fn=fe, db_path=tmp_path / "t.sqlite3")
    e1 = out.entries[0]
    assert e1.accepted is False and e1.regressions == ["a1"] and e1.fixed == ["o1"]
    assert "REVERTED" in e1.decision_reason
    assert out.final_config.version == _cfg().version     # config restored
    assert out.final.passed == 1 and out.stop_reason.startswith("two consecutive")
    assert json.loads((run / "iterations.json").read_text("utf-8"))["final_iteration"] == 0
    md = (run / "iterations.md").read_text("utf-8")
    assert "REVERTED" in md and "Config diff" in md
    assert out.entries[0].target_category == F.WRONG_REFUSAL
    assert out.entries[0].config_diff and out.entries[0].score_before == pytest.approx(1 / 3)


def test_early_stop_when_target_reached(tmp_path: Path) -> None:
    cases = [ANS, ANS2]
    plan = {0: {"a1": True, "a2": True}}
    out = run_optimization(_run_dir(tmp_path, cases), target=0.9, eval_fn=FakeEval(plan, cases),
                           db_path=tmp_path / "t.sqlite3")
    assert out.entries == [] and out.stop_reason == "no failures remain"


def test_baseline_reused_from_iter_0(tmp_path: Path) -> None:
    cases = [ANS, ANS2]
    run = _run_dir(tmp_path, cases)
    plan = {0: {"a1": True, "a2": False}, 1: {"a1": True, "a2": True}}
    fe = FakeEval(plan, cases)
    sc, res, rows = fe(run / "agent_config.json", 0)
    (run / "iter_0").mkdir()
    (run / "iter_0" / "scorecard.json").write_text(sc.model_dump_json(), "utf-8")
    (run / "iter_0" / "results.json").write_text(json.dumps(rows), "utf-8")
    fe.calls.clear()
    out = run_optimization(run, target=0.99, eval_fn=fe, db_path=tmp_path / "t.sqlite3")
    assert [c[0] for c in fe.calls] == [1] and out.final.passed == 2


# --- report ------------------------------------------------------------------------------------

def test_report_is_honest(tmp_path: Path) -> None:
    cases = [ANS, ANS2, OOS]
    plan = {0: {"a1": True, "a2": False, "o1": False}, 1: {"a1": True, "a2": True, "o1": False},
            2: {"a1": True, "a2": True, "o1": False}, 3: {"a1": True, "a2": True, "o1": False}}
    run = _run_dir(tmp_path, cases)
    out = run_optimization(run, target=0.99, eval_fn=FakeEval(plan, cases),
                           db_path=tmp_path / "t.sqlite3")
    for it in range(0, 4):  # write the iteration files the report reads
        d = run / f"iter_{it}"
        d.mkdir(exist_ok=True)
        sc, res, rows = FakeEval(plan, cases)(run / "agent_config.json", it)
        (d / "results.json").write_text(json.dumps(rows), "utf-8")
        (d / "scorecard.json").write_text(sc.model_dump_json(), "utf-8")
    text = build_report(run)
    assert "## What still fails, and why" in text and "o1" in text and "wrong_refusal" in text
    assert "## Per-iteration scorecard" in text and "baseline" in text
    assert "## Limitations" in text and "## What I would do next" in text
    assert "100%" not in text
    assert "How reliable is the judge?" in text


def test_report_flags_possible_inflation(tmp_path: Path) -> None:
    cases = [ANS, ANS2]
    plan = {0: {"a1": True, "a2": True}}
    run = _run_dir(tmp_path, cases)
    run_optimization(run, target=0.9, eval_fn=FakeEval(plan, cases), db_path=tmp_path / "t.sqlite3")
    d = run / "iter_0"
    d.mkdir(exist_ok=True)
    sc, res, rows = FakeEval(plan, cases)(run / "agent_config.json", 0)
    (d / "results.json").write_text(json.dumps(rows), "utf-8")
    text = build_report(run)
    assert "Why this score may be inflated" in text
    assert "does not mean the agent is perfect" in text
