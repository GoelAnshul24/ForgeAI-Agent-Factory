"""Declarative agent definition (core req. 3).

A generated agent is *only* this validated config. The shared runtime interprets it;
ForgeAI never generates executable code.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


ChunkingStrategy = Literal["fixed", "paragraph", "sentence_window"]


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
        default=0.3, ge=0.0, le=1.0, description="Minimum similarity to keep a chunk"
    )


class OutputContract(BaseModel):
    """Shape every agent answer must follow."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["markdown", "plain_text", "json"] = "markdown"
    require_citations: bool = True
    citation_style: str = Field(default="[source: <document name>]")
    max_words: int = Field(default=250, ge=20, le=2000)
    required_sections: list[str] = Field(default_factory=list)


class RefusalPolicy(BaseModel):
    """When and how the agent declines to answer."""

    model_config = ConfigDict(extra="forbid")

    refuse_when_no_context: bool = True
    refuse_topics: list[str] = Field(default_factory=list)
    refusal_message: str = Field(
        default="I can't answer that from the documents I have access to.", min_length=5
    )


class AgentConfig(BaseModel):
    """Complete declarative definition of a generated agent."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    version: int = Field(default=1, ge=1)
    description: str = ""
    system_prompt: str = Field(min_length=20)
    chunking: ChunkingParams = Field(default_factory=ChunkingParams)
    retrieval: RetrievalParams = Field(default_factory=RetrievalParams)
    tools: list[str] = Field(
        default_factory=list, description="Names of tools from the ForgeAI tool registry"
    )
    output_contract: OutputContract = Field(default_factory=OutputContract)
    refusal_policy: RefusalPolicy = Field(default_factory=RefusalPolicy)

    @model_validator(mode="after")
    def _unique_tools(self) -> "AgentConfig":
        if len(set(self.tools)) != len(self.tools):
            raise ValueError("tools must not contain duplicates")
        return self
