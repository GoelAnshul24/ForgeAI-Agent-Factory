"""Honest final report (core req. 7): what the factory built, how it scored per iteration, what
still fails and why, how reliable the judge is, and what the numbers do NOT show.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from forgeai.config import get_settings
from forgeai.optimizer.classifier import classify_all
from forgeai.schemas.agent_config import AgentConfig
from forgeai.schemas.evals import GeneratedEvalSet, Scorecard
from forgeai.schemas.judge import CaseResult

WHY = {
    "retrieval_miss": "the passages the agent received did not contain the needed facts, so a "
                      "grounded agent could not answer (chunking/top_k/query wording or a table "
                      "row that embeds poorly)",
    "wrong_refusal": "the refusal decision was wrong: it declined a question its documents "
                     "answer, or answered one it should have declined",
    "hallucination": "the answer contains numbers or claims that are not in the retrieved "
                     "passages, although relevant passages were retrieved",
    "prompt_defect": "the right passages were in context but the answer missed, misread or only "
                     "partly used them (or broke the citation/format contract)",
}
NEXT = [
    "Use a larger or different judge model than the agent (removes the self-preference caveat) "
    "and re-run calibration with more labelled items.",
    "Grow the eval set (more cases per subtype, several seeds) and report confidence intervals "
    "instead of a single pass rate.",
    "Route table questions to csv_lookup deterministically (row retrieval is the weakest point "
    "of embedding search on CSV data).",
    "Add a hybrid lexical+semantic retriever and a reranker before trying further prompt rules.",
    "Let the optimizer combine two compatible fixes per iteration once single fixes stall.",
]


def _read(p: Path) -> Any:
    return json.loads(p.read_text("utf-8")) if p.is_file() else None


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x:.0%}"


def budget_section(run_dir: str | Path) -> list[str]:
    """'Execution budget' section from budget.json (empty when the run has none)."""
    p = Path(run_dir) / "budget.json"
    if not p.is_file():
        return []
    b = json.loads(p.read_text("utf-8"))
    c, u = b.get("configured", {}), b.get("used", {})

    def lim(v: Any, unit: str = "") -> str:
        return "no limit" if v in (None, 0) else f"{v}{unit}"

    status = b.get("status")
    verdict = ("**The run stopped because the budget was exhausted**"
               + (f" ({b.get('reason')})" if b.get("reason") else "") + "."
               if b.get("stopped_by_budget") else
               "The run completed within its budget." if status == "completed" else
               f"Run status: {status} (not caused by the budget).")
    return ["## Execution budget", "", verdict, "",
            "| Limit | Configured | Used |", "|---|---|---|",
            f"| LLM calls | {lim(c.get('max_llm_calls'))} | {u.get('llm_calls')} "
            f"({u.get('failed_llm_calls', 0)} failed) |",
            f"| Wall time | {lim(c.get('max_minutes'), ' min')} | {u.get('elapsed_minutes')} min |",
            f"| Tokens | {lim(c.get('max_tokens'))} | {u.get('total_tokens')} "
            f"({u.get('prompt_tokens')} prompt + {u.get('completion_tokens')} completion) |",
            f"| Optimizer iterations | max {c.get('max_optimizer_iterations')} | see the "
            "per-iteration table |", "",
            f"Token accounting: {b.get('token_accounting')}.", ""]


def checkpoint_section(run_dir: str | Path) -> list[str]:
    """'Human checkpoints' section from checkpoints.json (empty when none were used)."""
    p = Path(run_dir) / "checkpoints.json"
    if not p.is_file():
        return []
    decisions = json.loads(p.read_text("utf-8")).get("decisions", [])
    if not decisions:
        return []
    L = ["## Human checkpoints", "", "| Checkpoint | Key | Decision | By | Changed fields | Note |",
         "|---|---|---|---|---|---|"]
    for d in decisions:
        L.append(f"| {d['name']} | {d['key']} | {d['action']} | {d['decided_by']} | "
                 f"{', '.join(d.get('changed_fields') or []) or '-'} | "
                 f"{(d.get('note') or '-').replace('|', '/')} |")
    return L + [""]


def build_report(run_dir: str | Path) -> str:
    """Assemble final_report.md from a run folder's artifacts."""
    run_dir = Path(run_dir)
    brief = (run_dir / "brief.txt").read_text("utf-8").strip() if (run_dir / "brief.txt").is_file() else ""
    req = _read(run_dir / "requirements.json") or {}
    grd = _read(run_dir / "groundability_report.json") or {}
    its = _read(run_dir / "iterations.json") or {}
    cfg_path = run_dir / "final_agent_config.json"
    if not cfg_path.is_file():
        cfg_path = run_dir / "agent_config.json"
    cfg = AgentConfig.model_validate_json(cfg_path.read_text("utf-8"))
    evalset = GeneratedEvalSet.model_validate_json((run_dir / "evals.json").read_text("utf-8"))
    cases = {c.id: c for c in evalset.cases}
    final_iter = its.get("final_iteration", 0)
    rows = _read(run_dir / f"iter_{final_iter}" / "results.json") or []
    results = [CaseResult.model_validate(r["result"]) for r in rows]
    final_sc = Scorecard.model_validate(its["final"]) if its.get("final") else (
        Scorecard.model_validate_json((run_dir / f"iter_{final_iter}" / "scorecard.json")
                                      .read_text("utf-8")))
    calib = _read(get_settings().runs_dir / "judge_calibration.json")

    L: list[str] = [f"# Final report: {cfg.name}", ""]
    # headline, never a bare 100%
    L += [f"**Result: {final_sc.passed}/{final_sc.total} eval cases passed "
          f"({_pct(final_sc.pass_rate)}), mean score {final_sc.mean_score}** on a generated eval "
          f"set of {final_sc.total} cases (target {evalset.target}"
          + (f", shortfall {evalset.shortfall}" if evalset.shortfall else "") + ").",
          "This number measures this eval set with this judge; read the limitations below "
          "before relying on it.", ""]
    if not evalset.meets_minimum:
        L += [f"> **Eval set below the minimum of 20 cases ({len(evalset.cases)}):** the documents "
              "did not yield enough distinct, verifiable cases; the set was not padded. Treat the "
              "score as indicative only.", ""]
    if final_sc.pass_rate >= 0.85:
        L += ["> **Why this score may be inflated:** the eval set was generated from the same "
              "documents by the same small model family; the cases are short single-fact "
              "questions more often than real user questions are; the judge is the same model as "
              "the agent (self-preference); and with "
              f"{final_sc.total} cases one case is {1 / max(1, final_sc.total):.0%} of the score.", ""]
    # brief & requirements
    L += ["## Brief and requirements", "", f"> {brief}" if brief else "_(brief not found)_", ""]
    if req:
        L += [f"- Scope: {req.get('scope', '')}", f"- Audience: {req.get('audience', '')}",
              f"- Tone: {req.get('tone', '')}",
              f"- Must answer: {'; '.join(req.get('must_answer_topics', [])) or '-'}",
              f"- Must refuse: {'; '.join(req.get('must_refuse_topics', [])) or '-'}",
              f"- Assumptions recorded: {len(req.get('assumptions', []))}", ""]
    # groundability
    L += ["## Groundability flags", ""]
    flags = req.get("groundability_flags", [])
    if flags:
        for f in flags:
            L.append(f"- **{f['topic']}**: {f['status']}; {f.get('action', '')}")
    else:
        L.append("- none: every requested topic was supported")
    if grd.get("dropped_refusals"):
        L.append(f"- assumed refusals dropped because the documents cover them: "
                 f"{', '.join(grd['dropped_refusals'])}")
    if grd.get("restored_topics"):
        L.append(f"- requested subjects restored after the writer dropped them: "
                 f"{', '.join(grd['restored_topics'])}")
    L.append("")
    # agent
    c = cfg
    L += ["## Final agent configuration", "",
          f"- Version {c.version}; chunking `{c.chunking.strategy}` {c.chunking.chunk_size}/"
          f"{c.chunking.chunk_overlap}; top_k {c.retrieval.top_k}, floor "
          f"{c.retrieval.similarity_threshold}, keyword re-query {c.retrieval.keyword_query}; "
          f"refuse below {c.refusal_policy.min_top_score}; temperature {c.temperature}",
          f"- Refuse topics: {', '.join(c.refusal_policy.refuse_topics) or '-'} "
          f"(absolute: {', '.join(c.refusal_policy.absolute_refuse_topics) or '-'})",
          f"- Output contract: JSON {', '.join(c.output_contract.fields)}; citations "
          f"{'required' if c.output_contract.require_citations else 'optional'}", "",
          "### Tools", "", "| Tool | Decision | Reason |", "|---|---|---|"]
    for d in c.design_notes.tool_decisions:
        L.append(f"| `{d.tool}` | {'attached' if d.attached else 'rejected'} | "
                 f"{d.reason.replace('|', '/')} |")
    # iterations
    L += ["", "## Per-iteration scorecard", "",
          "| Iteration | Change | Pass rate | Mean score | Fixed | Regressions | Unstable | "
          "Decision |", "|---|---|---|---|---|---|---|---|"]
    base = its.get("baseline")
    if base:
        b = Scorecard.model_validate(base)
        L.append(f"| 0 (baseline) | - | {_pct(b.pass_rate)} ({b.passed}/{b.total}) | "
                 f"{b.mean_score} | - | - | - | - |")
    for e in its.get("entries", []):
        L.append(f"| {e['iteration']} | {e['operator']}: {e['what_changed'][:70]} | "
                 f"{_pct(e['score_before'])} -> {_pct(e['score_after'])} | "
                 f"{e['mean_score_before']} -> {e['mean_score_after']} | "
                 f"{len(e['fixed'])} | {len(e['regressions'])} | "
                 f"{len(e.get('unstable') or [])} | "
                 f"{'accepted' if e['accepted'] else 'REVERTED'} |")
    if its.get("stop_reason"):
        L += ["", f"Loop stopped: {its['stop_reason']}."]
    dec = its.get("decoding")
    if dec:
        L += ["", f"Every eval ran with reproducible agent decoding (temperature "
                  f"{dec.get('temperature')}, seed {dec.get('seed')})"
              + ("; flipped cases were re-run under both configs and only reproduced flips "
                 "decided accept / revert (non-reproducing flips are 'Unstable')."
                 if its.get("recheck") else ".")]
    by_type = ", ".join(f"{k} {v['passed']}/{v['total']}" for k, v in final_sc.by_type.items())
    L += ["", f"Final by type: {by_type}."]
    # remaining failures
    failed = [r for r in results if not r.passed]
    row_by_id = {r["result"]["case_id"]: r.get("agent", {}) for r in rows}
    classified = classify_all(results, cases, row_by_id, cfg.refusal_policy.min_top_score, None)
    L += ["", "## What still fails, and why", ""]
    if not failed:
        L += ["No case failed on this eval set. That does not mean the agent is perfect: see "
              "'Why this score may be inflated' and the limitations.", ""]
    groups: dict[str, list] = defaultdict(list)
    for cf in classified:
        groups[cf.category.value].append(cf)
    res_by_id = {r.case_id: r for r in results}
    for cat, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        L += [f"### {cat} ({len(items)})", "", f"Why: {WHY[cat]}.", ""]
        for cf in items[:2]:
            r = res_by_id[cf.case_id]
            L += [f"- `{r.case_id}` ({r.subtype}): \"{r.question}\"",
                  f"  - answer: \"{r.answer[:200]}\"",
                  f"  - missing facts: {', '.join(r.facts_missing) or '-'}; flags: "
                  f"{', '.join(r.failure_flags) or '-'}",
                  f"  - evidence: {'; '.join(cf.evidence[-2:])}"]
        if len(items) > 2:
            L.append(f"- … and {len(items) - 2} more ({', '.join(i.case_id for i in items[2:])})")
        L.append("")
    # judge
    L += budget_section(run_dir)
    L += checkpoint_section(run_dir)
    L += ["## How reliable is the judge?", ""]
    if calib:
        L.append(f"- Calibration: the judge agreed with the known verdict on {calib['agree']}/"
                 f"{calib['items']} labelled answers ({_pct(calib['accuracy'])}); misses: "
                 f"{', '.join(calib['misses']) or 'none'}.")
    else:
        L.append("- No calibration run was found: the judge's own accuracy is unknown.")
    L += [f"- Judge model `{final_sc.judge_model}`, agent model `{final_sc.agent_model}`"
          + (": **the same model** (self-preference risk)." if final_sc.same_model else "."),
          f"- {final_sc.llm_judged_cases} final cases were decided by the LLM judge (gray zones); "
          f"{final_sc.disagreements} judge/deterministic disagreements were logged.", ""]
    # limitations
    L += ["## Limitations", "",
          "- Small local model (agent, generator and judge): answers and judgements vary between "
          "runs; scores move by a case or two on re-runs. Evals use a fixed temperature and seed "
          "so that optimizer comparisons are reproducible, while interactive chat uses the "
          "config's own temperature.",
          f"- Eval set size: {final_sc.total} generated cases; each case is "
          f"{1 / max(1, final_sc.total):.0%} of the pass rate. Some generated cases are weak "
          "(contrived edge cases), which can both depress and inflate the score.",
          "- Judge noise: deterministic checks decide most cases, but gray zones depend on a 3B "
          "model; calibration accuracy above is the best estimate of that error.",
          "- The optimizer tries one targeted change per iteration (max 3) and keeps it only if "
          "it improves the score without net regressions; it does not explore combinations.", ""]
    if rows and not any(r.get("text") for row in rows
                        for r in row.get("agent", {}).get("retrieved", [])):
        L.insert(len(L) - 1, "- The failure classification above used a FALLBACK: these results "
                 "were produced before passage texts were stored, so cases whose source was "
                 "retrieved are grouped as prompt_defect without checking whether the passages "
                 "held the answer. Re-run with `--fresh-baseline` for the precise split.")
    L += [
          "## What I would do next", ""] + [f"- {n}" for n in NEXT]
    return "\n".join(L) + "\n"


def write_report(run_dir: str | Path) -> Path:
    """Write runs/<run_id>/final_report.md and return its path."""
    p = Path(run_dir) / "final_report.md"
    p.write_text(build_report(run_dir), encoding="utf-8")
    return p
