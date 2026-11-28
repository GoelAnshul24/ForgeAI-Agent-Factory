"""Critic–optimizer types (core req. 6)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

MAX_ITERATIONS = 3


class FailureCategory(str, Enum):
    """Diagnosis of why an eval case failed; each maps to a different targeted fix."""

    RETRIEVAL_MISS = "retrieval_miss"
    PROMPT_DEFECT = "prompt_defect"
    HALLUCINATION = "hallucination"
    WRONG_REFUSAL = "wrong_refusal"


class ChangeLogEntry(BaseModel):
    """One targeted change applied by the optimizer, with its measured effect."""

    model_config = ConfigDict(extra="forbid")

    iteration: int = Field(ge=1, le=MAX_ITERATIONS)
    what_changed: str = Field(min_length=3, description="e.g. 'retrieval.top_k 5 -> 8'")
    why: str = Field(min_length=3)
    target_category: FailureCategory
    failures_addressed: list[str] = Field(default_factory=list, description="Eval case ids")
    score_before: float = Field(ge=0.0, le=1.0, description="Pass rate before the change")
    score_after: float | None = Field(default=None, ge=0.0, le=1.0)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    # Step 9 fields (defaults keep older entries valid)
    operator: str = ""
    failure_subtype: str | None = None
    config_diff: list[str] = Field(default_factory=list)
    accepted: bool | None = None
    decision_reason: str = ""
    fixed: list[str] = Field(default_factory=list, description="Previously failing, now passing")
    regressions: list[str] = Field(default_factory=list,
                                   description="Previously passing, now failing")
    mean_score_before: float | None = None
    mean_score_after: float | None = None
    # Reproducibility re-check: every flipped case is re-run with both configs; only flips that
    # reproduce count as fixed / regressions, the rest are listed here as unstable (noise).
    rechecked: bool = False
    unstable: list[str] = Field(default_factory=list,
                                description="Flipped once but did not reproduce on re-check")
    score_after_confirmed: float | None = Field(
        default=None, ge=0.0, le=1.0,
        description="Pass rate before + confirmed fixed - confirmed regressions (the decision)")

    @property
    def delta(self) -> float | None:
        """Score change caused by this entry, once `score_after` is known."""
        return None if self.score_after is None else self.score_after - self.score_before


class ClassifiedFailure(BaseModel):
    """One failed case, its single category and the evidence for it."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: FailureCategory
    subtype: str | None = None
    evidence: list[str] = Field(default_factory=list)
    decided_by: str = "deterministic"
