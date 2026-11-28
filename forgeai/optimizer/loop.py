"""Critic–optimizer loop (core req. 6): eval -> classify -> ONE targeted fix -> re-eval, at most
3 iterations. A change is kept only if it improves the score AND fixes more cases than it breaks
(per-case regression check); otherwise it is reverted and logged as rejected.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict

from forgeai import db
from forgeai.config import get_settings
from forgeai.intake.artifacts import write_json, write_text
from forgeai.llm import LLMClient, get_llm
from forgeai.optimizer.classifier import classify_all
from forgeai.optimizer.fixes import FixContext, config_diff, operators_for
from forgeai.schemas.agent_config import AgentConfig
from forgeai.schemas.evals import GeneratedEvalSet, Scorecard
from forgeai.schemas.judge import CaseResult
from forgeai.schemas.optimization import (
    MAX_ITERATIONS,
    ChangeLogEntry,
    ClassifiedFailure,
    FailureCategory as F,
)

EvalFn = Callable[[Path, int], tuple[Scorecard, list[CaseResult], list[dict[str, Any]]]]
# (config path, case ids) -> {case id: passed}; re-runs single cases without writing artifacts
RecheckFn = Callable[[Path, list[str]], dict[str, bool]]
CATEGORY_PRIORITY = [F.WRONG_REFUSAL, F.RETRIEVAL_MISS, F.HALLUCINATION, F.PROMPT_DEFECT]


class LoopOutcome(BaseModel):
    """Result of `run_optimization`."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    run_id: str
    baseline: Scorecard
    final: Scorecard
    entries: list[ChangeLogEntry]
    classifications: dict[int, list[ClassifiedFailure]]
    stop_reason: str
    final_config: AgentConfig
    final_results: list[CaseResult]
    artifacts: dict[str, Path]


def load_iteration(it_dir: Path) -> tuple[Scorecard, list[CaseResult], list[dict[str, Any]]]:
    """Read a judged iteration folder written by `run_eval`."""
    sc = Scorecard.model_validate_json((it_dir / "scorecard.json").read_text("utf-8"))
    rows = json.loads((it_dir / "results.json").read_text("utf-8"))
    return sc, [CaseResult.model_validate(r["result"]) for r in rows], rows


def default_eval_fn(run_dir: Path, llm: LLMClient | None) -> EvalFn:
    """Real evaluation: `run_eval` with the given config, then read back what it wrote."""
    from forgeai.judge.runner import run_eval

    def _fn(config_path: Path, iteration: int):
        out = run_eval(run_dir, iteration=iteration, llm=llm, config_path=config_path)
        rows = json.loads(out.artifacts["results"].read_text("utf-8"))
        return out.scorecard, out.results, rows
    return _fn


def default_recheck_fn(run_dir: Path, llm: LLMClient | None) -> RecheckFn:
    """Real re-check: answer and judge only the given cases with the given config."""
    from forgeai.judge.runner import eval_cases

    def _fn(config_path: Path, case_ids: list[str]) -> dict[str, bool]:
        res = eval_cases(run_dir, config_path, case_ids, llm=llm)
        return {k: v.passed for k, v in res.items()}
    return _fn


def default_subset_eval_fn(run_dir: Path, llm: LLMClient | None) -> Callable[..., Any]:
    """Real subset evaluation (prompt tournament): judged results for the given cases."""
    from forgeai.judge.runner import eval_cases

    def _fn(config_path: Path, case_ids: list[str]) -> dict[str, CaseResult]:
        return eval_cases(run_dir, config_path, case_ids, llm=llm)
    return _fn


