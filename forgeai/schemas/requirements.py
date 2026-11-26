"""Structured requirements produced by the intake interviewer (core req. 1 & 2)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_CLARIFYING_QUESTIONS = 5


class ClarifyingQA(BaseModel):
    """One clarifying question asked of the requester and their answer."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3)
    answer: str = ""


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
    note: str = ""


class Requirements(BaseModel):
    """The requirements document that drives agent generation."""

    model_config = ConfigDict(extra="forbid")

    scope: str = Field(min_length=3, description="What the agent is for, in one or two sentences")
    audience: str = Field(min_length=2)
    tone: str = Field(min_length=2)
    must_answer_topics: list[str] = Field(min_length=1)
    must_refuse_topics: list[str] = Field(default_factory=list)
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

    def unsupported_topics(self) -> list[str]:
        """Topics flagged as not groundable in the documents."""
        return [
            f.topic for f in self.groundability_flags
            if f.status == GroundabilityStatus.UNSUPPORTED
        ]
