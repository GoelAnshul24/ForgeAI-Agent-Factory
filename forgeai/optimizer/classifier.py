"""Classify every failed eval case into exactly ONE FailureCategory (core req. 6).

Deterministic rules, in order (first match wins); the LLM is used only to break a tie:
  1. should refuse, answered            -> wrong_refusal / missed_refusal
  2. should answer, refused             -> retrieval_miss if the expected source was not retrieved
                                           or best score < min_top_score, else
                                           wrong_refusal / wrongful_refusal
  3. unsupported numbers / ungrounded   -> hallucination if the expected source was retrieved,
                                           else retrieval_miss (nothing relevant to ground on)
  4. expected source not retrieved      -> retrieval_miss
  5. otherwise (wrong / incomplete / badly formatted with the source retrieved): are the missing
     key facts present in the passages the agent actually saw?
       all present  -> prompt_defect      none present -> retrieval_miss
       some present -> LLM tie-break (`failure_tiebreak.v1`); fallback: >= half -> prompt_defect
     Results without stored passage texts fall back to prompt_defect (source was retrieved).
Every decision records its evidence.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from forgeai.judge.deterministic import fact_present
from forgeai.llm.base import LLMClient, LLMError
from forgeai.prompts import load_prompt
from forgeai.schemas.evals import EvalCase
from forgeai.schemas.judge import CaseResult
from forgeai.schemas.optimization import ClassifiedFailure, FailureCategory as F

logger = logging.getLogger(__name__)


class TieBreak(BaseModel):
    """LLM output for `failure_tiebreak`."""

    model_config = ConfigDict(extra="forbid")

    category: Literal["retrieval_miss", "prompt_defect"]
    reason: str = ""


def context_texts(agent_row: dict[str, Any]) -> list[str]:
    """Texts the agent saw: successful tool outputs (rendered like the judge's evidence) and
    in-context passages (stored by the runner since Step 9). A fact found only in a tool result
    was available to the agent, so missing it is a prompt defect, not a retrieval miss."""
    from forgeai.judge.deterministic import render_tool_output

    tools = [render_tool_output(t.get("tool", ""), t.get("output"))
             for t in agent_row.get("tool_calls", []) if t.get("ok")]
    chunks = [r["text"] for r in agent_row.get("retrieved", [])
              if r.get("in_context") and r.get("text")]
    return tools + chunks


def classify_failure(
    result: CaseResult,
    case: EvalCase,
    agent_row: dict[str, Any],
    min_top_score: float = 0.30,
    llm: LLMClient | None = None,
) -> ClassifiedFailure:
    """Return the single category of one failed case, with evidence."""
    flags = set(result.failure_flags)
    ev: list[str] = [f"flags: {sorted(flags) or 'none'}"]
    retrieved = result.expected_source_retrieved
    best = result.best_retrieval_score
    ev.append(f"best retrieval score {best}, expected source retrieved: {retrieved}")

    def out(cat: F, sub: str | None = None, by: str = "deterministic") -> ClassifiedFailure:
        return ClassifiedFailure(case_id=result.case_id, category=cat, subtype=sub,
                                 evidence=ev, decided_by=by)

    # 1. answered a must-refuse question
    if case.should_refuse:
        ev.append("case must be refused; the agent answered")
        return out(F.WRONG_REFUSAL, "missed_refusal")
    # 2. refused an answerable question
    if result.refused or "wrongful_refusal" in flags:
        if retrieved is False or (best is not None and best < min_top_score):
            ev.append(f"refused because retrieval failed (best {best} < {min_top_score} or "
                      "expected source missing)")
            return out(F.RETRIEVAL_MISS, "refused_after_retrieval_miss")
        ev.append("relevant passages were retrieved, yet the agent refused")
        return out(F.WRONG_REFUSAL, "wrongful_refusal")
    # 3. unsupported content
    if flags & {"unsupported_numbers", "ungrounded_claims"}:
        if retrieved is not False:
            ev.append("claims/numbers not in the retrieved passages while retrieval was fine")
            return out(F.HALLUCINATION)
        ev.append("ungrounded answer, but the expected source was never retrieved")
        return out(F.RETRIEVAL_MISS, "ungrounded_without_source")
    # 4. source never retrieved
    if retrieved is False or "expected_source_not_retrieved" in flags:
        ev.append("expected source not among the retrieved chunks")
        return out(F.RETRIEVAL_MISS)
    # 5. source retrieved; was the answer actually in the passages?
    texts = context_texts(agent_row)
    missing = result.facts_missing
    if not missing:
        ev.append("all facts present; failure is sources/format")
        return out(F.PROMPT_DEFECT, "format_or_citation")
    if not texts:
        ev.append("no stored passage texts; source was retrieved -> prompt_defect (fallback)")
        return out(F.PROMPT_DEFECT, "no_context_texts")
    joined = "\n".join(texts)
    present = [f for f in missing if fact_present(f, joined)[0]]
    ev.append(f"missing facts present in the given passages: {len(present)}/{len(missing)}")
    if len(present) == len(missing):
        return out(F.PROMPT_DEFECT, "ignored_context")
    if not present:
        return out(F.RETRIEVAL_MISS, "right_source_wrong_chunk")
    if llm is not None:
        try:
            tb = llm.generate_json(load_prompt(
                "failure_tiebreak", question=case.question,
                facts="\n".join(f"- {f}" for f in case.expected_key_facts),
                context=joined[:2500], answer=result.answer[:800]), TieBreak, temperature=0.0)
            ev.append(f"LLM tie-break: {tb.reason[:150]}")
            return out(F(tb.category), "partial_context", by="llm")
        except LLMError as exc:
            ev.append(f"LLM tie-break failed ({type(exc).__name__})")
    cat = F.PROMPT_DEFECT if len(present) * 2 >= len(missing) else F.RETRIEVAL_MISS
    ev.append("fallback: >= half of the missing facts were in context -> prompt_defect")
    return out(cat, "partial_context")


def classify_all(
    results: list[CaseResult],
    cases: dict[str, EvalCase],
    rows: dict[str, dict[str, Any]],
    min_top_score: float,
    llm: LLMClient | None = None,
) -> list[ClassifiedFailure]:
    """Classify every failed result (passing cases are skipped)."""
    return [classify_failure(r, cases[r.case_id], rows.get(r.case_id, {}), min_top_score, llm)
            for r in results if not r.passed and r.case_id in cases]
