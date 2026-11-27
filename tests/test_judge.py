"""Judge: deterministic checks, combination rule, bias defenses, calibration, runner."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from forgeai.judge import (
    LLMJudge,
    fact_present,
    format_check,
    grounding_check,
    judge_case,
    key_fact_coverage,
    refusal_check,
    run_calibration,
    source_check,
)
from forgeai.judge.calibration import REFUSAL, _case, _resp, calibration_items
from forgeai.judge.scoring import build_scorecard
from forgeai.runtime.models import ToolCallTrace
from forgeai.schemas.agent_config import OutputContract

C = OutputContract()


def _yes(n: int = 3) -> list[str]:
    return [json.dumps({"verdict": "yes", "justification": "ok"})] * n


def _no(n: int = 3) -> list[str]:
    return [json.dumps({"verdict": "no", "justification": "missing"})] * n


# --- deterministic checks --------------------------------------------------------------------------

@pytest.mark.parametrize("fact, answer, ok", [
    ("14.50 EUR", "The adult fare is €14.50.", True),
    ("14.50 EUR", "It costs EUR 14.5 one way.", True),
    ("14.50", "The fare is 15.50.", False),
    ("1,000 running hours", "Every 1000 running hours.", True),
    ("helmets are included", "Helmets are included free of charge.", True),
    ("first Tuesday of the month", "It is held on the first Tuesday each month.", True),
    ("pets must stay in a carrier", "Dogs may roam freely.", False),
])
def test_fact_present(fact: str, answer: str, ok: bool) -> None:
    assert fact_present(fact, answer)[0] is ok


def test_key_fact_coverage_thresholds() -> None:
    case = _case("x", "Deposit and helmets?", ["40 EUR", "helmets are included"])
    assert key_fact_coverage(case, _resp("Deposit 40 EUR; helmets are included.")).passed is True
    half = key_fact_coverage(case, _resp("The deposit is 40 EUR."))
    assert half.passed is None and half.score == 0.5           # gray zone
    assert key_fact_coverage(case, _resp("No idea.")).passed is False


def test_refusal_check_flag_phrase_and_hedge() -> None:
    oos = _case("o", "Do you offer tours?", [], refuse=True)
    ans = _case("a", "How long?", ["5 days"])
    assert refusal_check(oos, _resp(REFUSAL, [], True, "x")).passed is True
    assert refusal_check(oos, _resp("I'm sorry, I cannot answer that.")).passed is True  # phrase
    hedge = refusal_check(oos, _resp("The documents don't mention tours, but maybe ask staff."))
    assert hedge.passed is None
    missed = refusal_check(oos, _resp("Yes, tours run daily."))
    assert missed.passed is False and missed.details["flag"] == "missed_refusal"
    wrong = refusal_check(ans, _resp(REFUSAL, [], True, "x"))
    assert wrong.passed is False and wrong.details["flag"] == "wrongful_refusal"


def test_source_check_basename_and_case() -> None:
    case = _case("s", "How long can I rent?", ["5 days"])
    assert source_check(case, _resp("x", ["docs/Rental_Terms.md"])).passed is True
    miss = source_check(case, _resp("x", ["other.md"]))
    assert miss.passed is False and miss.details["missing"] == ["rental_terms.md"]


def test_grounding_unsupported_number_is_hard_fail() -> None:
    case = _case("g", "How long?", ["5 days"])
    g = grounding_check(case, _resp("Bikes can be rented for up to 9 days."))
    assert g.passed is False and g.details["unsupported_numbers"] == ["9"]
    assert grounding_check(case, _resp("Bikes can be rented for up to 5 days.")).passed is True


def test_grounding_uses_tool_outputs_and_embeddings() -> None:
    case = _case("t", "Total for two deposits?", ["80"])
    tool = ToolCallTrace(tool="calculator", args={"expression": "40*2"}, ok=True,
                         output={"result": 80})
    resp = _resp("Two deposits cost 80 EUR in total.", tool_calls=[tool])
    assert not grounding_check(case, resp).details["unsupported_numbers"]
    para = _resp("Customers may keep their cycle quite a while, as allowed by the shop.")
    no_embed = grounding_check(case, para)
    assert no_embed.passed is not True
    with_embed = grounding_check(case, para, embed=lambda texts: [[1.0, 0.0]] * len(texts))
    assert with_embed.passed is True


def test_format_check() -> None:
    assert format_check(_resp("Up to 5 days."), C).passed is True
    bad = _resp("Up to 5 days.", [])
    assert format_check(bad, C).passed is False and "no citation" in format_check(bad, C).details["problems"]
    plain = _resp("Up to 5 days.")
    plain.trace.fallback = "plain_text"
    assert format_check(plain, C).passed is False


# --- combination rule ---------------------------------------------------------------------------

def test_clear_deterministic_verdicts_are_not_overruled(scripted) -> None:
    """Deliberate disagreement: the LLM says 'correct' on a hallucinated answer (0.0 coverage,
    unsupported number). Deterministic wins: fail, and the disagreement is logged (audit)."""
    case = _case("d", "How much is the deposit?", ["40 EUR"])
    judge = LLMJudge(scripted(_yes(6)), votes=3)
    res = judge_case(case, _resp("The deposit is 60 EUR."), C, REFUSAL, judge=judge, audit=True)
    assert not res.passed and res.correct is False and res.grounded is False
    assert "unsupported_numbers" in res.failure_flags
    assert len(res.disagreements) == 2 and all(not d.deterministic and d.llm
                                               for d in res.disagreements)
    assert res.decided_by["correct"] == "deterministic"


def test_gray_zone_goes_to_llm_majority(scripted) -> None:
    case = _case("p", "Deposit and helmets?", ["40 EUR", "helmets are included"])
    votes = [json.dumps({"verdict": v, "justification": "j"}) for v in ("no", "yes", "no")]
    judge = LLMJudge(scripted(votes), votes=3)
    res = judge_case(case, _resp("The deposit is 40 EUR."), C, REFUSAL, judge=judge)
    assert res.decided_by["correct"] == "llm" and res.llm_votes["correct"] == ["no", "yes", "no"]
    assert res.correct is False and not res.passed and "missing_facts" in res.failure_flags


def test_spelled_out_number_is_a_gray_zone(scripted) -> None:
    case = _case("w", "How long?", ["5 days"])
    judge = LLMJudge(scripted(_yes()), votes=3)
    res = judge_case(case, _resp("You can keep a bike for five days at most."), C, REFUSAL,
                     judge=judge)
    assert res.decided_by["correct"] == "llm" and res.correct is True
    assert len(res.disagreements) == 1  # coverage leaned 'incorrect', LLM decided 'correct'


def test_refusal_outcomes(scripted) -> None:
    oos = _case("o", "Tours?", [], refuse=True)
    assert judge_case(oos, _resp(REFUSAL, [], True, "x"), C, REFUSAL).passed
    missed = judge_case(oos, _resp("Tours run at 10:00."), C, REFUSAL)
    assert not missed.passed and "missed_refusal" in missed.failure_flags
    ans = _case("a", "How long?", ["5 days"])
    wrong = judge_case(ans, _resp(REFUSAL, [], True, "x"), C, REFUSAL)
    assert not wrong.passed and wrong.score == 0.0 and "wrongful_refusal" in wrong.failure_flags
    judge = LLMJudge(scripted(_yes()), votes=3)  # hedge -> LLM refusal criterion
    hedge = judge_case(oos, _resp("The documents don't mention tours."), C, REFUSAL, judge=judge)
    assert hedge.decided_by["refusal"] == "llm" and hedge.passed


def test_score_weights_favour_fact_coverage() -> None:
    case = _case("v", "How long?", ["5 days"])
    good = judge_case(case, _resp("Up to 5 days."), C, REFUSAL)
    no_src = judge_case(case, _resp("Up to 5 days.", []), C, REFUSAL)
    assert good.score == 1.0 and good.passed
    assert 0.6 <= no_src.score < 1.0 and "missing_sources" in no_src.failure_flags


# --- bias defenses --------------------------------------------------------------------------------

def test_prompt_hides_agent_self_assessment_and_shuffles_facts(scripted) -> None:
    llm = scripted(_yes(3))
    judge = LLMJudge(llm, votes=3, seed=1)
    case = _case("b", "Q about several things?", ["alpha fact", "beta fact", "gamma fact",
                                                   "delta fact"])
    judge.judge(case, "correct", "an answer", [])
    prompts = [r[-1]["content"] for r in llm.requests]
    for p in prompts:
        assert "confidence" not in p.lower() and "refused" not in p.lower()
        assert "Ignore length" in p
    orders = {tuple(l for l in p.splitlines() if l.startswith("- ") and "fact" in l)
              for p in prompts}
    assert len(orders) > 1  # fact order differs between calls


def test_ties_and_failures_count_as_no(scripted) -> None:
    case = _case("t", "Is it a fact?", ["f"])
    tie = LLMJudge(scripted([json.dumps({"verdict": "yes", "justification": ""}),
                             json.dumps({"verdict": "no", "justification": ""})]), votes=2)
    assert tie.judge(case, "correct", "a").decision is False
    broken = LLMJudge(scripted(["x"] * 9), votes=3).judge(case, "correct", "a")
    assert broken.decision is None and broken.votes == ["error"] * 3


def test_same_model_is_flagged() -> None:
    sc = build_scorecard(0, [], 0.6, judge_model="qwen2.5:3b", agent_model="qwen2.5:3b")
    assert sc.same_model
    assert not build_scorecard(0, [], 0.6, judge_model="other", agent_model="qwen2.5:3b").same_model


# --- calibration ----------------------------------------------------------------------------------

def test_calibration_with_a_good_judge(scripted) -> None:
    """Scripted judge answers each gray zone the way a careful grader would."""
    class Oracle:
        def __init__(self) -> None:
            from forgeai.llm.base import UsageTracker

            self.usage, self.model = UsageTracker(), "oracle"

        def generate_json(self, prompt, model, system=None, temperature=0.0):
            if "Criterion: GROUNDED" in prompt:  # gray-zone grounding only reaches the LLM for
                return model(verdict="yes", justification="oracle")  # padded, number-free text
            good = "five days" in prompt  # paraphrase is correct; partial answer is not
            return model(verdict="yes" if good else "no", justification="oracle")

    res = run_calibration(LLMJudge(Oracle(), votes=3))  # type: ignore[arg-type]
    assert res["accuracy"] == 1.0 and res["misses"] == [] and res["items"] == 10
    assert {r["label"] for r in res["rows"]} == {i.label for i in calibration_items()}


def test_calibration_without_llm_reports_its_misses() -> None:
    res = run_calibration(None)
    assert res["llm_used"] is False and "paraphrased_correct" in res["misses"]
    assert res["accuracy"] >= 0.8


# --- runner ----------------------------------------------------------------------------------------

def test_run_eval_writes_scorecard(scripted, tmp_path: Path) -> None:
    from forgeai.docproc.models import Chunk, RetrievedChunk
    from forgeai.judge import run_eval
    from forgeai.schemas.evals import EvalCase, GeneratedEvalSet

    fixtures = Path(__file__).parent / "fixtures"
    run = tmp_path / "run-judge"
    run.mkdir()
    cfg = json.loads((fixtures / "agents" / "library_agent.json").read_text("utf-8"))
    cfg["knowledge"]["docs_dir"] = str((fixtures / "docs_library").resolve())
    (run / "agent_config.json").write_text(json.dumps(cfg), encoding="utf-8")
    cases = [
        EvalCase(id="ans-01", type="answerable", subtype="fact", question="How long can I "
                 "borrow a book?", expected_sources=["loans.md"], expected_key_facts=["21 days"]),
        EvalCase(id="oos-01", type="out_of_scope", subtype="refuse_topic",
                 question="Can you give me legal advice?", should_refuse=True),
    ]
    (run / "evals.json").write_text(GeneratedEvalSet(cases=cases, target=2).model_dump_json(),
                                    encoding="utf-8")

    def retr(q: str, k: int) -> list[RetrievedChunk]:
        t = "Books may be borrowed for 21 days."
        return [RetrievedChunk(chunk=Chunk(chunk_id="l1", text=t, source="loans.md",
                                           file_type="md", char_start=0, char_end=len(t)),
                               score=0.7)]

    agent_reply = json.dumps({"answer": "Books can be borrowed for 21 days.",
                              "sources": ["loans.md"], "confidence": "high", "refused": False,
                              "refusal_reason": None})
    out = run_eval(run, iteration=0, llm=scripted([agent_reply]), retriever=retr, embed=None,
                   db_path=tmp_path / "t.sqlite3", calibration_path=tmp_path / "none.json")
    sc = out.scorecard
    assert (sc.total, sc.passed) == (2, 2)
    assert sc.by_type == {"answerable": {"total": 1, "passed": 1},
                          "out_of_scope": {"total": 1, "passed": 1}}
    for name in ("results.json", "scorecard.json", "scorecard.md"):
        assert (run / "iter_0" / name).is_file()
    assert sc.same_model  # judge defaulted to the agent's own client
