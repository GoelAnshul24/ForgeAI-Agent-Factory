"""Internal-consistency checks for a generated `AgentConfig`.

Schema validation (Pydantic) guarantees types and ranges; this module checks what a schema
cannot: that tools exist and match their recorded decisions, that thresholds are coherent,
and that the system prompt really contains its mandatory sections and no template leftovers.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from forgeai.generator.system_prompt import (
    NO_TOOLS_LINE,
    PRECEDENCE_RULE,
    REQUIRED_SECTIONS,
    SECTION_OUTPUT,
    SECTION_REFUSAL,
    SECTION_TOOLS,
)
from forgeai.schemas.agent_config import ANSWER_FIELDS, AgentConfig
from forgeai.schemas.requirements import Requirements
from forgeai.tools.registry import ToolRegistry

MAX_PROMPT_CHARS = 12_000

_PLACEHOLDER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("double-brace placeholder", re.compile(r"\{\{[^{}]*\}\}")),
    ("format placeholder", re.compile(r"(?<![\"\w{])\{[A-Za-z_][A-Za-z0-9_]*\}(?!\})")),
    ("insert marker", re.compile(r"[<\[]\s*(?:INSERT|FILL|PLACEHOLDER|TBD)[^>\]]*[>\]]", re.I)),
    ("TODO marker", re.compile(r"\b(?:TODO|FIXME|XXX)\b")),
]


class ValidationReport(BaseModel):
    """Result of `validate_agent_config`."""

    ok: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def find_placeholders(text: str) -> list[str]:
    """Leftover template placeholders in `text`, as 'kind: match' strings."""
    out: list[str] = []
    for kind, rx in _PLACEHOLDER_PATTERNS:
        out += [f"{kind}: {m.group(0)}" for m in rx.finditer(text)]
    return out


def _section(prompt: str, heading: str) -> str:
    """Text of a '## ' section (up to the next '## ' heading)."""
    start = prompt.find(heading)
    if start < 0:
        return ""
    nxt = prompt.find("\n## ", start + len(heading))
    return prompt[start: nxt if nxt >= 0 else len(prompt)]


def validate_agent_config(
    cfg: AgentConfig, registry: ToolRegistry, requirements: Requirements | None = None
) -> ValidationReport:
    """Check an agent config for internal consistency. Errors make it unusable."""
    errors: list[str] = []
    warnings: list[str] = []
    names = set(registry.names())

    # tools vs registry and decisions
    unknown = [t for t in cfg.tools if t not in names]
    if unknown:
        errors.append(f"unknown tool(s) {unknown}; registry has {sorted(names)}")
    decided = [d.tool for d in cfg.design_notes.tool_decisions]
    if sorted(decided) != sorted(names):
        errors.append(f"tool_decisions must cover each registry tool exactly once "
                      f"(got {decided}, expected {sorted(names)})")
    attached = sorted(d.tool for d in cfg.design_notes.tool_decisions if d.attached)
    if attached != sorted(cfg.tools):
        errors.append(f"tools {sorted(cfg.tools)} do not match attached decisions {attached}")
    if "csv_lookup" in cfg.tools and not cfg.knowledge.csv_tables:
        errors.append("csv_lookup is attached but knowledge.csv_tables is empty")

    # thresholds
    if cfg.retrieval.similarity_threshold > cfg.refusal_policy.min_top_score:
        errors.append(f"retrieval.similarity_threshold ({cfg.retrieval.similarity_threshold}) "
                      f"exceeds refusal_policy.min_top_score ({cfg.refusal_policy.min_top_score})")
    if cfg.chunking.chunk_overlap > cfg.chunking.chunk_size // 2:
        warnings.append("chunk_overlap is more than half of chunk_size")

    # output contract
    if list(cfg.output_contract.fields) != list(ANSWER_FIELDS):
        errors.append(f"output_contract.fields must be {list(ANSWER_FIELDS)}")

    # system prompt
    prompt = cfg.system_prompt
    for heading in REQUIRED_SECTIONS:
        if heading not in prompt:
            errors.append(f"system prompt lacks section '{heading}'")
    for p in find_placeholders(prompt):
        errors.append(f"system prompt contains a leftover {p}")
    if len(prompt) > MAX_PROMPT_CHARS:
        errors.append(f"system prompt too long ({len(prompt)} > {MAX_PROMPT_CHARS} chars)")
    rp = cfg.refusal_policy
    refusal_text = _section(prompt, SECTION_REFUSAL).lower()
    if rp.refusal_message.lower() not in refusal_text:
        errors.append("refusal section does not state the refusal message")
    for t in rp.refuse_topics:
        if t.lower() not in refusal_text:
            errors.append(f"refusal section does not name must-refuse topic '{t}'")

    # refuse/answer precedence
    answer = {t.lower() for t in cfg.answer_topics}
    absolute = {t.lower() for t in rp.absolute_refuse_topics}
    for refuse_topic, carved in rp.refuse_topic_exceptions.items():
        if refuse_topic.lower() not in {t.lower() for t in rp.refuse_topics}:
            errors.append(f"exception for unknown refuse topic '{refuse_topic}'")
        bad = [a for a in carved if a.lower() not in answer]
        if bad:
            errors.append(f"refuse topic '{refuse_topic}' carves out non-answer topic(s) {bad}")
        for a in carved:
            if a.lower() not in refusal_text:
                errors.append(f"refusal section does not state the exception '{a}' "
                              f"for '{refuse_topic}'")
    overridden = [t for t in absolute if t in answer]
    if overridden:
        errors.append(f"unsupported topic(s) {overridden} are also answer topics")
    has_policy = any(t.lower() not in absolute for t in rp.refuse_topics)
    if has_policy and rp.answer_topics_take_precedence and \
            PRECEDENCE_RULE.lower() not in refusal_text:
        errors.append("refusal section lacks the answer-topic precedence rule")
    if requirements is not None:
        unsupported = {t.lower() for t in requirements.unsupported_topics()}
        not_absolute = [t for t in requirements.must_refuse_topics
                        if t.lower() in unsupported and t.lower() not in absolute]
        if not_absolute:
            errors.append(f"unsupported topic(s) {not_absolute} are not absolute refusals")
    tools_text = _section(prompt, SECTION_TOOLS)
    listed = sorted(n for n in names if re.search(rf"^- {re.escape(n)}:", tools_text, re.M))
    if listed != sorted(cfg.tools):
        errors.append(f"tools section lists {listed} but attached tools are {sorted(cfg.tools)}")
    if not cfg.tools and NO_TOOLS_LINE not in tools_text:
        errors.append("tools section must state that the agent has no tools")
    output_text = _section(prompt, SECTION_OUTPUT)
    for f in cfg.output_contract.fields:
        if f'"{f}"' not in output_text:
            errors.append(f"output format section does not show field '{f}'")
    if cfg.output_contract.require_citations and "sources" not in prompt:
        errors.append("citations are required but the prompt never mentions sources")

    # requirements consistency
    if requirements is not None:
        refuse = {t.lower() for t in cfg.refusal_policy.refuse_topics}
        missing = [t for t in requirements.must_refuse_topics if t.lower() not in refuse]
        if missing:
            errors.append(f"refusal_policy misses must-refuse topic(s) {missing}")
        extra = [t for t in cfg.answer_topics if t.lower() in refuse]
        if extra:
            errors.append(f"topic(s) {extra} are both answered and refused")
        if not cfg.answer_topics:
            warnings.append("agent has no answer topics: it will refuse everything")

    return ValidationReport(ok=not errors, errors=errors, warnings=warnings)
