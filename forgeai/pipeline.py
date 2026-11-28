"""The factory: brief + document folder -> tested, optimized agent + honest report, unattended.

Stages (each writes into runs/<run_id>/ and records status/timing in SQLite):
  intake    inventory + indexing + clarifying Q&A + requirements + groundability guard
  generate  declarative agent config (+ agent index)
  evalgen   generated eval set
  eval      baseline evaluation (iter_0)
  optimize  critic–optimizer loop (max 3 iterations)
  report    final_report.md

Resumable: re-running with the same run_id skips stages recorded as done whose artifacts exist.
Robust: a failing stage is recorded, later stages are skipped, and a partial report is written.
Budgeted: a global LLM-call / wall-time budget stops the run cleanly between stages.
"""

from __future__ import annotations

import json
import logging
import shutil
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict

from forgeai import db
from forgeai.config import get_settings
from forgeai.llm import LLMClient, get_llm
from forgeai.paths import portable_path
from forgeai.llm.budget import BudgetedClient, usage_window

logger = logging.getLogger(__name__)

STAGES = ("intake", "generate", "evalgen", "eval", "optimize", "report")
STAGE_OUTPUTS: dict[str, tuple[str, ...]] = {
    "intake": ("requirements.json", "groundability_report.json"),
    "generate": ("agent_config.json",),
    "evalgen": ("evals.json",),
    "eval": ("iter_0/scorecard.json",),
    "optimize": ("iterations.json",),
    "report": ("final_report.md",),
}
EventFn = Callable[[dict[str, Any]], None]


@dataclass
class FactoryOptions:
    """Tunables for one factory run."""

    mode: str = "auto"                 # auto | interactive | answers_file
    answers_file: str | None = None
    policy: str | None = None          # groundability policy override
    eval_target: int = 24
    optimize_target: float = 0.85
    max_iterations: int = 3
    max_llm_calls: int | None = None   # None -> settings
    max_minutes: float | None = None   # None -> settings
    max_tokens: int | None = None      # None -> settings (0 = off; enforced only when reported)
    checkpoints: tuple[str, ...] = ()  # opt-in human checkpoints (see forgeai/checkpoints.py)
    summarize_docs: bool = True
    skip_optimize: bool = False
    seed: int = 7


