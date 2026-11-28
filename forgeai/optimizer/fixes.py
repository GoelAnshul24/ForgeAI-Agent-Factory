"""Targeted fix operators: each is a small, reversible patch on an AgentConfig (never a full
regeneration). Every operator declares which failure categories (and subtypes) it addresses.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field

from forgeai.evals.gates import normalize, numbers_in
from forgeai.generator.validator import find_placeholders
from forgeai.llm.base import LLMClient, LLMError
from forgeai.prompts import load_prompt
from forgeai.schemas.agent_config import AgentConfig
from forgeai.schemas.evals import EvalCase
from forgeai.schemas.judge import CaseResult
from forgeai.schemas.optimization import FailureCategory as F

SECTION_OPTIMIZER = "## Optimizer rules"


class PromptPatch(BaseModel):
    """LLM output for `prompt_patch`."""

    model_config = ConfigDict(extra="forbid")

    rule: str = Field(min_length=10, max_length=300)


@dataclass
class FixContext:
    """What an operator may look at."""

    iteration: int
    failures: list[CaseResult]
    cases: dict[str, EvalCase]
    llm: LLMClient | None = None
    notes: list[str] = field(default_factory=list)
    run_dir: Any = None                    # Path of the run (tournament artifacts)
    results: list[CaseResult] = field(default_factory=list)   # all results of the current config
    subset_eval: Callable[..., dict[str, Any]] | None = None  # (config path, case ids) -> results
    tried: set[str] = field(default_factory=set)  # operators already tried (shared)


@dataclass
class FixOperator:
    """A named patch addressing one or more `category[/subtype]` keys."""

    name: str
    addresses: tuple[str, ...]
    apply: Callable[[AgentConfig, FixContext], tuple[AgentConfig, str] | None]
    description: str
    needs_subset_eval: bool = False  # applies only when the loop can evaluate case subsets


def append_rule(cfg: AgentConfig, rule: str) -> AgentConfig:
    """Add `rule` under '## Optimizer rules' (created at the end of the prompt if missing)."""
    rule = " ".join(rule.split())
    prompt = cfg.system_prompt.rstrip()
    if rule in prompt:
        return cfg
    if SECTION_OPTIMIZER not in prompt:
        prompt += f"\n\n{SECTION_OPTIMIZER}"
    return cfg.model_copy(update={"system_prompt": f"{prompt}\n- {rule}\n"})


def _flatten(d: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(d, dict):
        out: dict[str, Any] = {}
        for k, v in d.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else k))
        return out
    return {prefix: d}


def config_diff(before: AgentConfig, after: AgentConfig) -> list[str]:
    """Human-readable diff ('retrieval.top_k: 5 -> 7'; prompt changes shown as added lines)."""
    b = _flatten(before.model_dump(mode="json", exclude={"provenance"}))
    a = _flatten(after.model_dump(mode="json", exclude={"provenance"}))
    out = []
    for k in sorted(set(a) | set(b)):
        if a.get(k) == b.get(k):
            continue
        if k == "system_prompt":
            old = set(str(b.get(k, "")).splitlines())
            added = [l for l in str(a.get(k, "")).splitlines() if l not in old and l.strip()]
            out += [f"system_prompt: + {l}" for l in added]
        else:
            out.append(f"{k}: {json.dumps(b.get(k))} -> {json.dumps(a.get(k))}")
    return out


# --- operators ------------------------------------------------------------------------------

def _widen(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    r = cfg.retrieval
    if r.top_k >= 20:
        return None
    new = r.model_copy(update={"top_k": min(20, r.top_k + 2),
                               "similarity_threshold": round(max(0.10, r.similarity_threshold - 0.05), 2)})
    return cfg.model_copy(update={"retrieval": new}), "more and looser retrieval (top_k +2, floor -0.05)"


def _keyword(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    if cfg.retrieval.keyword_query:
        return None
    return (cfg.model_copy(update={"retrieval": cfg.retrieval.model_copy(
        update={"keyword_query": True})}), "add a keyword re-query merged with the semantic one")


def _rechunk(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    c = cfg.chunking
    size = max(200, int(c.chunk_size * 0.75))
    if size >= c.chunk_size:
        return None
    base = re.sub(r"_i\d+$", "", cfg.knowledge.collection_name or "forge_agent")
    new_chunking = c.model_copy(update={"chunk_size": size, "chunk_overlap": int(size * 0.2)})
    know = cfg.knowledge.model_copy(update={"collection_name": f"{base}_i{ctx.iteration}"[:63]})
    return (cfg.model_copy(update={"chunking": new_chunking, "knowledge": know}),
            f"smaller chunks ({c.chunk_size} -> {size}, overlap 20%), re-indexed")


def _relax_refusal(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    rp = cfg.refusal_policy
    new_min = round(max(0.15, rp.min_top_score - 0.05), 2)
    patched = append_rule(cfg, load_prompt("optimizer_rule_clarify_refusal"))
    floor = min(cfg.retrieval.similarity_threshold, new_min)
    patched = patched.model_copy(update={
        "refusal_policy": rp.model_copy(update={"min_top_score": new_min}),
        "retrieval": cfg.retrieval.model_copy(update={"similarity_threshold": floor})})
    return patched, f"relaxed refusal (min_top_score {rp.min_top_score} -> {new_min}) + rule"


def _strict_refusal(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    rp = cfg.refusal_policy
    new_min = round(min(0.50, rp.min_top_score + 0.05), 2)
    patched = append_rule(cfg, load_prompt("optimizer_rule_strict_refusal"))
    patched = patched.model_copy(update={
        "refusal_policy": rp.model_copy(update={"min_top_score": new_min})})
    return patched, f"stricter refusal (min_top_score {rp.min_top_score} -> {new_min}) + rule"


QUESTION_SUPPORT_MIN = 0.34   # refuse when < ~1/3 of the question's content words are in context


def _question_support(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    """Deterministic out-of-scope check: most of what is asked must appear in the context.

    Targets in-domain out-of-scope questions ("negotiating with suppliers in the maritime
    industry") whose retrieval scores clear `min_top_score` because the corpus shares their
    vocabulary. It can also refuse loosely paraphrased answerable questions, so (like every
    operator) it is kept only if the measured pass rate improves without net regressions.
    """
    rp = cfg.refusal_policy
    if rp.min_question_coverage >= QUESTION_SUPPORT_MIN:
        return None
    patched = cfg.model_copy(update={"refusal_policy": rp.model_copy(
        update={"min_question_coverage": QUESTION_SUPPORT_MIN})})
    return patched, (f"question-support check on (refuse when < {QUESTION_SUPPORT_MIN:.0%} of the "
                     f"question's content words occur in the retrieved context)")


def _strict_grounding(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    patched = append_rule(cfg, load_prompt("optimizer_rule_strict_grounding"))
    patched = patched.model_copy(update={"temperature": 0.0})
    if patched.system_prompt == cfg.system_prompt and cfg.temperature == 0.0:
        return None
    return patched, "strict grounding rule (copy facts from context) + temperature 0.0"


def leaks_case_facts(rule: str, cases: list[EvalCase]) -> str | None:
    """A proposed rule must not smuggle an eval answer into the prompt (that is overfitting)."""
    r = normalize(rule)
    r_nums = set(numbers_in(r))
    for c in cases:
        for f in c.expected_key_facts:
            nf = normalize(f)
            if len(nf) >= 4 and nf in r:
                return f
            if set(numbers_in(nf)) & r_nums:
                return f
    return None


def _llm_patch(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    sample = [r for r in ctx.failures if r.case_id in ctx.cases][:3]
    rule = None
    if ctx.llm is not None and sample:
        text = "\n\n".join(
            f"Question: {r.question}\nAnswer given: {r.answer[:300]}\n"
            f"Missing from the answer: {', '.join(r.facts_missing) or '(format/citation problem)'}"
            for r in sample)
        try:
            p = ctx.llm.generate_json(load_prompt("prompt_patch", cases=text), PromptPatch,
                                      temperature=0.2)
            leak = leaks_case_facts(p.rule, [ctx.cases[r.case_id] for r in sample])
            if leak:
                ctx.notes.append(f"LLM patch rejected: it contains expected fact '{leak}'")
            elif find_placeholders(p.rule):
                ctx.notes.append("LLM patch rejected: placeholder")
            else:
                rule = p.rule
        except LLMError as exc:
            ctx.notes.append(f"LLM patch failed ({type(exc).__name__})")
    if rule is None:
        rule = load_prompt("optimizer_rule_answer_all_parts")
        ctx.notes.append("used the generic 'answer every part' rule")
    patched = append_rule(cfg, rule)
    if patched.system_prompt == cfg.system_prompt:
        return None
    return patched, f"prompt rule added: {' '.join(rule.split())[:120]}"


OPERATORS: tuple[FixOperator, ...] = (
    FixOperator("widen_retrieval", ("retrieval_miss",), _widen, "top_k +2, similarity floor -0.05"),
    FixOperator("keyword_query", ("retrieval_miss",), _keyword, "keyword re-query merged in"),
    FixOperator("rechunk_smaller", ("retrieval_miss",), _rechunk, "smaller chunks + re-index"),
    FixOperator("relax_refusal", ("wrong_refusal/wrongful_refusal",), _relax_refusal,
                "lower refusal threshold + 'answer partial context' rule"),
    FixOperator("question_support", ("wrong_refusal/missed_refusal",), _question_support,
                "refuse when most question terms are absent from the retrieved context"),
    FixOperator("strict_refusal", ("wrong_refusal/missed_refusal",), _strict_refusal,
                "higher refusal threshold + 'refuse unless explicit' rule"),
    FixOperator("strict_grounding", ("hallucination",), _strict_grounding,
                "copy-from-context rule + temperature 0"),
    FixOperator("prompt_tournament", ("prompt_defect",),
                lambda cfg, ctx: _tournament(cfg, ctx),
                "2-3 prompt candidates compared on a small fixed case subset (budget-aware)",
                needs_subset_eval=True),
    FixOperator("llm_prompt_patch", ("prompt_defect",), _llm_patch,
                "one LLM-proposed general prompt rule (leak-guarded)"),
)


def _tournament(cfg: AgentConfig, ctx: FixContext) -> tuple[AgentConfig, str] | None:
    from forgeai.optimizer.tournament import tournament_operator

    return tournament_operator(cfg, ctx)


def operators_for(category: F, subtype: str | None) -> list[FixOperator]:
    """Operators addressing `category` (and the subtype, for wrong_refusal)."""
    key = category.value
    out = []
    for op in OPERATORS:
        for a in op.addresses:
            cat, _, sub = a.partition("/")
            if cat == key and (not sub or sub == subtype):
                out.append(op)
                break
    return out
