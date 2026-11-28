"""ForgeAI command line.

    python -m forgeai run --brief "..." --docs <folder> --auto
    python -m forgeai run --brief-file brief.txt --docs <folder> --auto [--run-id ID]
    python -m forgeai run --run-id ID                 # resume (brief/docs taken from the run)
    python -m forgeai serve [--host 127.0.0.1] [--port 8000]

Stretch commands (Step 12):
    python -m forgeai regress --baseline <run|iter|results|config> --candidate <...> [--evals E]
    python -m forgeai tournament <run> [--cases 8] [--candidates 3] [--max-llm-calls N]
    python -m forgeai package <run> [--out DIR] [--zip]
    python -m forgeai observe <run>

Exit codes: 0 completed, 2 failed, 3 blocked by the groundability guard, 4 budget exhausted,
5 stopped at a human checkpoint (rejected), 1 usage / setup error.
regress: 0 candidate accepted, 6 rejected, 2 not comparable.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

EXIT = {"completed": 0, "failed": 2, "blocked": 3, "budget_exhausted": 4,
        "stopped_at_checkpoint": 5}


def _print_event(ev: dict) -> None:
    t = ev.get("type")
    stage = ev.get("stage", "")
    if t == "run_started":
        print(f"[forgeai] run {ev['run_id']} {'resumed' if ev.get('resumed') else 'started'}",
              flush=True)
    elif t == "stage_started":
        print(f"[forgeai] -> {stage} ...", flush=True)
    elif t == "stage_finished":
        extra = {k: v for k, v in ev.items()
                 if k not in ("type", "stage", "ts", "seconds", "llm_calls")}
        print(f"[forgeai]    {stage} done in {ev.get('seconds')}s, {ev.get('llm_calls')} LLM calls"
              + (f" {extra}" if extra else ""), flush=True)
    elif t == "stage_skipped":
        print(f"[forgeai]    {stage} skipped ({ev.get('reason')})", flush=True)
    elif t == "stage_failed":
        print(f"[forgeai] !! {stage} FAILED: {ev.get('error')}", flush=True)
    elif t == "checkpoint":
        print(f"[forgeai]    checkpoint {ev.get('checkpoint')}: {ev.get('action')}", flush=True)
    elif t == "run_finished":
        print(f"[forgeai] finished: {ev['status']}; budget {ev.get('budget')}", flush=True)


def cmd_run(a: argparse.Namespace) -> int:
    """Run or resume the factory."""
    from forgeai.llm import get_llm
    from forgeai.pipeline import FactoryOptions, run_factory

    brief = a.brief
    if a.brief_file:
        brief = Path(a.brief_file).read_text(encoding="utf-8")
    if not brief and not a.run_id:
        print("Give --brief or --brief-file (or --run-id to resume).")
        return 1
    mode = "answers_file" if a.answers_file else ("interactive" if a.interactive else "auto")
    if mode == "interactive" and not sys.stdin.isatty():
        print("stdin is not a terminal: using --auto.")
        mode = "auto"
    from forgeai.checkpoints import make_reviewer, parse_checkpoints

    try:
        cps = parse_checkpoints(a.checkpoints)
    except ValueError as exc:
        print(f"[forgeai] {exc}")
        return 1
    llm = get_llm()
    if not llm.ping():
        print("LLM not reachable. Start Ollama (see scripts/check_setup.py).")
        return 1
    opts = FactoryOptions(mode=mode, answers_file=a.answers_file, policy=a.policy,
                          eval_target=a.eval_target, optimize_target=a.target,
                          max_iterations=a.max_iterations, max_llm_calls=a.max_llm_calls,
                          max_minutes=a.max_minutes, max_tokens=a.max_tokens,
                          summarize_docs=not a.no_doc_summaries,
                          skip_optimize=a.skip_optimize, checkpoints=tuple(sorted(cps)))
    try:
        reviewer = None
        if cps:
            from forgeai.config import get_settings
            from forgeai.db import new_run_id

            a.run_id = a.run_id or new_run_id()
            reviewer = make_reviewer(get_settings().runs_dir / a.run_id, a.checkpoint_file)
        res = run_factory(brief, a.docs, run_id=a.run_id, options=opts, llm=llm,
                          on_event=_print_event, reviewer=reviewer)
    except ValueError as exc:
        print(f"[forgeai] cannot start: {exc}")
        return 1
    print(f"\nRun folder: {res.run_dir}")
    if res.report:
        print(f"Report:     {res.report}")
    if res.pass_rate is not None:
        print(f"Final pass rate: {res.pass_rate:.0%}")
    return EXIT.get(res.status, 2)


def cmd_regress(a: argparse.Namespace) -> int:
    """Compare a candidate with a baseline (results on disk, or configs evaluated now)."""
    from forgeai.regression import RegressionError, is_config, run_regression

    llm = None
    if is_config(Path(a.baseline)) or is_config(Path(a.candidate)):
        from forgeai.llm import get_llm
        from forgeai.llm.budget import BudgetedClient

        llm = get_llm()
        if not llm.ping():
            print("LLM not reachable (needed to evaluate a config).")
            return 1
        if a.max_llm_calls:
            llm = BudgetedClient(llm, max_calls=a.max_llm_calls)
    try:
        report, paths = run_regression(Path(a.baseline), Path(a.candidate),
                                       Path(a.evals) if a.evals else None,
                                       Path(a.out) if a.out else None, llm=llm)
    except RegressionError as exc:
        print(f"[forgeai] cannot compare: {exc}")
        return 1
    print(paths["md"].read_text("utf-8"))
    print(f"Reports: {paths['json']} , {paths['md']}")
    if not report["compatible"]:
        return 2
    return 0 if report["verdict"]["accept"] else 6


def cmd_tournament(a: argparse.Namespace) -> int:
    """Run a standalone prompt tournament on a run's final config (report only)."""
    import json

    from forgeai.judge.runner import eval_cases
    from forgeai.llm import get_llm
    from forgeai.llm.budget import BudgetedClient
    from forgeai.optimizer.tournament import prompt_candidates, run_tournament, select_cases
    from forgeai.regression import load_results
    from forgeai.schemas.agent_config import AgentConfig
    from forgeai.schemas.evals import GeneratedEvalSet

    run = Path(a.run)
    cfg_path = run / "final_agent_config.json"
    if not cfg_path.is_file():
        cfg_path = run / "agent_config.json"
    if not cfg_path.is_file() or not (run / "evals.json").is_file():
        print("[forgeai] the run needs an agent config, evals.json and judged results")
        return 1
    side = load_results(run, "current")
    cfg = AgentConfig.model_validate_json(cfg_path.read_text("utf-8"))
    cases = {c.id: c for c in GeneratedEvalSet.model_validate_json(
        (run / "evals.json").read_text("utf-8")).cases}
    llm = get_llm()
    if not llm.ping():
        print("LLM not reachable.")
        return 1
    budget = BudgetedClient(llm, max_calls=a.max_llm_calls or 0)
    notes: list[str] = []
    results = list(side.results.values())
    cands = prompt_candidates(cfg, [r for r in results if not r.passed], cases, budget,
                              max_candidates=a.candidates, notes=notes)
    ids = select_cases(results, max_cases=a.cases)
    out = Path(a.out) if a.out else run / "tournament"
    res = run_tournament(cfg, cands, ids, lambda p, c: eval_cases(run, p, c, llm=budget),
                         out, budget=budget, notes=notes)
    if res.selected is not None:
        (out / "selected_agent_config.json").write_text(
            res.selected.config.model_dump_json(indent=2), "utf-8")
    print(res.artifacts["md"].read_text("utf-8"))
    print(json.dumps({"budget": budget.summary()}, default=str))
    return 0