def compare_runs(
    before: list[CaseResult], after: list[CaseResult],
    base_cfg: Path, cand_cfg: Path, recheck_fn: RecheckFn | None,
) -> tuple[list[str], list[str], list[str], bool]:
    """Per-case comparison of two eval runs: `(fixed, regressions, unstable, rechecked)`.

    Without `recheck_fn` every flip counts. With it, every flipped case is answered and judged
    again under BOTH configs; a fix counts only if the candidate passes again and the baseline
    fails again, a regression only if the baseline passes again and the candidate fails again.
    Flips that do not reproduce are sampling noise and are reported as `unstable`, so neither an
    accept nor a revert can be decided by one lucky or unlucky answer.
    """
    b = {r.case_id: r.passed for r in before}
    a = {r.case_id: r.passed for r in after}
    raw_fixed = sorted(k for k, v in a.items() if v and not b.get(k, False))
    raw_regr = sorted(k for k, v in a.items() if not v and b.get(k, False))
    flips = raw_fixed + raw_regr
    if recheck_fn is None or not flips:
        return raw_fixed, raw_regr, [], False
    base_again = recheck_fn(base_cfg, flips)
    cand_again = recheck_fn(cand_cfg, flips)
    fixed = [k for k in raw_fixed if cand_again.get(k) is True and base_again.get(k) is False]
    regr = [k for k in raw_regr if cand_again.get(k) is False and base_again.get(k) is True]
    unstable = sorted(set(flips) - set(fixed) - set(regr))
    return fixed, regr, unstable, True


def decide(sc: Scorecard, new_sc: Scorecard, fixed: list[str], regressions: list[str],
           unstable: list[str], tolerance: float) -> tuple[bool, float, str]:
    """Accept/revert on CONFIRMED per-case changes. Returns `(accepted, confirmed rate, why)`.

    Confirmed rate = (passed before + confirmed fixed - confirmed regressions) / total. Accept
    iff it rises by more than `tolerance` and regressions < fixed; with no flips at all, a mean
    score gain > 0.02 is enough (no case changed, the answers just got better on average).
    """
    total = sc.total or 1
    confirmed = (sc.passed + len(fixed) - len(regressions)) / total
    better = confirmed > sc.pass_rate + tolerance or (
        abs(confirmed - sc.pass_rate) <= tolerance and not regressions and not unstable
        and (new_sc.mean_score or 0) > (sc.mean_score or 0) + 0.02)
    net_ok = len(regressions) < len(fixed) or (not regressions and not fixed)
    accepted = better and net_ok
    why = ("kept" if accepted else
           "REVERTED: " + ("no confirmed score improvement" if not better else
                           "it broke as many previously passing cases as it fixed"))
    return accepted, confirmed, why


def pick_fix(classified: list[ClassifiedFailure], cfg: AgentConfig, ctx: FixContext,
             tried: set[str]):
    """Most common category first (ties by CATEGORY_PRIORITY), first untried applicable operator."""
    counts = Counter(c.category for c in classified)
    order = sorted(counts, key=lambda c: (-counts[c], CATEGORY_PRIORITY.index(c)))
    for cat in order:
        subs = Counter(c.subtype for c in classified if c.category == cat)
        for sub, _ in subs.most_common():
            for op in operators_for(cat, sub):
                if op.name in tried:
                    continue
                ctx.failures = [r for r in ctx.failures]  # all failures; operator filters
                res = op.apply(cfg, ctx)
                if res is not None:
                    return cat, sub, op, res
    return None


def _decoding() -> dict[str, Any]:
    from forgeai.judge.runner import eval_decoding

    return eval_decoding()


def iterations_markdown(baseline: Scorecard, entries: list[ChangeLogEntry], stop: str,
                        final: Scorecard) -> str:
    """Readable change log."""
    lines = ["# Optimization log", "",
             f"Baseline: {baseline.passed}/{baseline.total} ({baseline.pass_rate:.0%}), mean "
             f"{baseline.mean_score}. Final: {final.passed}/{final.total} ({final.pass_rate:.0%}), "
             f"mean {final.mean_score}. Stop: {stop}.", "",
             "Every eval ran with reproducible agent decoding (fixed temperature and seed). Cases "
             "whose verdict flipped were re-run under both configs; only flips that reproduced "
             "count as fixed / regressions, the rest are listed as unstable.", "",
             "| Iter | Category | Operator | Pass before -> after | Mean before -> after | Fixed | "
             "Regressions | Unstable | Decision |", "|---|---|---|---|---|---|---|---|---|"]
    for e in entries:
        after = f"{e.score_after:.0%}" if e.score_after is not None else "-"
        lines.append(f"| {e.iteration} | {e.target_category.value}"
                     f"{'/' + e.failure_subtype if e.failure_subtype else ''} | {e.operator} | "
                     f"{e.score_before:.0%} -> {after} | {e.mean_score_before} -> "
                     f"{e.mean_score_after} | {', '.join(e.fixed) or '-'} | "
                     f"{', '.join(e.regressions) or '-'} | {', '.join(e.unstable) or '-'} | "
                     f"{'ACCEPTED' if e.accepted else 'REVERTED'} |")
    for e in entries:
        lines += ["", f"## Iteration {e.iteration}: {e.operator} "
                      f"({'accepted' if e.accepted else 'reverted'})", "",
                  f"What changed: {e.what_changed}", f"Why: {e.why}",
                  f"Failures addressed: {', '.join(e.failures_addressed) or '-'}",
                  f"Decision: {e.decision_reason}", "", "Config diff:"]
        lines += [f"- `{d}`" for d in e.config_diff] or ["- (none)"]
    return "\n".join(lines)


