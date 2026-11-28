"""Eval cases, per-case judgements and scorecards (core req. 4, 5, 7)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from forgeai.schemas.optimization import FailureCategory

MIN_EVAL_CASES = 20


class EvalType(str, Enum):
    """Category of an eval case."""

    ANSWERABLE = "answerable"
    OUT_OF_SCOPE = "out_of_scope"
    EDGE_CASE = "edge_case"


EvalSubtype = Literal[
    "fact", "ambiguous", "cross_document", "false_premise", "numeric_lookup",
    "refuse_topic", "unanswerable_in_domain",
]
ExpectedBehavior = Literal["answer", "refuse", "correct_premise"]


class SourceRef(BaseModel):
    """The exact chunk a case was generated from."""

    model_config = ConfigDict(extra="forbid")

    source: str
    chunk_id: str
    page: int | None = None
    section: str | None = None


class CaseProvenance(BaseModel):
    """How a case was generated and what retrieval made of it (information for the Judge)."""

    model_config = ConfigDict(extra="forbid")

    prompt_id: str = ""
    round: int = Field(default=1, ge=1)
    retrieval_best_score: float | None = None
    source_rank: int | None = Field(
        default=None, description="1-based rank of the source chunk in the agent's retrieval; "
                                  "None if not retrieved in top_k"
    )


class EvalCase(BaseModel):
    """One generated test case."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    type: EvalType
    question: str = Field(min_length=3)
    expected_sources: list[str] = Field(default_factory=list)
    expected_key_facts: list[str] = Field(default_factory=list)
    should_refuse: bool = False
    subtype: EvalSubtype | None = None
    expected_behavior: ExpectedBehavior = "answer"
    source_refs: list[SourceRef] = Field(default_factory=list)
    provenance: CaseProvenance = Field(default_factory=CaseProvenance)

    @model_validator(mode="after")
    def _consistent(self) -> "EvalCase":
        if self.type == EvalType.OUT_OF_SCOPE:
            if not self.should_refuse:
                raise ValueError("out_of_scope cases must have should_refuse=true")
            self.expected_behavior = "refuse"
        if self.should_refuse and self.expected_behavior != "refuse":
            raise ValueError("should_refuse cases must have expected_behavior='refuse'")
        if self.type == EvalType.ANSWERABLE:
            if self.should_refuse:
                raise ValueError("answerable cases must have should_refuse=false")
            if not self.expected_sources or not self.expected_key_facts:
                raise ValueError("answerable cases need expected_sources and expected_key_facts")
        if self.subtype == "false_premise":
            if self.should_refuse or self.expected_behavior != "correct_premise":
                raise ValueError("false_premise cases expect correct_premise, not a refusal")
            if not self.expected_key_facts:
                raise ValueError("false_premise cases need the correct fact as a key fact")
        if self.expected_behavior == "correct_premise" and self.subtype != "false_premise":
            raise ValueError("correct_premise is only valid for false_premise cases")
        if self.subtype == "cross_document" and len(set(self.expected_sources)) < 2:
            raise ValueError("cross_document cases need at least two distinct sources")
        return self


class DroppedCase(BaseModel):
    """A candidate rejected by a quality gate (kept in the generation log)."""

    model_config = ConfigDict(extra="forbid")

    type: EvalType
    subtype: EvalSubtype | None = None
    question: str
    reason: str = Field(description="Gate that rejected it, e.g. fact_not_in_source")
    details: str = ""
    round: int = 1


class GeneratedEvalSet(BaseModel):
    """What the eval generator produced. No minimum length: a shortfall is stored honestly."""

    model_config = ConfigDict(extra="forbid")

    cases: list[EvalCase]
    target: int = Field(ge=1)
    target_by_type: dict[str, int] = Field(default_factory=dict)
    counts_by_type: dict[str, int] = Field(default_factory=dict)
    counts_by_subtype: dict[str, int] = Field(default_factory=dict)
    shortfall: dict[str, int] = Field(default_factory=dict, description="type -> missing cases")
    meets_minimum: bool = False
    rounds: int = 1
    prompts: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def _unique_ids(self) -> "GeneratedEvalSet":
        ids = [c.id for c in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("eval case ids must be unique")
        return self

    def as_eval_set(self) -> "EvalSet":
        """The strict `EvalSet` (raises if fewer than MIN_EVAL_CASES cases)."""
        return EvalSet(cases=self.cases)


class EvalSet(BaseModel):
    """A full generated eval set."""

    model_config = ConfigDict(extra="forbid")

    cases: list[EvalCase] = Field(min_length=MIN_EVAL_CASES)

    @model_validator(mode="after")
    def _unique_ids(self) -> "EvalSet":
        ids = [c.id for c in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("eval case ids must be unique")
        return self


class EvalResult(BaseModel):
    """Judgement of the agent's answer to one eval case."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    answer: str
    retrieved_sources: list[str] = Field(default_factory=list)
    refused: bool
    grounded: bool
    correct: bool
    refusal_correct: bool
    passed: bool
    facts_matched: list[str] = Field(default_factory=list)
    facts_missing: list[str] = Field(default_factory=list)
    judge_notes: str = ""
    failure_category: FailureCategory | None = Field(
        default=None, description="Set by the critic for failed cases"
    )


class Scorecard(BaseModel):
    """Aggregate scores for one evaluation pass (one iteration)."""

    model_config = ConfigDict(extra="forbid")

    iteration: int = Field(ge=0)
    total: int = Field(ge=0)
    passed: int = Field(ge=0)
    by_type: dict[str, dict[str, int]] = Field(
        default_factory=dict, description='e.g. {"answerable": {"total": 12, "passed": 9}}'
    )
    failures_by_category: dict[str, int] = Field(default_factory=dict)
    # Step 8 (judge) fields, all optional so older scorecards still validate
    mean_score: float | None = None
    pass_threshold: float | None = None
    by_subtype: dict[str, dict[str, int]] = Field(default_factory=dict)
    failure_flags: dict[str, int] = Field(default_factory=dict)
    llm_judged_cases: int = 0
    disagreements: int = 0
    judge_model: str = ""
    agent_model: str = ""
    same_model: bool = False
    judge_reliability: dict[str, Any] | None = None
    # Decoding used for the agent during this eval (reproducible evaluation)
    decoding: dict[str, Any] | None = None

    @property
    def pass_rate(self) -> float:
        """Fraction of cases passed (0.0 when empty)."""
        return self.passed / self.total if self.total else 0.0

    @model_validator(mode="after")
    def _passed_le_total(self) -> "Scorecard":
        if self.passed > self.total:
            raise ValueError("passed cannot exceed total")
        return self

    @classmethod
    def from_results(cls, iteration: int, cases: list[EvalCase], results: list[EvalResult]) -> "Scorecard":
        """Build a scorecard from cases and their results (matched by id)."""
        type_of = {c.id: c.type.value for c in cases}
        by_type: dict[str, dict[str, int]] = {}
        cats: dict[str, int] = {}
        for r in results:
            bucket = by_type.setdefault(type_of.get(r.case_id, "unknown"), {"total": 0, "passed": 0})
            bucket["total"] += 1
            bucket["passed"] += int(r.passed)
            if not r.passed and r.failure_category:
                key = r.failure_category.value
                cats[key] = cats.get(key, 0) + 1
        return cls(
            iteration=iteration,
            total=len(results),
            passed=sum(r.passed for r in results),
            by_type=by_type,
            failures_by_category=cats,
        )
