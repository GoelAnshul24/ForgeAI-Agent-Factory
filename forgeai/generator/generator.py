"""Agent generator (core req. 3): requirements + evidence -> validated declarative AgentConfig."""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from forgeai.docproc.inventory import DocumentInventory
from forgeai.docproc.models import TableData
from forgeai.generator.conflicts import (
    Similarity,
    detect_conflicts,
    exceptions_from,
    split_refuse_topics,
)
from forgeai.generator.heuristics import choose_chunking, choose_retrieval
from forgeai.generator.system_prompt import assemble_system_prompt, write_persona
from forgeai.generator.tool_selection import ProposedTool, select_tools
from forgeai.generator.validator import ValidationReport, validate_agent_config
from forgeai.llm.base import LLMClient
from forgeai.prompts import prompt_id
from forgeai.schemas.agent_config import (
    AgentConfig,
    DesignNotes,
    KnowledgeBase,
    OutputContract,
    Provenance,
    RefusalPolicy,
)
from forgeai.schemas.groundability import GroundabilityReport
from forgeai.schemas.requirements import Requirements
from forgeai.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

GENERATOR_PROMPTS = ("system_prompt_writer", "tool_selection")
DEFAULT_REFUSAL_MESSAGE = (
    "I can't answer that from the documents I have access to. Please contact the "
    "responsible team for help with this question."
)


class GenerationError(RuntimeError):
    """Raised when the generated config fails validation."""

    def __init__(self, message: str, report: ValidationReport) -> None:
        super().__init__(message)
        self.report = report


class GenerationResult(BaseModel):
    """The config plus everything needed to explain how it was made."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    config: AgentConfig
    validation: ValidationReport
    persona_source: str
    llm_tool_proposal: list[ProposedTool] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


REASON_NOT_IN_DOCS = "the documents do not cover this topic"
REASON_OUT_OF_SCOPE = "outside this assistant's scope"


def portable_path(folder: str) -> str:
    """`folder` relative to the working directory when it lies inside it (portable configs);
    otherwise unchanged. The runtime resolves relative paths against the config file, then the
    working directory."""
    try:
        return Path(folder).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (ValueError, OSError):
        return folder


def build_refusal_policy(
    req: Requirements, min_top_score: float, exceptions: dict[str, list[str]] | None = None
) -> RefusalPolicy:
    """Refusal policy from the requirements' must-refuse topics.

    Guard-moved (unsupported) topics are absolute; broad policy topics yield to answer topics
    (`exceptions` lists the detected carve-outs). Reasons are short and user-facing: the guard's
    diagnostics stay in requirements.json / groundability_report.json.
    """
    absolute, _ = split_refuse_topics(req)
    abs_set = {t.lower() for t in absolute}
    reasons = {t: REASON_NOT_IN_DOCS if t.lower() in abs_set else REASON_OUT_OF_SCOPE
               for t in req.must_refuse_topics}
    return RefusalPolicy(
        conditions=["no_context", "low_retrieval_score", "must_refuse_topic"],
        min_top_score=min_top_score,
        refuse_topics=list(req.must_refuse_topics),
        refuse_topic_reasons=reasons,
        absolute_refuse_topics=absolute,
        answer_topics_take_precedence=True,
        refuse_topic_exceptions={k: v for k, v in (exceptions or {}).items()
                                 if k.lower() not in abs_set},
        refusal_message=DEFAULT_REFUSAL_MESSAGE,
    )


def generate_agent_config(
    req: Requirements,
    inventory: DocumentInventory,
    registry: ToolRegistry,
    tables: list[TableData],
    llm: LLMClient | None,
    report: GroundabilityReport | None = None,
    run_id: str = "",
    collection_name: str = "",
    embedding_model: str = "",
    similarity: Similarity | None = None,
) -> GenerationResult:
    """Generate and validate an `AgentConfig`.

    `similarity` (refuse x answer topics -> cosine matrix) defaults to the embedding model; it
    is only used to report refuse/answer overlaps explicitly.

    Raises:
        GenerationError: if the assembled config fails `validate_agent_config`.
    """
    warnings: list[str] = []
    chunking, chunk_why = choose_chunking(inventory)
    retr = choose_retrieval(inventory, report.thresholds if report else None)
    selection = select_tools(req, registry, tables, report, llm)
    warnings += selection.warnings
    persona = write_persona(llm, req)
    warnings += persona.warnings

    _, policy_refuse = split_refuse_topics(req)
    conflicts, w = detect_conflicts(policy_refuse, req.must_answer_topics, similarity)
    warnings += w
    for c in conflicts:
        warnings.append(f"refuse topic '{c.refuse_topic}' overlaps answer topic '{c.answer_topic}' "
                        f"({c.method}); the answer topic takes precedence")
    refusal = build_refusal_policy(req, retr.min_top_score, exceptions_from(conflicts))
    contract = OutputContract(answer_style="plain_text", max_answer_words=200)
    prompt = assemble_system_prompt(persona.persona, req, refusal, contract, selection.tools,
                                    registry)
    cfg = AgentConfig(
        name=persona.persona.agent_name.strip(),
        description=persona.persona.description.strip(),
        system_prompt=prompt,
        answer_topics=list(req.must_answer_topics),
        partial_topics=[t for t in req.partial_topics() if t in req.must_answer_topics],
        chunking=chunking,
        retrieval=retr.retrieval,
        tools=selection.tools,
        output_contract=contract,
        refusal_policy=refusal,
        knowledge=KnowledgeBase(docs_dir=portable_path(inventory.folder),
                                collection_name=collection_name,
                                embedding_model=embedding_model,
                                csv_tables=[t.source for t in tables]),
        design_notes=DesignNotes(chunking_rationale=chunk_why, retrieval_rationale=retr.rationale,
                                 tool_decisions=selection.decisions, topic_conflicts=conflicts),
        provenance=Provenance(run_id=run_id, llm_model=getattr(llm, "model", "") if llm else "",
                              prompts=[prompt_id(p) for p in GENERATOR_PROMPTS]),
    )
    validation = validate_agent_config(cfg, registry, req)
    if not validation.ok:
        raise GenerationError("generated config failed validation: " + "; ".join(validation.errors),
                              validation)
    return GenerationResult(config=cfg, validation=validation, persona_source=persona.source,
                            llm_tool_proposal=selection.llm_proposal, warnings=warnings)