def cmd_package(a: argparse.Namespace) -> int:
    """Build the reviewer package for a run."""
    from forgeai.review_package import PackageError, build_package

    try:
        meta = build_package(Path(a.run), Path(a.out) if a.out else None, make_zip=a.zip)
    except PackageError as exc:
        print(f"[forgeai] cannot package: {exc}")
        return 1
    print(f"Review package: {meta['out_dir']} ({len(meta['files'])} files)"
          + (f"; zip: {meta['zip']}" if meta.get("zip") else ""))
    return 0


def cmd_observe(a: argparse.Namespace) -> int:
    """Write and print the observability summary of a run."""
    from forgeai.observability import write_observability

    run = Path(a.run)
    if not run.is_dir():
        print(f"[forgeai] no run folder {run}")
        return 1
    paths = write_observability(run)
    print(paths["md"].read_text("utf-8"))
    return 0


def cmd_serve(a: argparse.Namespace) -> int:
    """Start the FastAPI server."""
    import uvicorn

    uvicorn.run("forgeai.api.app:app", host=a.host, port=a.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for `python -m forgeai`."""
    p = argparse.ArgumentParser(prog="forgeai", description=__doc__,
                                formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="Run (or resume) the whole factory")
    r.add_argument("--brief")
    r.add_argument("--brief-file")
    r.add_argument("--docs", help="Document folder (default: runs/<id>/docs when resuming)")
    r.add_argument("--run-id")
    m = r.add_mutually_exclusive_group()
    m.add_argument("--auto", action="store_true", help="Unattended (default)")
    m.add_argument("--interactive", action="store_true")
    m.add_argument("--answers-file")
    r.add_argument("--policy", choices=["block", "downgrade_to_refuse", "warn"])
    r.add_argument("--eval-target", type=int, default=24)
    r.add_argument("--target", type=float, default=0.85, help="Optimizer target pass rate")
    r.add_argument("--max-iterations", type=int, default=3)
    r.add_argument("--max-llm-calls", type=int, default=None)
    r.add_argument("--max-minutes", type=float, default=None)
    r.add_argument("--max-tokens", type=int, default=None,
                   help="Token budget (enforced only when the provider reports token usage)")
    r.add_argument("--checkpoints", default=None,
                   help="Opt-in human checkpoints: requirements,agent_config,optimizer_proposal "
                        "or all (default: none, fully unattended)")
    r.add_argument("--checkpoint-file", default=None,
                   help="JSON decisions for the checkpoints (non-interactive)")
    r.add_argument("--no-doc-summaries", action="store_true")
    r.add_argument("--skip-optimize", action="store_true")
    r.add_argument("-v", "--verbose", action="store_true")
    sv = sub.add_parser("serve", help="Start the API server")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    rg = sub.add_parser("regress", help="Compare a candidate agent with a baseline")
    rg.add_argument("--baseline", required=True,
                    help="Run folder, iter_<n> folder, results.json, or agent config JSON")
    rg.add_argument("--candidate", required=True, help="Same kinds as --baseline")
    rg.add_argument("--evals", help="evals.json or run folder (required to evaluate a config)")
    rg.add_argument("--out", help="Output folder (default runs/_regressions/<timestamp>)")
    rg.add_argument("--max-llm-calls", type=int, default=None)
    tn = sub.add_parser("tournament", help="Compare prompt candidates on a run (report only)")
    tn.add_argument("run")
    tn.add_argument("--cases", type=int, default=8)
    tn.add_argument("--candidates", type=int, default=3, choices=[1, 2, 3])
    tn.add_argument("--max-llm-calls", type=int, default=None)
    tn.add_argument("--out", default=None)
    pk = sub.add_parser("package", help="Build a reviewer package for a run")
    pk.add_argument("run")
    pk.add_argument("--out", default=None)
    pk.add_argument("--zip", action="store_true")
    ob = sub.add_parser("observe", help="Write the observability summary of a run")
    ob.add_argument("run")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if getattr(a, "verbose", False) else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    handlers = {"run": cmd_run, "serve": cmd_serve, "regress": cmd_regress,
                "tournament": cmd_tournament, "package": cmd_package, "observe": cmd_observe}
    return handlers[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
