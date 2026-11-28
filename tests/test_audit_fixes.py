"""Regression tests for the remaining-failure audit fixes (no LLM, no network).

1. Reproducible optimizer comparisons: seeded / fixed-temperature eval decoding, propagated through
   client wrappers, and a re-check that keeps sampling noise from deciding accept / revert.
2. Judge evidence: tool outputs reach both the deterministic grounding check and the LLM judge's
   budgeted prompt; citing the lookup tool counts as citing the table it read.
3. Eval-generator gates: no questions about "the documents"; prose questions must retrieve their
   own source passage.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from forgeai.judge.calibration import _case, _resp
from forgeai.judge.deterministic import (
    evidence_texts,
    grounding_check,
    render_tool_output,
    source_check,
)
from forgeai.judge.llm_judge import LLMJudge, budget_passages
from forgeai.llm.base import set_decoding_seed
from forgeai.llm.budget import BudgetedClient
from forgeai.llm.cloud_client import CloudClient
from forgeai.llm.factory import FallbackClient
from forgeai.llm.ollama_client import OllamaClient
from forgeai.optimizer import run_optimization
from forgeai.optimizer.loop import compare_runs, decide
from forgeai.runtime.models import ToolCallTrace
from forgeai.schemas.evals import EvalCase, Scorecard

from tests.test_optimizer import ANS, ANS2, OOS, FakeEval, _res, _run_dir

ROW = {"table": "parts_catalogue.csv", "total_matches": 1, "returned": 1, "truncated": False,
       "rows": [{"_row": 59, "part_number": "HVC-3417", "description": "expansion valve 12 kW",
                 "supplier": "Nordhavn Engineering", "unit_price_eur": "513.36",
                 "min_order_qty": "1", "stock_qty": "17"}]}


def _lookup(ok: bool = True) -> ToolCallTrace:
    return ToolCallTrace(tool="csv_lookup", ok=ok, prefetched=True, output=ROW if ok else None,
                         args={"table": "parts_catalogue.csv", "key_column": "description",
                               "key_value": "expansion valve 12 kW", "match": "exact"},
                         error=None if ok else "boom")


# --- 1a. seeded decoding ---------------------------------------------------------------------

class _Capture:
    def __init__(self, body: dict[str, Any]) -> None:
        self.payloads: list[dict[str, Any]] = []
        self.body = body

    def __call__(self, url: str, json: dict[str, Any], **kw: Any) -> httpx.Response:
        self.payloads.append(json)
        return httpx.Response(200, json=self.body, request=httpx.Request("POST", url))


def test_ollama_sends_seed_only_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    cap = _Capture({"message": {"content": "ok"}, "prompt_eval_count": 1, "eval_count": 1})
    monkeypatch.setattr(httpx, "post", cap)
    c = OllamaClient(model="m")
    c.chat([{"role": "user", "content": "hi"}], temperature=0.0)
    assert "seed" not in cap.payloads[-1]["options"]
    set_decoding_seed(c, 7)
    c.chat([{"role": "user", "content": "hi"}], temperature=0.0)
    assert cap.payloads[-1]["options"] == {"temperature": 0.0, "seed": 7}


def test_cloud_sends_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    cap = _Capture({"choices": [{"message": {"content": "ok"}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
    monkeypatch.setattr(httpx, "post", cap)
    c = CloudClient(model="m", base_url="http://x", api_key="k")
    set_decoding_seed(c, 11)
    c.chat([{"role": "user", "content": "hi"}], temperature=0.0)
    assert cap.payloads[-1]["seed"] == 11


def test_seed_propagates_through_wrappers(scripted) -> None:
    primary, fallback = scripted([]), scripted([])
    wrapped = BudgetedClient(FallbackClient(primary, fallback), max_calls=5)
    set_decoding_seed(wrapped, 3)
    assert wrapped.seed == wrapped.inner.seed == primary.seed == fallback.seed == 3
    set_decoding_seed(wrapped, None)
    assert primary.seed is None and fallback.seed is None


def test_run_eval_uses_reproducible_decoding(tmp_path: Path, scripted, monkeypatch) -> None:
    """The agent is evaluated at the eval temperature with the eval seed; the seed is restored
    afterwards and recorded in the scorecard."""
    from forgeai.docproc.models import Chunk, RetrievedChunk
    from forgeai.judge import run_eval
    from forgeai.schemas.evals import GeneratedEvalSet

    fixtures = Path(__file__).parent / "fixtures"
    run = tmp_path / "run-seed"
    run.mkdir()
    cfg = json.loads((fixtures / "agents" / "library_agent.json").read_text("utf-8"))
    cfg["knowledge"]["docs_dir"] = str((fixtures / "docs_library").resolve())
    cfg["temperature"] = 0.7
    (run / "agent_config.json").write_text(json.dumps(cfg), encoding="utf-8")
    case = EvalCase(id="ans-01", type="answerable", subtype="fact",
                    question="How long can I borrow a book?", expected_sources=["loans.md"],
                    expected_key_facts=["21 days"])
    (run / "evals.json").write_text(GeneratedEvalSet(cases=[case], target=1).model_dump_json(),
                                    encoding="utf-8")
    t = "Books may be borrowed for 21 days."
    chunk = Chunk(chunk_id="l1", text=t, source="loans.md", file_type="md", char_start=0,
                  char_end=len(t))
    reply = json.dumps({"answer": "Books can be borrowed for 21 days.", "sources": ["loans.md"],
                        "confidence": "high", "refused": False, "refusal_reason": None})
    seen: list[tuple[float, int | None]] = []
    llm = scripted([reply])
    orig = llm._chat_raw

    def spy(messages, temperature, json_schema):
        seen.append((temperature, llm.seed))
        return orig(messages, temperature, json_schema)

    monkeypatch.setattr(llm, "_chat_raw", spy)
    out = run_eval(run, llm=llm, retriever=lambda q, k: [RetrievedChunk(chunk=chunk, score=0.7)],
                   embed=None, db_path=tmp_path / "t.sqlite3",
                   calibration_path=tmp_path / "none.json")
    assert seen and seen[0] == (0.0, 7)          # eval decoding, not the config's 0.7
    assert llm.seed is None                       # restored
    assert out.scorecard.decoding == {"temperature": 0.0, "seed": 7}
    assert "seed 7" in (run / "iter_0" / "scorecard.md").read_text("utf-8")
    assert json.loads((run / "agent_config.json").read_text("utf-8"))["temperature"] == 0.7


# --- 1b. regression re-check -----------------------------------------------------------------

def _sc(results) -> Scorecard:
    return Scorecard(iteration=0, total=len(results), passed=sum(r.passed for r in results),
                     mean_score=0.8)


def test_compare_runs_separates_confirmed_flips_from_noise() -> None:
    before = [_res(ANS, True), _res(ANS2, False), _res(OOS, True)]
    after = [_res(ANS, False), _res(ANS2, True), _res(OOS, False)]

    def recheck(cfg: Path, ids: list[str]) -> dict[str, bool]:
        if cfg.name == "base.json":   # baseline config, re-run
            return {"a1": True, "a2": False, "o1": False}   # o1 fails under baseline too
        return {"a1": False, "a2": True, "o1": False}

    fixed, regr, unstable, rechecked = compare_runs(before, after, Path("base.json"),
                                                    Path("cand.json"), recheck)
    assert rechecked and fixed == ["a2"] and regr == ["a1"] and unstable == ["o1"]
    # without a re-check every flip counts (old behaviour)
    assert compare_runs(before, after, Path("b"), Path("c"), None) == (["a2"], ["a1", "o1"], [],
                                                                       False)


def test_noise_cannot_cause_an_accept() -> None:
    sc = Scorecard(iteration=0, total=4, passed=2, mean_score=0.7)
    new = Scorecard(iteration=1, total=4, passed=3, mean_score=0.8)
    accepted, confirmed, _ = decide(sc, new, fixed=[], regressions=[], unstable=["a2"],
                                    tolerance=0.01)
    assert not accepted and confirmed == 0.5
    accepted, confirmed, _ = decide(sc, new, fixed=["a2"], regressions=[], unstable=[],
                                    tolerance=0.01)
    assert accepted and confirmed == 0.75


def test_noise_regression_does_not_block_a_real_fix(tmp_path: Path) -> None:
    """The HR iteration-2 pattern: the change genuinely fixes o1, and a1 flips only because its
    answer was sampled differently. With the re-check the change is kept."""
    cases = [ANS, ANS2, OOS]
    plan = {0: {"a1": True, "a2": False, "o1": False},
            1: {"a1": False, "a2": False, "o1": True}}
    fe = FakeEval(plan, cases)
    rechecks: list[tuple[str, list[str]]] = []

    def recheck(cfg: Path, ids: list[str]) -> dict[str, bool]:
        rechecks.append((cfg.parent.name, ids))
        cand = cfg.parent.name.startswith("iter_")
        return {"a1": True, "o1": cand}           # a1 passes on both re-runs: noise

    run = _run_dir(tmp_path, cases)
    out = run_optimization(run, max_iterations=1, target=0.99, eval_fn=fe, recheck_fn=recheck,
                           db_path=tmp_path / "t.sqlite3")
    e = out.entries[0]
    assert e.rechecked and e.fixed == ["o1"] and e.regressions == [] and e.unstable == ["a1"]
    assert e.accepted and e.score_after_confirmed == pytest.approx(2 / 3, abs=1e-3)
    assert {r[0] for r in rechecks} == {"run-opt", "iter_1"}   # both configs re-run
    md = (run / "iterations.md").read_text("utf-8")
    assert "Unstable" in md and "a1" in md


def test_genuine_regression_is_still_reverted(tmp_path: Path) -> None:
    cases = [ANS, ANS2, OOS]
    plan = {0: {"a1": True, "a2": False, "o1": False},
            1: {"a1": False, "a2": False, "o1": True},
            2: {"a1": True, "a2": False, "o1": False}}
    fe = FakeEval(plan, cases)

    def recheck(cfg: Path, ids: list[str]) -> dict[str, bool]:
        cand = cfg.parent.name.startswith("iter_")
        return {"a1": not cand, "o1": cand}       # both flips reproduce

    out = run_optimization(_run_dir(tmp_path, cases), target=0.99, eval_fn=fe,
                           recheck_fn=recheck, db_path=tmp_path / "t.sqlite3")
    e = out.entries[0]
    assert e.fixed == ["o1"] and e.regressions == ["a1"] and not e.accepted
    assert len(out.entries) <= 3


# --- 2. tool evidence ------------------------------------------------------------------------

def test_tool_rows_are_readable_evidence_and_come_first() -> None:
    resp = _resp("x", tool_calls=[_lookup(), _lookup(ok=False)])
    ev = evidence_texts(resp)
    assert ev[0].startswith("[tool:csv_lookup] exact rows from table parts_catalogue.csv")
    assert "min order qty: 1" in ev[0] and "_row" not in ev[0]
    assert sum(e.startswith("[tool:") for e in ev) == 1          # failed calls are not evidence
    calc = render_tool_output("calculator", {"expression": "3*513.36", "result": 1540.08})
    assert "result: 1540.08" in calc


def test_tool_derived_answer_is_grounded_and_invented_number_is_not() -> None:
    q = "What is the minimum order quantity for the expansion valve 12 kW?"
    case = _case("t", q, ["1"])
    good = _resp("The expansion valve 12 kW from Nordhavn Engineering has a minimum order "
                 "quantity of 1 and costs 513.36 EUR.", tool_calls=[_lookup()])
    g = grounding_check(case, good)
    assert g.passed is True and not g.details["unsupported_numbers"]
    bad = _resp("The expansion valve 12 kW has a minimum order quantity of 25 and costs "
                "498.00 EUR.", tool_calls=[_lookup()])
    b = grounding_check(case, bad)
    assert b.passed is False and set(b.details["unsupported_numbers"]) >= {"25", "498"}
    # the same answer without the tool call is ungrounded (the numbers came only from the tool)
    no_tool = grounding_check(case, _resp(good.answer))
    assert no_tool.passed is False


def test_llm_judge_prompt_keeps_tool_outputs_when_passages_are_long() -> None:
    long_chunks = ["Passage text about suppliers and delivery terms. " * 40] * 3   # ~6000 chars
    resp = _resp("x", tool_calls=[_lookup()])
    resp.trace.retrieved = [resp.trace.retrieved[0].model_copy(update={"text": t})
                            for t in long_chunks]
    ev = evidence_texts(resp)
    case = _case("t", "What is the stock of the expansion valve 12 kW?", ["17"])
    prompt = LLMJudge(llm=None, votes=1).build_prompt(case, "grounded", "17 in stock.", [], ev)
    assert "stock qty: 17" in prompt and "min order qty: 1" in prompt
    assert prompt.count("Passage text about suppliers") >= 3      # every passage gets a share
    pieces = budget_passages(ev)
    assert len(pieces) == len(ev) and sum(map(len, pieces)) <= 3200 + 4 * len(pieces)


def test_budget_passages_redistributes_unused_share() -> None:
    out = budget_passages(["short", "y" * 5000], limit=1000)
    assert out[0] == "short" and len(out[1]) > 900


def test_citing_the_lookup_tool_cites_the_table_it_read() -> None:
    case = EvalCase(id="s", type="answerable", question="Stock of HVC-3417?",
                    expected_sources=["parts_catalogue.csv"], expected_key_facts=["17"])
    ok = source_check(case, _resp("17", ["tool:csv_lookup"], tool_calls=[_lookup()]))
    assert ok.passed is True
    # no successful lookup of that table -> the tool citation proves nothing
    bad = source_check(case, _resp("17", ["tool:csv_lookup"], tool_calls=[_lookup(ok=False)]))
    assert bad.passed is False


def test_classifier_sees_tool_outputs() -> None:
    from forgeai.optimizer.classifier import context_texts

    row = {"retrieved": [{"in_context": True, "text": "chunk"}],
           "tool_calls": [_lookup().model_dump(mode="json"),
                          _lookup(ok=False).model_dump(mode="json")]}
    texts = context_texts(row)
    assert len(texts) == 2 and "stock qty: 17" in texts[0] and texts[1] == "chunk"


# --- 3. eval-generator gates -----------------------------------------------------------------

@pytest.mark.parametrize("q, bad", [
    ("What are the employee benefits not covered in the documents?", True),
    ("Which topics are mentioned in the provided files?", True),
    ("What information is missing from your knowledge base?", True),
    ("What documents do I need to submit for a travel claim?", False),
    ("Which files must be attached to an expense report?", False),
    ("Is dental insurance covered by the company?", False),
])
def test_questions_about_the_documents_are_rejected(q: str, bad: bool) -> None:
    from forgeai.evals import trivially_bad

    assert (trivially_bad(q) is not None) is bad


def test_prose_question_must_retrieve_its_source_but_table_rows_are_exempt() -> None:
    from forgeai.docproc.models import Chunk, RetrievedChunk
    from forgeai.evals.generator import Candidate, EvalGenerator
    from forgeai.schemas.requirements import Requirements

    prose = Chunk(chunk_id="p1", text="Lost items must be returned within 5 working days. "
                  "Failure to do so may lead to disciplinary action.", source="conduct.md",
                  file_type="md", char_start=0, char_end=10)
    other = Chunk(chunk_id="p2", text="Annual leave is 25 days per year for all staff members.",
                  source="leave.md", file_type="md", char_start=0, char_end=10)
    row = Chunk(chunk_id="t1", text="part_number: VLV-4551; lead_time_days: 25; supplier: Kestrel",
                source="parts.csv", file_type="csv", char_start=0, char_end=10)

    def retr(q: str, k: int) -> list[RetrievedChunk]:
        return [RetrievedChunk(chunk=other, score=0.5)]      # never the expected chunk

    req = Requirements(brief="b", scope="Answer staff questions.", audience="staff", tone="plain",
                       must_answer_topics=["leave"], must_refuse_topics=[])
    gen = EvalGenerator(llm=None, chunks=[prose, other, row], retriever=retr, requirements=req,
                        embed=None)
    vague = Candidate(subtype="ambiguous", question="How long can I keep stuff before I give it "
                      "back?", facts=["5 working days"], refs=[prose],
                      answer="Within 5 working days.")
    assert gen._gate(vague) is False
    assert gen.log.dropped[-1].reason == "source_not_retrievable"
    table = Candidate(subtype="numeric_lookup", question="What is the lead time for VLV-4551 "
                      "from Kestrel?", facts=["25"], refs=[row], answer="25 days.")
    assert gen._gate(table) is True
