"""Judge outputs (core req. 5): per-check results and per-case verdicts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Criterion = Literal["correct", "grounded", "refusal"]
DecidedBy = Literal["deterministic", "llm", "n/a"]
FailureFlag = Literal[
    "wrongful_refusal", "missed_refusal", "missing_facts", "ungrounded_claims",
    "unsupported_numbers", "missing_sources", "format_violation",
    "expected_source_not_retrieved",
]


class CheckResult(BaseModel):
    """One deterministic check. `passed=None` means ambiguous (a gray zone for the LLM)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool | None
    score: float = Field(ge=0.0, le=1.0)
    details: dict[str, Any] = Field(default_factory=dict)


class JudgeVerdict(BaseModel):
    """LLM output for one rubric criterion."""

    model_config = ConfigDict(extra="forbid")

    verdict: Literal["yes", "no"]
    justification: str = Field(default="", max_length=300)


class Disagreement(BaseModel):
    """Deterministic signal and LLM majority disagreed (the deterministic one won)."""

    model_config = ConfigDict(extra="forbid")

    criterion: Criterion
    deterministic: bool
    llm: bool
    note: str = ""


class CaseResult(BaseModel):
    """The judged outcome of one eval case."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    type: str
    subtype: str | None = None
    expected_behavior: str
    question: str
    answer: str
    sources: list[str] = Field(default_factory=list)
    refused: bool
    refused_correctly: bool
    correct: bool | None = None
    grounded: bool | None = None
    fact_coverage: float = 0.0
    facts_matched: list[str] = Field(default_factory=list)
    facts_missing: list[str] = Field(default_factory=list)
    sources_ok: bool = True
    format_ok: bool = True
    score: float = Field(ge=0.0, le=1.0)
    passed: bool
    failure_flags: list[FailureFlag] = Field(default_factory=list)
    decided_by: dict[str, DecidedBy] = Field(default_factory=dict)
    llm_votes: dict[str, list[str]] = Field(default_factory=dict)
    disagreements: list[Disagreement] = Field(default_factory=list)
    checks: list[CheckResult] = Field(default_factory=list)
    judge_notes: list[str] = Field(default_factory=list)
    best_retrieval_score: float | None = None
    expected_source_retrieved: bool | None = None
    agent_latency_ms: float = 0.0
    agent_tokens: int = 0
