"""Structured requirements produced by the intake interviewer (core req. 1 & 2)."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_CLARIFYING_QUESTIONS = 5

AnswerSource = Literal["user", "answers_file", "auto"]


class ClarifyingQA(BaseModel):
    """One clarifying question asked of the requester and their answer."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3)
    answer: str = ""
    purpose: str = Field(default="", description="What the question decides (audience, scope, ...)")
    source: AnswerSource = Field(
        default="user", description="'auto' = proposed by the LLM and recorded as an assumption"
    )


class GroundabilityStatus(str, Enum):
    """How well the documents support a requested topic."""

    SUPPORTED = "supported"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"


class GroundabilityFlag(BaseModel):
    """Groundability verdict for one requested topic, with evidence."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1)
    status: GroundabilityStatus
    evidence_sources: list[str] = Field(
        default_factory=list, description="Document names that support the topic"
    )
    max_score: float | None = Field(default=None, description="Best retrieval similarity")
    action: str = Field(default="", description="What the guard did, e.g. 'moved to must_refuse'")
    note: str = ""


class Requirements(BaseModel):
    """The requirements document that drives agent generation.

    `must_answer_topics` may be empty after the groundability guard moved every requested
    topic to `must_refuse_topics`; the report then says so loudly.
    """

    model_config = ConfigDict(extra="forbid")

    brief: str = Field(default="", description="The original brief, verbatim")
    scope: str = Field(min_length=3, description="What the agent is for, in one or two sentences")
    audience: str = Field(min_length=2)
    tone: str = Field(min_length=2)
    must_answer_topics: list[str] = Field(default_factory=list)
    must_refuse_topics: list[str] = Field(default_factory=list)
    refuse_reasons: dict[str, str] = Field(
        default_factory=dict, description="Reason per must-refuse topic (e.g. not in documents)"
    )
    assumptions: list[str] = Field(
        default_factory=list, description="Decisions made without the requester's input"
    )
    clarifying_qa: list[ClarifyingQA] = Field(
        default_factory=list, max_length=MAX_CLARIFYING_QUESTIONS
    )
    groundability_flags: list[GroundabilityFlag] = Field(default_factory=list)

    @field_validator("must_answer_topics", "must_refuse_topics")
    @classmethod
    def _strip_and_dedupe(cls, topics: list[str]) -> list[str]:
        """Strip whitespace, drop empties and case-insensitive duplicates, keep order."""
        seen: set[str] = set()
        out: list[str] = []
        for t in (t.strip() for t in topics):
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)
        return out

    @model_validator(mode="after")
    def _refuse_wins_over_answer(self) -> "Requirements":
        """A topic listed in both lists is refused (the conservative choice)."""
        refuse = {t.lower() for t in self.must_refuse_topics}
        self.must_answer_topics = [t for t in self.must_answer_topics if t.lower() not in refuse]
        return self

    def unsupported_topics(self) -> list[str]:
        """Topics flagged as not groundable in the documents."""
        return [
            f.topic for f in self.groundability_flags
            if f.status == GroundabilityStatus.UNSUPPORTED
        ]

    def partial_topics(self) -> list[str]:
        """Topics only partly covered by the documents."""
        return [f.topic for f in self.groundability_flags if f.status == GroundabilityStatus.PARTIAL]
