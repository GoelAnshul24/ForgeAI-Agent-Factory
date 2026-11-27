"""Human-readable renderings and file writers for intake artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from forgeai.schemas.groundability import GroundabilityReport
from forgeai.schemas.requirements import GroundabilityStatus, Requirements

S = GroundabilityStatus


def write_json(path: Path, data: BaseModel | dict[str, Any] | list[Any]) -> Path:
    """Write a model or plain data as pretty UTF-8 JSON."""
    text = data.model_dump_json(indent=2) if isinstance(data, BaseModel) \
        else json.dumps(data, indent=2, ensure_ascii=False, default=str)
    path.write_text(text + "\n", encoding="utf-8")
    return path


def write_text(path: Path, text: str) -> Path:
    """Write UTF-8 text."""
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    return path


def _bullets(items: list[str], empty: str = "_(none)_") -> list[str]:
    return [f"- {i}" for i in items] or [empty]


def requirements_markdown(req: Requirements, report: GroundabilityReport | None = None) -> str:
    """Render requirements for a human reviewer, with groundability problems at the top."""
    lines = ["# Requirements", ""]
    if report is not None and (report.warnings or report.blocked):
        lines += ["> **GROUNDABILITY WARNINGS**", ">"]
        if report.blocked:
            lines.append("> **Run BLOCKED** (policy `block`): unsupported topics must be resolved "
                         "before an agent is generated.")
        lines += [f"> - {w}" for w in report.warnings] + [""]
    lines += ["## Brief", "", req.brief or "_(not recorded)_", "",
              "## Scope", "", req.scope, "",
              f"**Audience:** {req.audience}  ", f"**Tone:** {req.tone}", "",
              "## Must answer", ""]
    partial = {t.lower() for t in req.partial_topics()}
    unsupported = {t.lower() for t in req.unsupported_topics()}
    for t in req.must_answer_topics:
        mark = " _(partially covered by the documents: answer only covered aspects)_" \
            if t.lower() in partial else ""
        mark = " **(NOT supported by the documents; kept under policy `warn`)**" \
            if t.lower() in unsupported else mark
        lines.append(f"- {t}{mark}")
    if not req.must_answer_topics:
        lines.append("_(none: no requested topic is supported by the documents)_")
    lines += ["", "## Must refuse", ""]
    for t in req.must_refuse_topics:
        reason = req.refuse_reasons.get(t)
        lines.append(f"- {t}" + (f": {reason}" if reason else ""))
    if not req.must_refuse_topics:
        lines.append("_(none)_")
    lines += ["", "## Assumptions", "", *_bullets(req.assumptions), "",
              "## Clarifying questions", ""]
    if req.clarifying_qa:
        lines += ["| # | Question | Answer | Source |", "|---|---|---|---|"]
        for i, qa in enumerate(req.clarifying_qa, 1):
            q, a = qa.question.replace("|", "/"), qa.answer.replace("|", "/")
            lines.append(f"| {i} | {q} | {a} | {qa.source} |")
    else:
        lines.append("_(none asked)_")
    if req.groundability_flags:
        lines += ["", "## Groundability flags", "",
                  "| Topic | Status | Max score | Action | Sources |", "|---|---|---|---|---|"]
        for f in req.groundability_flags:
            score = f"{f.max_score:.2f}" if f.max_score is not None else "-"
            lines.append(f"| {f.topic} | {f.status.value} | {score} | {f.action} | "
                         f"{', '.join(f.evidence_sources) or '-'} |")
    return "\n".join(lines)


def groundability_markdown(report: GroundabilityReport) -> str:
    """Render the guard report: summary, then one section per topic with evidence."""
    th = report.thresholds
    c = report.counts()
    lines = [
        "# Groundability report", "",
        f"Policy: `{report.policy}` | thresholds: supported >= {th.supported_min_score}, "
        f"partial >= {th.partial_min_score}; term coverage: supported >= {th.supported_min_coverage}, "
        f"partial >= {th.partial_min_coverage}; top_k = {th.top_k}"
        + (f" | LLM check prompt: `{report.llm_check_prompt}`" if report.llm_check_prompt else ""),
        "",
        f"**Supported: {c['supported']} | Partial: {c['partial']} | "
        f"Unsupported: {c['unsupported']}**" + (" | **RUN BLOCKED**" if report.blocked else ""),
        "",
    ]
    if report.warnings:
        lines += [f"> **WARNING:** {w}" for w in report.warnings] + [""]
    if report.restored_topics:
        lines += ["Restored requested subject(s) the requirements writer dropped (checked like "
                  "any other topic): " + ", ".join(report.restored_topics), ""]
    lines += ["| Topic | Final | Retrieval | LLM | Max score | Term coverage | Action |",
              "|---|---|---|---|---|---|---|"]
    for t in report.topics:
        llm = t.llm_verdict.value if t.llm_verdict else "-"
        flag = " (disagree)" if t.disagreement else ""
        lines.append(f"| {t.topic} | **{t.verdict.value}** | {t.deterministic_verdict.value} | "
                     f"{llm}{flag} | {t.max_score:.2f} | {t.lexical_coverage:.2f}"
                     + (f" (missing: {', '.join(t.missing_terms)})" if t.missing_terms else "")
                     + f" | {t.action} |")
    for t in report.topics:
        lines += ["", f"## {t.topic}: {t.verdict.value}", ""]
        if t.llm_reason:
            lines += [f"LLM: {t.llm_reason}", ""]
        for e in t.evidence[:3]:
            loc = f" p{e.page}" if e.page else ""
            sec = f" | {e.section}" if e.section else ""
            snippet = e.text[:220] + ("..." if len(e.text) > 220 else "")
            lines.append(f"- `{e.score:.2f}` {e.source}{loc}{sec}: {snippet}")
        if not t.evidence:
            lines.append("_(no evidence retrieved)_")
    return "\n".join(lines)
