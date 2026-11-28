"""Run an agent over its eval set and judge every case.

`run_eval(run_dir, iteration)` writes runs/<run_id>/iter_<n>/{results.json, scorecard.json,
scorecard.md} and records the score in SQLite.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from forgeai import db
from forgeai.config import get_settings
from forgeai.intake.artifacts import write_json, write_text
from forgeai.judge.deterministic import Embed
from forgeai.judge.llm_judge import LLMJudge, get_judge_llm
from forgeai.judge.scoring import build_scorecard, judge_case
from forgeai.llm import LLMClient, get_llm
from forgeai.llm.base import set_decoding_seed
from forgeai.llm.budget import BudgetedClient
from forgeai.runtime.agent import Agent, Retriever
from forgeai.schemas.evals import EvalCase, GeneratedEvalSet, Scorecard
from forgeai.schemas.judge import CaseResult


class EvalRunOutcome(BaseModel):
    """Result of `run_eval`."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    run_id: str
    iteration: int
    scorecard: Scorecard
    results: list[CaseResult]
    artifacts: dict[str, Path]


def _default_embed() -> Embed:
    from forgeai.docproc.indexer import get_embedder

    return get_embedder().embed


def load_reliability(path: Path) -> dict[str, Any] | None:
    """Summary of the latest judge calibration, if one was saved."""
    if not path.is_file():
        return None
    data = json.loads(path.read_text("utf-8"))
    return {k: data.get(k) for k in ("items", "agree", "accuracy", "misses", "judge_model",
                                      "llm_used")}


def eval_decoding(settings=None) -> dict[str, Any]:
    """Decoding used for the agent in every eval run: a fixed temperature (default 0) and seed,
    so a baseline and a candidate config are compared on the same footing and an unchanged
    case gets the same answer in both runs (sampling noise must not decide optimizer changes)."""
    s = settings or get_settings()
    return {"temperature": s.eval_temperature, "seed": s.eval_seed}


def prepare_eval_agent(agent: Agent, decoding: dict[str, Any]) -> None:
    """Apply the eval decoding to a loaded agent (in memory only; the config file is untouched)."""
    if decoding.get("temperature") is not None:
        agent.config = agent.config.model_copy(update={"temperature": decoding["temperature"]})


def _row(res: CaseResult, resp: Any) -> dict[str, Any]:
    return {"result": res.model_dump(mode="json"), "agent": {
        "refusal_kind": resp.refusal_kind, "refusal_reason": resp.refusal_reason,
        "confidence": resp.confidence, "steps": resp.trace.steps,
        "retrieved": [{"source": c.source, "section": c.section, "score": c.score,
                       "in_context": c.in_context, "chunk_id": c.chunk_id,
                       "text": c.text[:1500] if c.in_context else ""}
                      for c in resp.trace.retrieved],
        "tool_calls": [t.model_dump(mode="json") for t in resp.trace.tool_calls],
        "warnings": resp.trace.warnings, "fallback": resp.trace.fallback}}


def eval_cases(
    run_dir: str | Path,
    config_path: str | Path,
    case_ids: list[str],
    llm: LLMClient | None = None,
    judge_llm: LLMClient | None = None,
    retriever: Retriever | None = None,
    embed: Embed | None = None,
    use_llm_judge: bool = True,
    evals_path: str | Path | None = None,
    rows_out: list[dict[str, Any]] | None = None,
) -> dict[str, CaseResult]:
    """Answer and judge only `case_ids` with the config at `config_path`, writing nothing.

    `evals_path` overrides `<run_dir>/evals.json`; `rows_out` (if given) receives the same
    per-case rows `run_eval` stores in results.json (judge result + agent trace summary).

    Used by the optimizer to re-check cases whose verdict flipped between two configs.
    """
    s = get_settings()
    run_dir = Path(run_dir)
    ev_path = Path(evals_path) if evals_path else run_dir / "evals.json"
    evalset = GeneratedEvalSet.model_validate_json(ev_path.read_text("utf-8"))
    wanted = set(case_ids)
    cases: list[EvalCase] = [c for c in evalset.cases if c.id in wanted]
    llm = llm or get_llm()
    agent = Agent.from_config(config_path, llm=llm, retriever=retriever)
    decoding = eval_decoding(s)
    prepare_eval_agent(agent, decoding)
    jllm = judge_llm or get_judge_llm(llm)
    if isinstance(llm, BudgetedClient):
        jllm = llm.share(jllm)  # a separately configured judge draws from the same budget
    judge = LLMJudge(jllm) if use_llm_judge else None
    emb = embed if embed is not None else _default_embed()
    previous = llm.seed
    set_decoding_seed(llm, decoding["seed"])
    try:
        out = {}
        for case in cases:
            resp = agent.answer(case.question)
            out[case.id] = judge_case(case, resp, agent.config.output_contract,
                                      agent.config.refusal_policy.refusal_message, judge=judge,
                                      embed=emb, pass_threshold=s.judge_pass_threshold)
            if rows_out is not None:
                rows_out.append(_row(out[case.id], resp))
        return out
    finally:
        set_decoding_seed(llm, previous)