class FactoryResult(BaseModel):
    """Outcome of `run_factory`."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    run_id: str
    run_dir: Path
    status: str            # completed | failed | blocked | budget_exhausted | stopped_at_checkpoint
    stages: list[dict[str, Any]]
    error: str | None = None
    report: Path | None = None
    pass_rate: float | None = None
    budget: dict[str, Any] = {}


def _outputs_exist(run_dir: Path, stage: str) -> bool:
    return all((run_dir / p).is_file() for p in STAGE_OUTPUTS[stage])


def _emit(run_dir: Path, on_event: EventFn | None, **event: Any) -> None:
    event = {"ts": round(time.time(), 3), **event}
    logs = run_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with open(logs / "events.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, default=str) + "\n")
    if on_event:
        try:
            on_event(event)
        except Exception:  # noqa: BLE001 - a broken listener must not stop the factory
            logger.exception("event listener failed")


def _load_preset_questions(run_dir: Path) -> list | None:
    p = run_dir / "questions.json"
    if not p.is_file():
        return None
    from forgeai.intake.interviewer import ProposedQuestion

    data = json.loads(p.read_text("utf-8"))
    return [ProposedQuestion.model_validate(q) for q in data.get("questions", [])]


def write_budget(run_dir: Path, budget: BudgetedClient, opt: "FactoryOptions",
                 status: str) -> Path:
    """`budget.json`: configured limits, usage, and whether the run stopped on the budget."""
    summ = budget.summary()
    data = {
        "status": status,
        "stopped_by_budget": status == "budget_exhausted",
        "reason": budget.reason,
        "configured": {"max_llm_calls": summ["max_calls"] or None,
                       "max_minutes": round(summ["max_seconds"] / 60, 2) or None,
                       "max_tokens": summ["max_tokens"] or None,
                       "max_optimizer_iterations": opt.max_iterations},
        "used": {"llm_calls": summ["calls"], "failed_llm_calls": summ["failed_calls"],
                 "elapsed_minutes": round(summ["elapsed_s"] / 60, 2),
                 "prompt_tokens": summ["prompt_tokens"],
                 "completion_tokens": summ["completion_tokens"], "total_tokens": summ["tokens"],
                 "llm_latency_s": summ["llm_latency_s"]},
        "token_accounting": ("reported by the provider" if summ["tokens_reported"] else
                             "not reported by the provider (token limit not enforced)"),
        "token_limit_enforced": summ["token_limit_enforced"],
    }
    out = run_dir / "budget.json"
    out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return out


def _stage_checkpoint(name: str, run_dir: Path, checkpoints: Any, done: set[str],
                      on_event: EventFn | None) -> str:
    """Run the checkpoint that follows `name` (if enabled). Returns approve | edit | reject.

    On resume a recorded decision is reused; a checkpoint is never asked once the stage after
    it has already run (editing then would make artifacts inconsistent).
    """
    from forgeai import checkpoints as C

    if name == "intake" and checkpoints.is_enabled("requirements") and "generate" not in done:
        from forgeai.intake.artifacts import requirements_markdown, write_text
        from forgeai.schemas.groundability import GroundabilityReport
        from forgeai.schemas.requirements import Requirements

        payload = json.loads((run_dir / "requirements.json").read_text("utf-8"))
        action, final = checkpoints.check(
            "requirements", "intake", payload, C.validate_requirements,
            title="Requirements and groundability classification",
            summary=C.requirements_summary(payload))
        if action == "edit" and final != payload:
            req = Requirements.model_validate(final)
            (run_dir / "requirements.json").write_text(req.model_dump_json(indent=2), "utf-8")
            rp = run_dir / "groundability_report.json"
            rep = GroundabilityReport.model_validate_json(rp.read_text("utf-8")) \
                if rp.is_file() else None
            write_text(run_dir / "requirements.md", requirements_markdown(req, rep))
        _emit(run_dir, on_event, type="checkpoint", checkpoint="requirements", action=action)
        return action
    if name == "generate" and checkpoints.is_enabled("agent_config") and "evalgen" not in done:
        from forgeai.generator.artifacts import agent_config_markdown
        from forgeai.intake.artifacts import write_text
        from forgeai.schemas.agent_config import AgentConfig
        from forgeai.schemas.requirements import Requirements

        req = Requirements.model_validate_json((run_dir / "requirements.json").read_text("utf-8"))
        payload = json.loads((run_dir / "agent_config.json").read_text("utf-8"))
        action, final = checkpoints.check(
            "agent_config", "generate", payload,
            lambda p: C.validate_agent_config(p, req), title="Generated agent configuration",
            summary=C.agent_config_summary(payload))
        if action == "edit" and final != payload:
            cfg = AgentConfig.model_validate(final)
            (run_dir / "agent_config.json").write_text(cfg.model_dump_json(indent=2), "utf-8")
            write_text(run_dir / "agent_config.md", agent_config_markdown(cfg))
        _emit(run_dir, on_event, type="checkpoint", checkpoint="agent_config", action=action)
        return action
    return "approve"


def _optimizer_checkpoint(checkpoints: Any) -> Callable[..., Any]:
    """`approve_fn` for the optimizer: review each proposed config before it is evaluated."""
    from forgeai import checkpoints as C

    def approve(iteration: int, operator: str, description: str, diff: list[str],
                proposed: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        summary = "\n".join([f"Iteration {iteration}: {operator}", description, "Diff:"]
                            + [f"  {d}" for d in diff])
        return checkpoints.check("optimizer_proposal", f"iteration-{iteration}-{operator}",
                                 proposed, C.validate_agent_config,
                                 title="Optimizer proposal", summary=summary)
    return approve


def write_partial_report(run_dir: Path, stages: list[dict[str, Any]], status: str,
                         error: str | None) -> Path:
    """Report for a run that did not finish: stage table, error, plus the full report body when
    enough artifacts exist (agent config + evals + baseline results)."""
    lines = ["# Final report (PARTIAL)", "",
             f"**Run status: {status}.** Not every stage completed; the sections below cover "
             "only what was produced.", ""]
    from forgeai.reporting.report import budget_section

    lines += budget_section(run_dir)
    if error:
        lines += ["**Error:**", "", "```text", error.strip()[-2000:], "```", ""]
    lines += ["| Stage | Status | Seconds | LLM calls | Error |", "|---|---|---|---|---|"]
    for s in stages:
        lines.append(f"| {s['stage']} | {s['status']} | {s.get('seconds', 0)} | "
                     f"{s.get('llm_calls', 0)} | {(s.get('error') or '')[:80]} |")
    body = ""
    if all((run_dir / p).is_file() for p in ("agent_config.json", "evals.json",
                                             "iter_0/results.json")):
        try:
            from forgeai.reporting import build_report

            body = build_report(run_dir)
        except Exception as exc:  # noqa: BLE001
            body = f"_(full report could not be built: {type(exc).__name__}: {exc})_\n"
    elif (run_dir / "requirements.md").is_file():
        body = (run_dir / "requirements.md").read_text("utf-8")
    produced = sorted(str(p.relative_to(run_dir)).replace("\\", "/") for p in run_dir.rglob("*")
                      if p.is_file() and "logs" not in p.parts)
    lines += ["", "## Artifacts produced", ""] + [f"- `{p}`" for p in produced]
    if body:
        lines += ["", "---", "", body]
    out = run_dir / "final_report.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def run_factory(
    brief: str | None,
    docs_folder: str | Path | None,
    run_id: str | None = None,
    options: FactoryOptions | None = None,
    llm: LLMClient | None = None,
    on_event: EventFn | None = None,
    ask: Callable[[str], str] | None = None,
    runs_dir: Path | None = None,
    db_path: Path | str | None = None,
    reviewer: Any = None,
) -> FactoryResult:
    """Run (or resume) the whole factory for one brief and document folder.

    `options.checkpoints` + `reviewer` enable optional human checkpoints; without them the run
    is fully unattended. Budgets (calls / minutes / tokens) are enforced on every LLM call.
    """
    s = get_settings()
    opt = options or FactoryOptions()
    runs_dir = Path(runs_dir or s.runs_dir)
    db_path = db_path or s.db_path
    run_id = run_id or db.new_run_id()
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    if brief is None or not brief.strip():
        if (run_dir / "brief.txt").is_file():
            brief = (run_dir / "brief.txt").read_text("utf-8")
        else:
            raise ValueError("a brief is required (none given and no brief.txt in the run)")
    if docs_folder is None:
        docs_folder = run_dir / "docs"
    docs_folder = Path(docs_folder)
    if not docs_folder.is_dir():
        raise ValueError(f"document folder not found: {docs_folder}")

    budget = BudgetedClient(
        llm or get_llm(),
        max_calls=opt.max_llm_calls if opt.max_llm_calls is not None else s.budget_max_llm_calls,
        max_seconds=60 * (opt.max_minutes if opt.max_minutes is not None else s.budget_max_minutes),
        max_tokens=opt.max_tokens if opt.max_tokens is not None else s.budget_max_tokens)
    from forgeai.checkpoints import CheckpointManager

    checkpoints = CheckpointManager(run_dir, set(opt.checkpoints), reviewer)
    conn = db.connect(db_path)
    if db.get_run(conn, run_id) is None:
        db.create_run(conn, brief, str(docs_folder.resolve()), meta={"mode": opt.mode},
                      run_id=run_id)
    db.update_run_status(conn, run_id, "running")
    done = {st["stage"] for st in db.get_stages(conn, run_id) if st["status"] == "done"}

    log_handler = logging.FileHandler(run_dir / "logs" / "pipeline.log", encoding="utf-8") \
        if (run_dir / "logs").mkdir(parents=True, exist_ok=True) is None else None
    if log_handler:
        log_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logging.getLogger("forgeai").addHandler(log_handler)
    _emit(run_dir, on_event, type="run_started", run_id=run_id, resumed=bool(done))

    def stage_fn(name: str) -> Callable[[], Any]:
        if name == "intake":
            from forgeai.intake import run_intake

            answers = opt.answers_file
            mode = opt.mode
            if answers is None and (run_dir / "answers.json").is_file():
                answers, mode = str(run_dir / "answers.json"), "answers_file"
            return lambda: run_intake(
                brief, docs_folder, mode=mode, answers_file=answers, policy=opt.policy,
                run_id=run_id, llm=budget, ask=ask, summarize_docs=opt.summarize_docs,
                runs_dir=runs_dir, db_path=db_path,
                preset_questions=_load_preset_questions(run_dir))
        if name == "generate":
            from forgeai.generator import run_generate

            return lambda: run_generate(run_dir, llm=budget, db_path=db_path)
        if name == "evalgen":
            from forgeai.evals import run_evalgen

            return lambda: run_evalgen(run_dir, target=opt.eval_target, seed=opt.seed, llm=budget,
                                       db_path=db_path)
        if name == "eval":
            from forgeai.judge import run_eval

            return lambda: run_eval(run_dir, iteration=0, llm=budget, db_path=db_path)
        if name == "optimize":
            from forgeai.optimizer import run_optimization

            approve = _optimizer_checkpoint(checkpoints) \
                if checkpoints.is_enabled("optimizer_proposal") else None
            return lambda: run_optimization(run_dir, max_iterations=opt.max_iterations,
                                            target=opt.optimize_target, llm=budget,
                                            db_path=db_path, approve_fn=approve)
        from forgeai.reporting import write_report

        return lambda: write_report(run_dir)

    status, error = "completed", None
    try:
        for name in STAGES:
            if name in done and _outputs_exist(run_dir, name):
                _emit(run_dir, on_event, type="stage_skipped", stage=name, reason="already done")
                if _stage_checkpoint(name, run_dir, checkpoints, done, on_event) == "reject":
                    status = "stopped_at_checkpoint"
                    break
                continue
            if name == "optimize" and opt.skip_optimize:
                db.set_stage(conn, run_id, name, "skipped")
                _emit(run_dir, on_event, type="stage_skipped", stage=name, reason="skip_optimize")
                continue
            if budget.exhausted:
                status = "budget_exhausted"
                break
            if name == "report":
                write_budget(run_dir, budget, opt, "completed")
            db.set_stage(conn, run_id, name, "running")
            _emit(run_dir, on_event, type="stage_started", stage=name)
            t0, calls0 = time.perf_counter(), budget.calls_made
            try:
                out = stage_fn(name)()
            except Exception as exc:  # noqa: BLE001 - record, stop, report
                secs = round(time.perf_counter() - t0, 1)
                error = f"{name}: {type(exc).__name__}: {exc}"
                db.set_stage(conn, run_id, name, "failed", secs, budget.calls_made - calls0,
                             error[:500])
                _emit(run_dir, on_event, type="stage_failed", stage=name, error=error,
                      traceback=traceback.format_exc()[-1500:])
                status = "budget_exhausted" if budget.exhausted else "failed"
                break
            secs = round(time.perf_counter() - t0, 1)
            db.set_stage(conn, run_id, name, "done", secs, budget.calls_made - calls0)
            info: dict[str, Any] = {}
            if name == "intake":
                shutil.copyfile(run_dir / "groundability_report.json",
                                run_dir / "groundability.json")
                info = {"blocked": out.blocked, "warnings": len(out.warnings)}
            elif name == "evalgen":
                info = {"cases": len(out.evalset.cases), "shortfall": out.evalset.shortfall}
            elif name in ("eval",):
                info = {"passed": out.scorecard.passed, "total": out.scorecard.total}
            elif name == "optimize":
                info = {"final_pass_rate": out.final.pass_rate, "stop": out.stop_reason,
                        "iterations": len(out.entries)}
            win = usage_window(budget.usage, calls0)
            win.pop("llm_calls")
            _emit(run_dir, on_event, type="stage_finished", stage=name, seconds=secs,
                  llm_calls=budget.calls_made - calls0, **win, **info)
            if name == "intake" and out.blocked:
                status = "blocked"
                break
            if _stage_checkpoint(name, run_dir, checkpoints, done, on_event) == "reject":
                status = "stopped_at_checkpoint"
                break
            if budget.exhausted:
                status = "budget_exhausted"
                break
    finally:
        stages = db.get_stages(conn, run_id)
        report = None
        if status != "completed":
            for name in STAGES:  # record what will not run
                if name not in {st["stage"] for st in stages}:
                    db.set_stage(conn, run_id, name, "skipped",
                                 error=f"not run: {status}")
            stages = db.get_stages(conn, run_id)
            write_budget(run_dir, budget, opt, status)
            report = write_partial_report(run_dir, stages, status,
                                          error or budget.reason)
        elif (run_dir / "final_report.md").is_file():
            report = run_dir / "final_report.md"
        pass_rate = None
        if (run_dir / "iterations.json").is_file():
            pass_rate = json.loads((run_dir / "iterations.json").read_text("utf-8"))["final"].get(
                "passed", 0) / max(1, json.loads((run_dir / "iterations.json").read_text(
                    "utf-8"))["final"].get("total", 1))
        db.update_run_status(conn, run_id, "completed" if status == "completed" else
                             ("partial" if status in ("budget_exhausted", "blocked",
                                                      "stopped_at_checkpoint") else "failed"))
        write_budget(run_dir, budget, opt, status)
        _emit(run_dir, on_event, type="run_finished", status=status, error=error,
              budget=budget.summary(), report=portable_path(report) if report else None)
        try:
            from forgeai.observability import write_observability

            write_observability(run_dir)
        except Exception:  # noqa: BLE001 - observability must never break a run
            logger.exception("observability summary failed")
        conn.close()
        if log_handler:
            logging.getLogger("forgeai").removeHandler(log_handler)
            log_handler.close()
    return FactoryResult(run_id=run_id, run_dir=run_dir, status=status, stages=stages,
                         error=error, report=report, pass_rate=pass_rate, budget=budget.summary())
