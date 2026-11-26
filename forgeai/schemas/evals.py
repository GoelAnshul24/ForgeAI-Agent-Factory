"""Eval cases, per-case judgements and scorecards (core req. 4, 5, 7)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from forgeai.schemas.optimization import FailureCategory

MIN_EVAL_CASES = 20


class EvalType(str, Enum):
    """Category of an eval case."""

    ANSWERABLE = "answerable"
    OUT_OF_SCOPE = "out_of_scope"
    EDGE_CASE = "edge_case"


class EvalCase(BaseModel):
    """One generated test case."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    type: EvalType
    question: str = Field(min_length=3)
    expected_sources: list[str] = Field(default_factory=list)
    expected_key_facts: list[str] = Field(default_factory=list)
    should_refuse: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> "EvalCase":
        if self.type == EvalType.OUT_OF_SCOPE and not self.should_refuse:
            raise ValueError("out_of_scope cases must have should_refuse=true")
        if self.type == EvalType.ANSWERABLE:
            if self.should_refuse:
                raise ValueError("answerable cases must have should_refuse=false")
            if not self.expected_sources or not self.expected_key_facts:
                raise ValueError("answerable cases need expected_sources and expected_key_facts")
        return self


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