def scorecard_markdown(sc: Scorecard, results: list[CaseResult]) -> str:
    """Readable scorecard plus one line per case."""
    lines = [f"# Scorecard: iteration {sc.iteration}", "",
             f"**{sc.passed}/{sc.total} passed ({sc.pass_rate:.0%})**, mean score "
             f"{sc.mean_score:.2f}, pass threshold {sc.pass_threshold}", "",
             f"Judge model `{sc.judge_model}`, agent model `{sc.agent_model}`"
             + (" — **same model** (self-preference risk; see bias defenses)" if sc.same_model
                else ""),
             f"LLM-decided cases: {sc.llm_judged_cases}; judge/deterministic disagreements: "
             f"{sc.disagreements}"]
    if sc.decoding:
        lines.append(f"Agent decoding for this eval: temperature {sc.decoding.get('temperature')}, "
                     f"seed {sc.decoding.get('seed')} (reproducible evaluation)")
    if sc.judge_reliability:
        jr = sc.judge_reliability
        lines.append(f"Judge reliability (calibration): {jr.get('agree')}/{jr.get('items')} "
                     f"({(jr.get('accuracy') or 0):.0%}); misses: {jr.get('misses') or 'none'}")
    lines += ["", "| Type | Passed | Total |", "|---|---|---|"]
    lines += [f"| {t} | {v['passed']} | {v['total']} |" for t, v in sc.by_type.items()]
    lines += ["", "| Subtype | Passed | Total |", "|---|---|---|"]
    lines += [f"| {t} | {v['passed']} | {v['total']} |" for t, v in sc.by_subtype.items()]
    if sc.failure_flags:
        lines += ["", "Failure flags: " + ", ".join(f"{k} {v}" for k, v in
                                                     sorted(sc.failure_flags.items()))]
    lines += ["", "| Case | Subtype | Pass | Score | Facts | Grounded | Flags | Decided by |",
              "|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r.case_id} | {r.subtype} | {'PASS' if r.passed else 'fail'} | "
                     f"{r.score:.2f} | {r.fact_coverage:.2f} | {r.grounded} | "
                     f"{', '.join(r.failure_flags) or '-'} | "
                     f"{', '.join(f'{k}:{v}' for k, v in r.decided_by.items())} |")
    return "\n".join(lines)


def run_eval(
    run_dir: str | Path,
    iteration: int = 0,
    llm: LLMClient | None = None,
    judge_llm: LLMClient | None = None,
    retriever: Retriever | None = None,
    embed: Embed | None = None,
    audit: bool = False,
    limit: int | None = None,
    use_llm_judge: bool = True,
    db_path: str | Path | None = None,
    calibration_path: Path | None = None,
    config_path: str | Path | None = None,
) -> EvalRunOutcome:
    """Answer every eval case with the run's agent and judge it.

    Raises:
        FileNotFoundError: if agent_config.json or evals.json is missing.
    """
    s = get_settings()
    run_dir = Path(run_dir)
    run_id = run_dir.name
    cfg_path = Path(config_path) if config_path else run_dir / "agent_config.json"
    for needed in (cfg_path, run_dir / "evals.json"):
        if not needed.is_file():
            raise FileNotFoundError(f"{needed} not found")
    evalset = GeneratedEvalSet.model_validate_json((run_dir / "evals.json").read_text("utf-8"))
    cases = evalset.cases[:limit] if limit else evalset.cases
    llm = llm or get_llm()
    agent = Agent.from_config(cfg_path, llm=llm, retriever=retriever)
    decoding = eval_decoding(s)
    prepare_eval_agent(agent, decoding)
    previous_seed = llm.seed
    set_decoding_seed(llm, decoding["seed"])
    jllm = judge_llm or get_judge_llm(llm)
    if isinstance(llm, BudgetedClient):
        jllm = llm.share(jllm)  # a separately configured judge draws from the same budget
    judge = LLMJudge(jllm) if use_llm_judge else None
    emb = embed if embed is not None else _default_embed()
    cfg = agent.config
    conn = db.connect(db_path or s.db_path)
    if db.get_run(conn, run_id) is None:
        db.create_run(conn, "", str(agent.docs_dir), meta={"imported": True}, run_id=run_id)
    db.update_run_status(conn, run_id, "evaluating")
    out_dir = run_dir / f"iter_{iteration}"
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    results: list[CaseResult] = []
    rows: list[dict[str, Any]] = []
    try:
        for case in cases:
            resp = agent.answer(case.question)
            res = judge_case(case, resp, cfg.output_contract, cfg.refusal_policy.refusal_message,
                             judge=judge, embed=emb, pass_threshold=s.judge_pass_threshold,
                             audit=audit)
            results.append(res)
            rows.append(_row(res, resp))
        reliability = load_reliability(calibration_path or (s.runs_dir / "judge_calibration.json"))
        sc = build_scorecard(iteration, results, s.judge_pass_threshold,
                             judge_model=jllm.model if judge else "(deterministic only)",
                             agent_model=llm.model, judge_reliability=reliability)
        if judge is not None and jllm is llm:
            sc.same_model = True
        sc.decoding = decoding
        artifacts = {
            "results": write_json(out_dir / "results.json", rows),
            "scorecard": write_json(out_dir / "scorecard.json", sc),
            "failures": write_json(out_dir / "failures.json",
                                   [r.model_dump(mode="json") for r in results if not r.passed]),
            "scorecard_md": write_text(out_dir / "scorecard.md", scorecard_markdown(sc, results)),
        }
        db.record_score(conn, run_id, iteration, total=sc.total, passed=sc.passed,
                        detail={"mean_score": sc.mean_score, "by_type": sc.by_type,
                                "failure_flags": sc.failure_flags,
                                "seconds": round(time.perf_counter() - t0, 1),
                                "usage": llm.usage.summary()})
        db.update_run_status(conn, run_id, "evaluated")
        return EvalRunOutcome(run_id=run_id, iteration=iteration, scorecard=sc, results=results,
                              artifacts=artifacts)
    except Exception:
        db.update_run_status(conn, run_id, "failed")
        raise
    finally:
        set_decoding_seed(llm, previous_seed)
        conn.close()
