"""ForgeAI command line.

    python -m forgeai run --brief "..." --docs <folder> --auto
    python -m forgeai run --brief-file brief.txt --docs <folder> --auto [--run-id ID]
    python -m forgeai run --run-id ID                 # resume (brief/docs taken from the run)
    python -m forgeai serve [--host 127.0.0.1] [--port 8000]

Exit codes: 0 completed, 2 failed, 3 blocked by the groundability guard, 4 budget exhausted,
1 usage / setup error.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

EXIT = {"completed": 0, "failed": 2, "blocked": 3, "budget_exhausted": 4}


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
    llm = get_llm()
    if not llm.ping():
        print("LLM not reachable. Start Ollama (see scripts/check_setup.py).")
        return 1
    opts = FactoryOptions(mode=mode, answers_file=a.answers_file, policy=a.policy,
                          eval_target=a.eval_target, optimize_target=a.target,
                          max_iterations=a.max_iterations, max_llm_calls=a.max_llm_calls,
                          max_minutes=a.max_minutes, summarize_docs=not a.no_doc_summaries,
                          skip_optimize=a.skip_optimize)
    try:
        res = run_factory(brief, a.docs, run_id=a.run_id, options=opts, llm=llm,
                          on_event=_print_event)
    except ValueError as exc:
        print(f"[forgeai] cannot start: {exc}")
        return 1
    print(f"\nRun folder: {res.run_dir}")
    if res.report:
        print(f"Report:     {res.report}")
    if res.pass_rate is not None:
        print(f"Final pass rate: {res.pass_rate:.0%}")
    return EXIT.get(res.status, 2)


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
    r.add_argument("--no-doc-summaries", action="store_true")
    r.add_argument("--skip-optimize", action="store_true")
    r.add_argument("-v", "--verbose", action="store_true")
    sv = sub.add_parser("serve", help="Start the API server")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if getattr(a, "verbose", False) else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    return cmd_run(a) if a.cmd == "run" else cmd_serve(a)


if __name__ == "__main__":
    raise SystemExit(main())
