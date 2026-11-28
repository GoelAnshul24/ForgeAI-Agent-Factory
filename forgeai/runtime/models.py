"""Runtime response and trace models. The trace is the Judge's evidence, so it is complete."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from forgeai.schemas.agent_config import Confidence

RefusalKind = Literal["low_retrieval_score", "must_refuse_topic", "model", "fallback",
                      "soft_refusal", "low_question_support"]
Fallback = Literal["repaired", "plain_text", "safe_refusal", "incomplete_object"]


class TraceChunk(BaseModel):
    """One retrieved chunk as seen by the agent."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    source: str
    page: int | None = None
    section: str | None = None
    score: float
    in_context: bool = Field(description="True if the chunk was shown to the LLM")
    text: str


class ToolCallTrace(BaseModel):
    """One tool call requested by the model and its result."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    output: Any = None
    error: str | None = None
    latency_ms: float = 0.0
    prefetched: bool = Field(
        default=False, description="Executed by the runtime before the LLM call (table prefetch)"
    )


class Trace(BaseModel):
    """Everything that happened while answering one question."""

    model_config = ConfigDict(extra="forbid")

    question: str
    retrieval_query: str
    retrieved: list[TraceChunk] = Field(default_factory=list)
    best_score: float = 0.0
    question_coverage: float | None = Field(
        default=None, description="Share of the question's content words found in the context"
    )
    steps: list[str] = Field(default_factory=list, description="Decision path, in order")
    tool_calls: list[ToolCallTrace] = Field(default_factory=list)
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    raw_outputs: list[str] = Field(default_factory=list, description="Model replies (truncated)")
    claimed_sources: list[str] = Field(default_factory=list)
    dropped_sources: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    fallback: Fallback | None = None


class AgentResponse(BaseModel):
    """The output contract fields plus refusal metadata and the full trace."""

    model_config = ConfigDict(extra="forbid")

    answer: str
    sources: list[str] = Field(default_factory=list)
    confidence: Confidence
    refused: bool
    refusal_reason: str | None = None
    refusal_kind: RefusalKind | None = None
    citations_verified: bool = Field(
        default=True, description="False if a claimed source was not retrieved or none remain"
    )
    trace: Trace

    def contract_view(self) -> dict[str, Any]:
        """Just the output-contract fields (what an end user / API returns)."""
        return {"answer": self.answer, "sources": self.sources, "confidence": self.confidence,
                "refused": self.refused, "refusal_reason": self.refusal_reason}
