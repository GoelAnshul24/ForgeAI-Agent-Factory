"""Small, budget-aware prompt tournament (stretch feature).

Instead of accepting the first prompt change, compare a bounded set of system-prompt candidates
on the SAME small, deterministic subset of eval cases, under the same reproducible eval decoding:

  baseline     the current config (re-evaluated on the subset, so the comparison is fair)
  candidates   at most `MAX_CANDIDATES` generic prompt variants:
               - one LLM-proposed general rule (leak-guarded, like `llm_prompt_patch`)
               - the generic "answer every part" and "copy from context" rules

A candidate is selected only if it passes MORE subset cases than the baseline and fixes more
cases than it breaks; ties and regressions keep the current config. The winner is then only a
proposal: the optimizer loop still runs the full eval set and its usual accept/revert check.
Every tournament writes `tournament.json` / `tournament.md` (candidates, cases, scores,
selection and reason).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from forgeai.llm.base import LLMError
from forgeai.prompts import load_prompt
from forgeai.schemas.agent_config import AgentConfig
from forgeai.schemas.judge import CaseResult

MAX_CANDIDATES = 3
MAX_CASES = 8
CALLS_PER_CASE = 4          # agent answer + up to 3 judge votes: a conservative budget estimate

SubsetEval = Callable[[Path, list[str]], dict[str, CaseResult]]


@dataclass
class Candidate:
    """One prompt variant."""

    name: str
    description: str
    config: AgentConfig
    passed: list[str] = field(default_factory=list)
    mean_score: float | None = None
    evaluated: bool = False
    skipped_reason: str | None = None


@dataclass
class TournamentResult:
    """Outcome of one tournament."""

    cases: list[str]
    baseline: Candidate
    candidates: list[Candidate]
    selected: Candidate | None
    reason: str
    artifacts: dict[str, Path] = field(default_factory=dict)


def select_cases(results: list[CaseResult], max_cases: int = MAX_CASES,
                 seed: int = 7) -> list[str]:
    """Deterministic subset: failing cases first (up to half), then passing cases.

    Order within each group is a seeded hash of the case id, so the same results always give
    the same subset. Passing cases are included to detect regressions.
    """
    def key(cid: str) -> str:
        return hashlib.sha256(f"{seed}:{cid}".encode()).hexdigest()

    failing = sorted((r.case_id for r in results if not r.passed), key=key)
    passing = sorted((r.case_id for r in results if r.passed), key=key)
    n_fail = min(len(failing), max(1, max_cases // 2)) if failing else 0
    chosen = failing[:n_fail]
    chosen += passing[: max_cases - len(chosen)]
    if len(chosen) < max_cases:
        chosen += [c for c in failing[n_fail:]][: max_cases - len(chosen)]
    return sorted(chosen)


def prompt_candidates(cfg: AgentConfig, failures: list[CaseResult], cases: dict[str, Any],
                      llm: Any = None, max_candidates: int = MAX_CANDIDATES,
                      notes: list[str] | None = None) -> list[Candidate]:
    """Generic, bounded prompt variants (distinct system prompts only)."""
    from forgeai.optimizer.fixes import PromptPatch, append_rule, leaks_case_facts
    from forgeai.generator.validator import find_placeholders

    notes = notes if notes is not None else []
    rules: list[tuple[str, str]] = []
    sample = [r for r in failures if r.case_id in cases][:3]
    if llm is not None and sample:
        text = "\n\n".join(
            f"Question: {r.question}\nAnswer given: {r.answer[:300]}\n"
            f"Missing from the answer: {', '.join(r.facts_missing) or '(format/citation problem)'}"
            for r in sample)
        try:
            p = llm.generate_json(load_prompt("prompt_patch", cases=text), PromptPatch,
                                  temperature=0.2)
            leak = leaks_case_facts(p.rule, [cases[r.case_id] for r in sample])
            if leak:
                notes.append(f"LLM candidate dropped: it contains expected fact '{leak}'")
            elif find_placeholders(p.rule):
                notes.append("LLM candidate dropped: placeholder")
            else:
                rules.append(("llm_rule", p.rule))
        except LLMError as exc:
            notes.append(f"LLM candidate unavailable ({type(exc).__name__})")
    rules.append(("answer_all_parts", load_prompt("optimizer_rule_answer_all_parts")))
    rules.append(("strict_grounding_rule", load_prompt("optimizer_rule_strict_grounding")))
    out: list[Candidate] = []
    seen = {cfg.system_prompt}
    for name, rule in rules:
        patched = append_rule(cfg, rule)
        if patched.system_prompt in seen:
            continue
        seen.add(patched.system_prompt)
        out.append(Candidate(name=name, config=patched,
                             description=f"prompt rule: {' '.join(rule.split())[:140]}"))
        if len(out) >= max_candidates:
            break
    return out


def _evaluate(c: Candidate, path: Path, case_ids: list[str], evaluate: SubsetEval) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(c.config.model_dump_json(indent=2), encoding="utf-8")
    res = evaluate(path, case_ids)
    c.passed = sorted(k for k, v in res.items() if v.passed)
    scores = [v.score for v in res.values()]
    c.mean_score = round(sum(scores) / len(scores), 3) if scores else None
    c.evaluated = True


def _budget_left(budget: Any, needed: int) -> str | None:
    if budget is None:
        return None
    if getattr(budget, "exhausted", False):
        return f"budget exhausted ({budget.reason})"
    left = budget.remaining_calls() if hasattr(budget, "remaining_calls") else None
    if left is not None and left < needed:
        return f"not enough LLM-call budget ({left} left, about {needed} needed)"
    return None


def run_tournament(cfg: AgentConfig, candidates: list[Candidate], case_ids: list[str],
                   evaluate: SubsetEval, out_dir: Path, budget: Any = None,
                   notes: list[str] | None = None) -> TournamentResult:
    """Evaluate baseline + candidates on `case_ids`, pick a winner, write the log."""
    notes = notes if notes is not None else []
    needed = len(case_ids) * CALLS_PER_CASE
    base = Candidate(name="current", description="current config (baseline)", config=cfg)
    skip = _budget_left(budget, needed)
    if skip is None:
        _evaluate(base, out_dir / "baseline_config.json", case_ids, evaluate)
    else:
        base.skipped_reason = skip
    for i, c in enumerate(candidates, 1):
        if not base.evaluated:
            c.skipped_reason = "baseline not evaluated"
            continue
        skip = _budget_left(budget, needed)
        if skip:
            c.skipped_reason = skip
            continue
        _evaluate(c, out_dir / f"candidate_{i}_{c.name}.json", case_ids, evaluate)
    selected, reason = None, ""
    if not base.evaluated:
        reason = f"tournament not run: {base.skipped_reason}"
    else:
        ranked = sorted((c for c in candidates if c.evaluated),
                        key=lambda c: (-len(c.passed), -(c.mean_score or 0), c.name))
        best = ranked[0] if ranked else None
        if best is None:
            reason = "no candidate could be evaluated; keeping the current config"
        else:
            fixed = sorted(set(best.passed) - set(base.passed))
            broke = sorted(set(base.passed) - set(best.passed))
            if len(best.passed) > len(base.passed) and len(broke) < len(fixed):
                selected = best
                reason = (f"'{best.name}' passed {len(best.passed)}/{len(case_ids)} vs "
                          f"{len(base.passed)}/{len(case_ids)} for the current config "
                          f"(fixed {fixed or '-'}, broke {broke or '-'})")
            else:
                reason = (f"best candidate '{best.name}' passed {len(best.passed)}/"
                          f"{len(case_ids)} vs {len(base.passed)}/{len(case_ids)} for the "
                          f"current config: no measurable improvement, keeping the current "
                          f"config")
    result = TournamentResult(cases=case_ids, baseline=base, candidates=candidates,
                              selected=selected, reason=reason)
    result.artifacts = write_tournament(out_dir, result, notes)
    return result


def write_tournament(out_dir: Path, r: TournamentResult, notes: list[str]) -> dict[str, Path]:
    """`tournament.json` + `tournament.md` in `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)

    def row(c: Candidate) -> dict[str, Any]:
        return {"name": c.name, "description": c.description, "evaluated": c.evaluated,
                "passed": len(c.passed) if c.evaluated else None,
                "passed_cases": c.passed, "mean_score": c.mean_score,
                "skipped_reason": c.skipped_reason}

    data = {"cases": r.cases, "calls_per_case_estimate": CALLS_PER_CASE,
            "baseline": row(r.baseline), "candidates": [row(c) for c in r.candidates],
            "selected": r.selected.name if r.selected else None, "reason": r.reason,
            "notes": notes}
    j = out_dir / "tournament.json"
    j.write_text(json.dumps(data, indent=2), encoding="utf-8")
    n = len(r.cases)
    lines = ["# Prompt tournament", "",
             f"Cases ({n}, same for every candidate): {', '.join(r.cases) or '-'}", "",
             "| Candidate | Passed | Mean score | Note |", "|---|---|---|---|"]
    for c in [r.baseline] + r.candidates:
        lines.append(f"| {c.name}{' (selected)' if c is r.selected else ''} | "
                     f"{f'{len(c.passed)}/{n}' if c.evaluated else '-'} | "
                     f"{c.mean_score if c.mean_score is not None else '-'} | "
                     f"{c.skipped_reason or c.description} |")
    lines += ["", f"**Decision:** {r.reason}"]
    if notes:
        lines += ["", "Notes:"] + [f"- {x}" for x in notes]
    m = out_dir / "tournament.md"
    m.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": j, "md": m}


def tournament_operator(cfg: AgentConfig, ctx: Any) -> tuple[AgentConfig, str] | None:
    """Optimizer operator: run a tournament when a subset evaluator is available."""
    if ctx.subset_eval is None or not ctx.results or ctx.run_dir is None:
        return None
    cands = prompt_candidates(cfg, ctx.failures, ctx.cases, ctx.llm, notes=ctx.notes)
    if not cands:
        return None
    ids = select_cases(ctx.results)
    ctx.tried.add("prompt_tournament")      # at most one tournament per optimization run
    out_dir = Path(ctx.run_dir) / f"iter_{ctx.iteration}" / "tournament"
    res = run_tournament(cfg, cands, ids, ctx.subset_eval, out_dir, budget=ctx.llm,
                         notes=ctx.notes)
    ctx.notes.append(f"tournament: {res.reason}")
    if res.baseline.evaluated:
        # the tournament already measured the LLM-rule candidate on the same cases
        ctx.tried.add("llm_prompt_patch")
    if res.selected is None:
        return None
    return res.selected.config, (f"tournament winner '{res.selected.name}' of "
                                 f"{len(cands)} candidates on {len(ids)} cases: "
                                 f"{res.selected.description}")
