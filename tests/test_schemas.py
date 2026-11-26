"""Schema validation: valid instances pass, invalid ones are rejected."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from forgeai.schemas import (
    AgentConfig,
    ChangeLogEntry,
    ChunkingParams,
    ClarifyingQA,
    EvalCase,
    EvalResult,
    EvalSet,
    EvalType,
    FailureCategory,
    GroundabilityFlag,
    GroundabilityStatus,
    Requirements,
    RetrievalParams,
    Scorecard,
)


def _req(**kw) -> Requirements:
    base = dict(scope="Answer questions about the widget manual", audience="operators",
                tone="concise", must_answer_topics=["setup"])
    base.update(kw)
    return Requirements(**base)


def _answerable(i: int) -> EvalCase:
    return EvalCase(id=f"a{i}", type=EvalType.ANSWERABLE, question="How do I set it up?",
                    expected_sources=["manual.pdf"], expected_key_facts=["press reset"])


# --- Requirements -----------------------------------------------------------

def test_requirements_valid_and_dedupes_topics() -> None:
    r = _req(must_answer_topics=[" setup ", "Setup", "maintenance", ""],
             groundability_flags=[GroundabilityFlag(topic="pricing", status="unsupported")])
    assert r.must_answer_topics == ["setup", "maintenance"]
    assert r.unsupported_topics() == ["pricing"]
    assert r.groundability_flags[0].status is GroundabilityStatus.UNSUPPORTED


def test_requirements_rejects_more_than_five_questions() -> None:
    qa = [ClarifyingQA(question=f"Question {i}?") for i in range(6)]
    with pytest.raises(ValidationError):
        _req(clarifying_qa=qa)


def test_requirements_refuse_wins_over_answer() -> None:
    r = _req(must_answer_topics=["setup", "pricing"], must_refuse_topics=["Pricing"])
    assert r.must_answer_topics == ["setup"]


@pytest.mark.parametrize("bad", [{"audience": ""}, {"scope": ""}, {"extra_field": 1},
                                 {"clarifying_qa": [{"question": "Q?", "source": "guess"}]}])
def test_requirements_invalid(bad: dict) -> None:
    with pytest.raises(ValidationError):
        _req(**bad)


# --- AgentConfig ------------------------------------------------------------

def test_agent_config_valid_roundtrip() -> None:
    cfg = AgentConfig(name="demo", system_prompt="You answer strictly from the provided context.",
                      tools=["calculator"])
    assert AgentConfig.model_validate_json(cfg.model_dump_json()) == cfg
    assert cfg.retrieval.top_k == 5


@pytest.mark.parametrize("bad", [
    {"system_prompt": "short"},
    {"tools": ["calculator", "calculator"]},
    {"retrieval": {"top_k": 0}},
    {"retrieval": {"similarity_threshold": 1.5}},
    {"code": "import os"},
])
def test_agent_config_invalid(bad: dict) -> None:
    data = {"name": "demo", "system_prompt": "You answer strictly from the provided context."}
    data.update(bad)
    with pytest.raises(ValidationError):
        AgentConfig(**data)


def test_chunk_overlap_must_be_smaller_than_size() -> None:
    with pytest.raises(ValidationError):
        ChunkingParams(chunk_size=200, chunk_overlap=200)
    assert RetrievalParams(top_k=8).top_k == 8


# --- Evals ------------------------------------------------------------------

def test_eval_case_types() -> None:
    oos = EvalCase(id="o1", type="out_of_scope", question="What is the weather?", should_refuse=True)
    edge = EvalCase(id="e1", type="edge_case", question="Setup, sort of?")
    assert oos.should_refuse and not edge.should_refuse


@pytest.mark.parametrize("bad", [
    {"type": "out_of_scope", "should_refuse": False},
    {"type": "answerable", "should_refuse": True,
     "expected_sources": ["m.pdf"], "expected_key_facts": ["x"]},
    {"type": "answerable", "expected_sources": [], "expected_key_facts": ["x"]},
    {"type": "bogus"},
])
def test_eval_case_invalid(bad: dict) -> None:
    data = {"id": "x", "question": "Some question?"}
    data.update(bad)
    with pytest.raises(ValidationError):
        EvalCase(**data)


def test_eval_set_requires_20_unique_cases() -> None:
    assert len(EvalSet(cases=[_answerable(i) for i in range(20)]).cases) == 20
    with pytest.raises(ValidationError):
        EvalSet(cases=[_answerable(i) for i in range(19)])
    with pytest.raises(ValidationError):
        EvalSet(cases=[_answerable(0)] * 20)


def test_scorecard_from_results() -> None:
    cases = [_answerable(0), _answerable(1),
             EvalCase(id="o1", type="out_of_scope", question="Weather today?", should_refuse=True)]

    def res(cid: str, passed: bool, cat: FailureCategory | None = None) -> EvalResult:
        return EvalResult(case_id=cid, answer="...", refused=False, grounded=passed,
                          correct=passed, refusal_correct=True, passed=passed,
                          failure_category=cat)

    sc = Scorecard.from_results(0, cases, [
        res("a0", True), res("a1", False, FailureCategory.RETRIEVAL_MISS),
        res("o1", False, FailureCategory.WRONG_REFUSAL),
    ])
    assert (sc.total, sc.passed) == (3, 1)
    assert sc.pass_rate == pytest.approx(1 / 3)
    assert sc.by_type["answerable"] == {"total": 2, "passed": 1}
    assert sc.failures_by_category == {"retrieval_miss": 1, "wrong_refusal": 1}


def test_scorecard_rejects_passed_gt_total() -> None:
    with pytest.raises(ValidationError):
        Scorecard(iteration=0, total=1, passed=2)


# --- Optimization -----------------------------------------------------------

def test_change_log_entry() -> None:
    e = ChangeLogEntry(iteration=1, what_changed="retrieval.top_k 5 -> 8",
                       why="answers missing facts present in docs", target_category="retrieval_miss",
                       failures_addressed=["a1"], score_before=0.6, score_after=0.7)
    assert e.delta == pytest.approx(0.1)
    assert e.target_category is FailureCategory.RETRIEVAL_MISS


@pytest.mark.parametrize("bad", [{"iteration": 4}, {"score_before": 1.2}, {"target_category": "vibes"}])
def test_change_log_entry_invalid(bad: dict) -> None:
    data = dict(iteration=1, what_changed="x -> y", why="because", target_category="prompt_defect",
                score_before=0.5)
    data.update(bad)
    with pytest.raises(ValidationError):
        ChangeLogEntry(**data)
