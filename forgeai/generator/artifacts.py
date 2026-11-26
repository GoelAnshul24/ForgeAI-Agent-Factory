"""Readable Markdown rendering of an `AgentConfig`."""

from __future__ import annotations

from forgeai.generator.validator import ValidationReport
from forgeai.schemas.agent_config import AgentConfig


def agent_config_markdown(cfg: AgentConfig, validation: ValidationReport | None = None) -> str:
    """Render the config for human review: decisions first, full system prompt last."""
    c, r, rp, oc = cfg.chunking, cfg.retrieval, cfg.refusal_policy, cfg.output_contract
    lines = [f"# Agent: {cfg.name}", "", cfg.description, "",
             f"Run `{cfg.provenance.run_id}` | generated {cfg.provenance.generated_at:%Y-%m-%d %H:%M} UTC"
             f" | LLM `{cfg.provenance.llm_model or '-'}` | prompts: "
             + ", ".join(f"`{p}`" for p in cfg.provenance.prompts), ""]
    if validation is not None:
        status = "PASSED" if validation.ok else "FAILED"
        lines += [f"**Config validation: {status}**"]
        lines += [f"- error: {e}" for e in validation.errors]
        lines += [f"- warning: {w}" for w in validation.warnings]
        lines.append("")
    lines += ["## Tools", "", f"Attached: {', '.join(f'`{t}`' for t in cfg.tools) or '**none**'}", "",
              "| Tool | Decision | LLM proposed | Reason |", "|---|---|---|---|"]
    for d in cfg.design_notes.tool_decisions:
        lines.append(f"| `{d.tool}` | {'**attached**' if d.attached else 'rejected'} | "
                     f"{'yes' if d.llm_proposed else 'no'} | {d.reason.replace('|', '/')} |")
    lines += ["", "## Topics", "", *[f"- {t}" + (" _(partial coverage)_" if t in cfg.partial_topics
                                                  else "") for t in cfg.answer_topics]]
    if not cfg.answer_topics:
        lines.append("_(none)_")
    lines += ["", "## Retrieval", "",
              f"- chunking: `{c.strategy}`, size {c.chunk_size}, overlap {c.chunk_overlap}",
              f"- retrieval: top_k {r.top_k}, similarity floor {r.similarity_threshold}",
              f"- rationale: {cfg.design_notes.chunking_rationale}",
              f"- rationale: {cfg.design_notes.retrieval_rationale}",
              f"- knowledge base: `{cfg.knowledge.docs_dir}` -> collection "
              f"`{cfg.knowledge.collection_name or '(not built)'}` "
              f"({cfg.knowledge.embedding_model or 'default embedder'})",
              "", "## Refusal policy", "",
              f"- conditions: {', '.join(rp.conditions)}; refuse if best chunk < {rp.min_top_score}",
              f"- message: \"{rp.refusal_message}\""]
    absolute = {t.lower() for t in rp.absolute_refuse_topics}
    for t in rp.refuse_topics:
        kind = "absolute (not in documents)" if t.lower() in absolute else "out of scope"
        carve = rp.refuse_topic_exceptions.get(t)
        lines.append(f"- refuse **{t}** [{kind}]: {rp.refuse_topic_reasons.get(t, '')}"
                     + (f"; except: {', '.join(carve)}" if carve else ""))
    if rp.answer_topics_take_precedence:
        lines.append("- answer topics take precedence over out-of-scope areas (never over "
                     "absolute refusals)")
    if cfg.design_notes.topic_conflicts:
        lines += ["", "Detected refuse/answer overlaps (resolved in favour of the answer topic):"]
        for c in cfg.design_notes.topic_conflicts:
            score = f", score {c.score:.2f}" if c.score is not None else ""
            lines.append(f"- '{c.refuse_topic}' vs '{c.answer_topic}' ({c.method}{score})")
    lines += ["", "## Output contract", "",
              f"JSON object with fields {', '.join(f'`{f}`' for f in oc.fields)}; confidence in "
              f"{oc.confidence_levels}; citations {'required' if oc.require_citations else 'optional'}; "
              f"answer ≤ {oc.max_answer_words} words ({oc.answer_style}).",
              "", "## System prompt", "", "```text", cfg.system_prompt.rstrip(), "```"]
    return "\n".join(lines)
