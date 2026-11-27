"""Groundability guard report (core req. 2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from forgeai.schemas.requirements import GroundabilityStatus

GroundabilityPolicy = Literal["block", "downgrade_to_refuse", "warn"]

_ORDER = {
    GroundabilityStatus.UNSUPPORTED: 0,
    GroundabilityStatus.PARTIAL: 1,
    GroundabilityStatus.SUPPORTED: 2,
}


def most_conservative(*verdicts: GroundabilityStatus | None) -> GroundabilityStatus:
    """The least-supported verdict among those given (None values are ignored)."""
    present = [v for v in verdicts if v is not None]
    if not present:
        return GroundabilityStatus.UNSUPPORTED
    return min(present, key=lambda v: _ORDER[v])


class GroundabilityThresholds(BaseModel):
    """Deterministic thresholds on cosine similarity of retrieved evidence."""

    model_config = ConfigDict(extra="forbid")

    supported_min_score: float = Field(default=0.45, ge=0, le=1)
    partial_min_score: float = Field(default=0.30, ge=0, le=1)
    min_supporting_chunks: int = Field(
        default=1, ge=1, description="Chunks >= partial_min_score needed for 'supported'"
    )
    supported_min_coverage: float = Field(
        default=0.66, ge=0, le=1,
        description="Share of the topic's content words found in the evidence for 'supported' "
                    "(0.66, not 0.67: 2 of 3 words = 0.667 must pass)",
    )
    partial_min_coverage: float = Field(default=0.5, ge=0, le=1)
    top_k: int = Field(default=5, ge=1, le=20)


class EvidenceSnippet(BaseModel):
    """One retrieved chunk used as evidence."""

    model_config = ConfigDict(extra="forbid")

    source: str
    page: int | None = None
    section: str | None = None
    score: float
    text: str


class TopicVerdict(BaseModel):
    """Guard decision for one requested topic."""

    model_config = ConfigDict(extra="forbid")

    topic: str
    verdict: GroundabilityStatus
    deterministic_verdict: GroundabilityStatus
    llm_verdict: GroundabilityStatus | None = None
    llm_reason: str = ""
    disagreement: bool = False
    max_score: float
    supporting_chunks: int
    lexical_coverage: float = Field(default=1.0, description="Topic content words found in evidence")
    missing_terms: list[str] = Field(default_factory=list)
    evidence: list[EvidenceSnippet] = Field(default_factory=list)
    action: str = ""


class GroundabilityReport(BaseModel):
    """Per-topic verdicts plus the policy outcome."""

    model_config = ConfigDict(extra="forbid")

    policy: GroundabilityPolicy
    thresholds: GroundabilityThresholds
    topics: list[TopicVerdict]
    blocked: bool = False
    warnings: list[str] = Field(default_factory=list)
    dropped_refusals: list[str] = Field(
        default_factory=list,
        description="Assumed must-refuse topics removed because the documents cover them",
    )
    restored_topics: list[str] = Field(
        default_factory=list,
        description="Requested subjects the requirements writer dropped, restored before checks",
    )
    llm_check_prompt: str | None = None

    def by_verdict(self, status: GroundabilityStatus) -> list[TopicVerdict]:
        """Topics with the given final verdict."""
        return [t for t in self.topics if t.verdict == status]

    def counts(self) -> dict[str, int]:
        """Number of topics per verdict."""
        return {s.value: len(self.by_verdict(s)) for s in GroundabilityStatus}