def run_optimization(
    run_dir: str | Path,
    max_iterations: int = MAX_ITERATIONS,
    target: float = 0.85,
    tolerance: float = 0.01,
    llm: LLMClient | None = None,
    eval_fn: EvalFn | None = None,
    fresh_baseline: bool = False,
    db_path: str | Path | None = None,
    recheck_fn: RecheckFn | None = None,
    approve_fn: Callable[..., tuple[str, dict[str, Any]]] | None = None,
    subset_eval_fn: Callable[[Path, list[str]], dict[str, Any]] | None = None,
) -> LoopOutcome:
    """Run the critic–optimizer loop on a run folder (needs agent_config.json + evals.json).

    Every eval uses the reproducible eval decoding (`judge.runner.eval_decoding`). With the
    real eval function and `FORGEAI_OPTIMIZER_RECHECK` on, flipped cases are re-checked under
    both configs (`compare_runs`); tests can pass their own `recheck_fn`.
    """
    max_iterations = min(max_iterations, MAX_ITERATIONS)  # hard cap
    run_dir = Path(run_dir)
    run_id = run_dir.name
    llm_for_fix = llm
    if eval_fn is None:
        llm = llm or get_llm()
        llm_for_fix = llm
        eval_fn = default_eval_fn(run_dir, llm)
        if recheck_fn is None and get_settings().optimizer_recheck:
            recheck_fn = default_recheck_fn(run_dir, llm)
        if subset_eval_fn is None:
            subset_eval_fn = default_subset_eval_fn(run_dir, llm)
    evalset = GeneratedEvalSet.model_validate_json((run_dir / "evals.json").read_text("utf-8"))
    cases = {c.id: c for c in evalset.cases}
    base_path = run_dir / "agent_config.json"
    cfg = AgentConfig.model_validate_json(base_path.read_text("utf-8"))
    cur_path = base_path  # file of the currently accepted config

    it0 = run_dir / "iter_0"
    if not fresh_baseline and (it0 / "results.json").is_file() and (it0 / "scorecard.json").is_file():
        sc, results, rows = load_iteration(it0)
    else:
        sc, results, rows = eval_fn(base_path, 0)
    baseline = sc
    entries: list[ChangeLogEntry] = []
    classifications: dict[int, list[ClassifiedFailure]] = {}
    tried: set[str] = set()
    stop = f"iteration cap ({max_iterations}) reached"
    rejected_in_a_row = 0
    final_iter = 0

    for it in range(1, max_iterations + 1):
        failed = [r for r in results if not r.passed]
        if not failed:
            stop = "no failures remain"
            break
        if sc.pass_rate >= target:
            stop = f"target pass rate {target:.0%} reached"
            break
        row_by_id = {r["result"]["case_id"]: r.get("agent", {}) for r in rows}
        classified = classify_all(results, cases, row_by_id, cfg.refusal_policy.min_top_score,
                                  llm_for_fix)
        classifications[it] = classified
        ctx = FixContext(iteration=it, failures=failed, cases=cases, llm=llm_for_fix,
                         run_dir=run_dir, results=results, subset_eval=subset_eval_fn,
                         tried=tried)
        while True:
            choice = pick_fix(classified, cfg, ctx, tried)
            if choice is None:
                break
            cat, sub, op, (new_cfg, desc) = choice
            tried.add(op.name)
            if approve_fn is None:
                break
            action, final = approve_fn(it, op.name, desc, config_diff(cfg, new_cfg),
                                       new_cfg.model_dump(mode="json"))
            if action == "reject":       # human rejected this proposal: try the next operator
                ctx.notes.append(f"proposal '{op.name}' rejected at checkpoint")
                continue
            if action == "edit":
                new_cfg = AgentConfig.model_validate(final)
                desc += " (edited at checkpoint)"
            break
        if choice is None:
            stop = "no untried fix operator applies to the remaining failures"
            classifications.pop(it, None)
            break
        addressed = [c.case_id for c in classified if c.category == cat]
        new_cfg = new_cfg.model_copy(update={"version": cfg.version + 1})
        it_dir = run_dir / f"iter_{it}"
        it_dir.mkdir(parents=True, exist_ok=True)
        cfg_path = it_dir / "agent_config.json"
        write_json(cfg_path, new_cfg)
        new_sc, new_results, new_rows = eval_fn(cfg_path, it)

        fixed, regressions, unstable, rechecked = compare_runs(
            results, new_results, cur_path, cfg_path, recheck_fn)
        accepted, confirmed, verdict = decide(sc, new_sc, fixed, regressions, unstable,
                                              tolerance)
        reason = (f"pass rate {sc.pass_rate:.0%} -> {new_sc.pass_rate:.0%} (confirmed "
                  f"{confirmed:.0%}), mean {sc.mean_score} -> {new_sc.mean_score}; fixed "
                  f"{len(fixed)}, regressions {len(regressions)}"
                  + (f", unstable (did not reproduce on re-check) {len(unstable)}"
                     if rechecked else "") + f"; {verdict}")
        entries.append(ChangeLogEntry(
            iteration=it, what_changed=desc,
            why=f"{len(addressed)} of {len(failed)} failures classified as {cat.value}"
                + (f"/{sub}" if sub else "") + f"; operator '{op.name}' ({op.description})",
            target_category=cat, failure_subtype=sub, failures_addressed=addressed,
            score_before=sc.pass_rate, score_after=new_sc.pass_rate, operator=op.name,
            config_diff=config_diff(cfg, new_cfg) + [f"note: {n}" for n in ctx.notes],
            accepted=accepted, decision_reason=reason, fixed=fixed, regressions=regressions,
            mean_score_before=sc.mean_score, mean_score_after=new_sc.mean_score,
            rechecked=rechecked, unstable=unstable, score_after_confirmed=round(confirmed, 4)))
        if accepted:
            cfg, sc, results, rows = new_cfg, new_sc, new_results, new_rows
            cur_path = cfg_path
            rejected_in_a_row = 0
            final_iter = it
        else:
            rejected_in_a_row += 1
            if rejected_in_a_row >= 2:
                stop = "two consecutive changes did not improve the score"
                break

    s = get_settings()
    artifacts = {
        "iterations": write_json(run_dir / "iterations.json", {
            "run_id": run_id, "baseline": baseline.model_dump(mode="json"),
            "final": sc.model_dump(mode="json"), "stop_reason": stop,
            "final_iteration": final_iter,
            "decoding": _decoding(),
            "recheck": recheck_fn is not None,
            "entries": [e.model_dump(mode="json") for e in entries],
            "classifications": {str(k): [c.model_dump(mode="json") for c in v]
                                for k, v in classifications.items()},
            "final_failures": [r.case_id for r in results if not r.passed],
        }),
        "iterations_md": write_text(run_dir / "iterations.md",
                                    iterations_markdown(baseline, entries, stop, sc)),
        "final_config": write_json(run_dir / "final_agent_config.json", cfg),
    }
    try:
        conn = db.connect(db_path or s.db_path)
        if db.get_run(conn, run_id) is not None:
            for e in entries:
                db.record_iteration(conn, run_id, e.iteration,
                                    config_path=str(run_dir / f"iter_{e.iteration}" / "agent_config.json"),
                                    changes=[e.model_dump(mode="json")])
            db.update_run_status(conn, run_id, "completed")
        conn.close()
    except Exception:  # noqa: BLE001 - tracking must not break the loop result
        pass
    return LoopOutcome(run_id=run_id, baseline=baseline, final=sc, entries=entries,
                       classifications=classifications, stop_reason=stop, final_config=cfg,
                       final_results=results, artifacts=artifacts)
