"""Declarative agent definition (core req. 3).

A generated agent is *only* this validated config. The shared runtime interprets it;
ForgeAI never generates executable code. `extra="forbid"` everywhere means a config
cannot smuggle in fields the runtime does not understand.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ChunkingStrategy = Literal["fixed", "paragraph", "sentence_window"]
Confidence = Literal["high", "medium", "low"]
RefusalCondition = Literal["no_context", "low_retrieval_score", "must_refuse_topic"]

ANSWER_FIELDS: tuple[str, ...] = ("answer", "sources", "confidence", "refused", "refusal_reason")


class ChunkingParams(BaseModel):
    """How documents are split before indexing.

    Strategies:
      - ``fixed``: character windows of ``chunk_size`` advancing by ``chunk_size - chunk_overlap``.
      - ``paragraph``: packs whole paragraphs up to ``chunk_size``; starts a new chunk at each
        heading; oversize paragraphs fall back to ``fixed``.
      - ``sentence_window``: packs whole sentences up to ``chunk_size``; consecutive chunks
        share trailing sentences totalling at most ``chunk_overlap`` characters.
    """

    model_config = ConfigDict(extra="forbid")

    strategy: ChunkingStrategy = "paragraph"
    chunk_size: int = Field(default=800, ge=100, le=4000, description="Characters per chunk")
    chunk_overlap: int = Field(default=120, ge=0, le=1000)

    @model_validator(mode="after")
    def _overlap_smaller_than_size(self) -> "ChunkingParams":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self


ChunkingConfig = ChunkingParams  # alias used by the document-processing stage


class RetrievalParams(BaseModel):
    """How chunks are retrieved at answer time."""

    model_config = ConfigDict(extra="forbid")

    top_k: int = Field(default=5, ge=1, le=20)
    similarity_threshold: float = Field(
        default=0.25, ge=0.0, le=1.0, description="Chunks below this cosine similarity are dropped"
    )
    keyword_query: bool = Field(
        default=False, description="Also retrieve with the question's content words and merge"
    )


class AgentAnswer(BaseModel):
    """The structured reply every generated agent must produce at runtime."""

    model_config = ConfigDict(extra="forbid")

    answer: str
    sources: list[str] = Field(default_factory=list, description="Document names cited")
    confidence: Confidence
    refused: bool
    refusal_reason: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "AgentAnswer":
        if self.refused and not (self.refusal_reason and self.refusal_reason.strip()):
            raise ValueError("refused answers must give a refusal_reason")
        if not self.refused and not self.answer.strip():
            raise ValueError("a non-refused answer must not be empty")
        return self


class OutputContract(BaseModel):
    """Shape every agent answer must follow: a JSON object matching `AgentAnswer`."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["json"] = "json"
    fields: list[str] = Field(default_factory=lambda: list(ANSWER_FIELDS))
    confidence_levels: list[str] = Field(default_factory=lambda: ["high", "medium", "low"])
    require_citations: bool = True
    answer_style: Literal["markdown", "plain_text"] = "plain_text"
    max_answer_words: int = Field(default=250, ge=20, le=2000)

    def json_schema(self) -> dict[str, Any]:
        """JSON schema of the answer object (for the runtime's structured-output mode)."""
        return AgentAnswer.model_json_schema()

    def validate_answer(self, data: Any) -> AgentAnswer:
        """Validate a parsed reply against the contract.

        Raises:
            ValueError: if the reply does not match `AgentAnswer`, cites no source while
                citations are required, or exceeds `max_answer_words`.
        """
        ans = AgentAnswer.model_validate(data)
        if self.require_citations and not ans.refused and not ans.sources:
            raise ValueError("answer must cite at least one source")
        if len(ans.answer.split()) > self.max_answer_words:
            raise ValueError(f"answer exceeds {self.max_answer_words} words")
        return ans


