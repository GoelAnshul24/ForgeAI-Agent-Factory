"""Readable rendering of a generated eval set."""

from __future__ import annotations

from collections import Counter

from forgeai.evals.generator import GenerationLog
from forgeai.schemas.evals import GeneratedEvalSet


def evals_markdown(es: GeneratedEvalSet, log: GenerationLog | None = None) -> str:
    """Summary (counts vs target, shortfall, drop reasons) followed by every case."""
    lines = ["# Generated eval set", "",
             f"{len(es.cases)} cases (target {es.target}) | rounds: {es.rounds} | "
             f"minimum of 20 {'met' if es.meets_minimum else '**NOT met**'}", "",
             "| Type | Target | Generated |", "|---|---|---|"]
    for t, n in es.target_by_type.items():
        lines.append(f"| {t} | {n} | {es.counts_by_type.get(t, 0)} |")
    lines += ["", "By subtype: " + ", ".join(f"{k}: {v}" for k, v in es.counts_by_subtype.items())]
    if es.shortfall:
        lines += ["", "> **SHORTFALL** (reported, not padded): " +
                  ", ".join(f"{k}: {v} missing" for k, v in es.shortfall.items())]
    if log is not None:
        reasons = Counter(d.reason for d in log.dropped)
        lines += ["", f"Drafted {log.drafted} candidates; dropped {len(log.dropped)}: " +
                  (", ".join(f"{r} {n}" for r, n in reasons.most_common()) or "none")]
        lines += [f"- note: {n}" for n in log.notes]
        lines += [f"- refuse topic not used: {t}" for t in log.skipped_refuse_topics]
        if log.echo_facts_removed:
            lines.append(f"- {len(log.echo_facts_removed)} case(s) kept after removing key facts "
                         "that merely repeated the question")
        lines += [f"- LLM failure: {f}" for f in log.llm_failures]
    lines.append("")
    for c in es.cases:
        lines += [f"## {c.id} | {c.type.value} / {c.subtype} | expect: {c.expected_behavior}", "",
                  f"**Q:** {c.question}", ""]
        if c.expected_key_facts:
            lines.append("Key facts: " + "; ".join(f"`{f}`" for f in c.expected_key_facts))
        if c.source_refs:
            refs = ", ".join(f"{r.source}" + (f" p{r.page}" if r.page else "")
                             + (f" ({r.section})" if r.section else "") for r in c.source_refs)
            lines.append(f"Sources: {refs}")
        p = c.provenance
        info = []
        if p.retrieval_best_score is not None:
            info.append(f"best retrieval score {p.retrieval_best_score:.2f}")
        if c.source_refs:
            info.append(f"source rank {p.source_rank if p.source_rank else 'NOT in top_k'}")
        info.append(f"round {p.round}")
        lines += [f"_({'; '.join(info)})_", ""]
    return "\n".join(lines)