class RefusalPolicy(BaseModel):
    """When and how the agent declines to answer."""

    model_config = ConfigDict(extra="forbid")

    conditions: list[RefusalCondition] = Field(
        default_factory=lambda: ["no_context", "low_retrieval_score", "must_refuse_topic"]
    )
    min_top_score: float = Field(
        default=0.30, ge=0.0, le=1.0, description="Refuse if the best retrieved chunk is below"
    )
    min_question_coverage: float = Field(
        default=0.0, ge=0.0, le=1.0,
        description="Refuse when fewer than this share of the question's content words occur in "
                    "the retrieved context (0 = off; set by the optimizer only when it measurably "
                    "reduces missed refusals)",
    )
    refuse_topics: list[str] = Field(default_factory=list)
    refuse_topic_reasons: dict[str, str] = Field(default_factory=dict)
    absolute_refuse_topics: list[str] = Field(
        default_factory=list,
        description="Refused because the documents do not cover them; never overridden",
    )
    answer_topics_take_precedence: bool = Field(
        default=True,
        description="A question on an answer topic is answered even if it touches a broad "
                    "(non-absolute) refuse topic",
    )
    refuse_topic_exceptions: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Broad refuse topic -> answer topics that are carved out of it",
    )

    @model_validator(mode="after")
    def _absolute_topics_have_no_exceptions(self) -> "RefusalPolicy":
        refuse = {t.lower() for t in self.refuse_topics}
        for t in self.absolute_refuse_topics:
            if t.lower() not in refuse:
                raise ValueError(f"absolute refuse topic {t!r} must also be in refuse_topics")
        absolute = {t.lower() for t in self.absolute_refuse_topics}
        bad = [t for t in self.refuse_topic_exceptions if t.lower() in absolute]
        if bad:
            raise ValueError(f"absolute refuse topics cannot have exceptions: {bad}")
        return self
    refusal_message: str = Field(
        default="I can't answer that from the documents I have access to.", min_length=5
    )

    @property
    def refuse_when_no_context(self) -> bool:
        """Backward-compatible view of the `no_context` condition."""
        return "no_context" in self.conditions


class KnowledgeBase(BaseModel):
    """Where the agent's documents and index live."""

    model_config = ConfigDict(extra="forbid")

    docs_dir: str = ""
    collection_name: str = ""
    embedding_model: str = ""
    csv_tables: list[str] = Field(default_factory=list)


class ToolDecision(BaseModel):
    """Why a registry tool was attached or rejected."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    attached: bool
    reason: str = Field(min_length=10, description="'attached because ...' / 'rejected because ...'")
    evidence: list[str] = Field(default_factory=list)
    llm_proposed: bool = False

    @model_validator(mode="after")
    def _reason_prefix(self) -> "ToolDecision":
        expected = "attached because" if self.attached else "rejected because"
        if not self.reason.startswith(expected):
            raise ValueError(f"reason must start with '{expected}'")
        return self


class TopicConflict(BaseModel):
    """A broad refuse topic that overlaps a supported answer topic (answer topic wins)."""

    model_config = ConfigDict(extra="forbid")

    refuse_topic: str
    answer_topic: str
    method: Literal["shared_terms", "semantic"]
    score: float | None = None
    resolution: str = "answer topic takes precedence; carved out of the refuse topic"


class DesignNotes(BaseModel):
    """Human-readable rationale for generated parameters."""

    model_config = ConfigDict(extra="forbid")

    chunking_rationale: str = ""
    retrieval_rationale: str = ""
    tool_decisions: list[ToolDecision] = Field(default_factory=list)
    topic_conflicts: list[TopicConflict] = Field(default_factory=list)


class Provenance(BaseModel):
    """Where and how this config was generated."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = ""
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    llm_model: str = ""
    prompts: list[str] = Field(default_factory=list)
    generator_version: str = "1"


class AgentConfig(BaseModel):
    """Complete declarative definition of a generated agent."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    version: int = Field(default=1, ge=1)
    description: str = ""
    system_prompt: str = Field(min_length=20)
    answer_topics: list[str] = Field(default_factory=list)
    partial_topics: list[str] = Field(default_factory=list)
    chunking: ChunkingParams = Field(default_factory=ChunkingParams)
    retrieval: RetrievalParams = Field(default_factory=RetrievalParams)
    tools: list[str] = Field(
        default_factory=list, description="Names of tools from the ForgeAI tool registry"
    )
    output_contract: OutputContract = Field(default_factory=OutputContract)
    refusal_policy: RefusalPolicy = Field(default_factory=RefusalPolicy)
    knowledge: KnowledgeBase = Field(default_factory=KnowledgeBase)
    design_notes: DesignNotes = Field(default_factory=DesignNotes)
    provenance: Provenance = Field(default_factory=Provenance)
    temperature: float = Field(default=0.1, ge=0.0, le=1.0, description="Answer sampling temperature")

    @model_validator(mode="after")
    def _unique_tools(self) -> "AgentConfig":
        if len(set(self.tools)) != len(self.tools):
            raise ValueError("tools must not contain duplicates")
        return self
