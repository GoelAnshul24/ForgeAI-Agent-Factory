"""Per-run observability summary (stretch feature): local, file-based, no monitoring platform.

Built only from what the run already recorded:
  logs/events.jsonl      stage timing, LLM calls (and, since Step 12, tokens / failed calls /
                         LLM latency) per stage, and each attempt's run_finished budget summary
  iter_<n>/results.json  tool calls made by the agent and judge votes per case
  iterations.json        optimizer iterations
  budget.json            configured limits and usage of the latest attempt

A metric that was not recorded (e.g. per-stage tokens in runs made before Step 12) is reported
as null and listed under `not_recorded`; nothing is estimated.
Writes `observability.json` and `observability.md` into the run folder.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

STAGES = ("intake", "generate", "evalgen", "eval", "optimize", "report")
_STAGE_FIELDS = ("prompt_tokens", "completion_tokens", "failed_calls", "llm_latency_s")


def _events(run_dir: Path) -> list[dict[str, Any]]:
    p = run_dir / "logs" / "events.jsonl"
    if not p.is_file():
        return []
    out = []
    for line in p.read_text("utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _json(p: Path) -> Any:
    try:
        return json.loads(p.read_text("utf-8")) if p.is_file() else None
    except (OSError, json.JSONDecodeError):
        return None


def build_observability(run_dir: str | Path) -> dict[str, Any]:
    """The summary as a dict (see module docstring). Missing data stays None."""
    run_dir = Path(run_dir)
    events = _events(run_dir)
    not_recorded: list[str] = []

    # attempts and wall time ------------------------------------------------------------------
    attempts, wall, cur_start = 0, 0.0, None
    finished: list[dict[str, Any]] = []
    for e in events:
        if e.get("type") == "run_started":
            attempts += 1
            cur_start = e.get("ts")
        elif e.get("type") == "run_finished":
            finished.append(e)
            if cur_start is not None and e.get("ts") is not None:
                wall += e["ts"] - cur_start
            cur_start = None

    # per stage -------------------------------------------------------------------------------
    per_stage: dict[str, dict[str, Any]] = {}
    for s in STAGES:
        rows = [e for e in events if e.get("type") == "stage_finished" and e.get("stage") == s]
        if not rows:
            continue
        d: dict[str, Any] = {"runs": len(rows),
                             "seconds": round(sum(e.get("seconds") or 0 for e in rows), 1),
                             "llm_calls": sum(e.get("llm_calls") or 0 for e in rows)}
        for f in _STAGE_FIELDS:
            vals = [e[f] for e in rows if f in e]
            d[f] = (round(sum(vals), 3) if f == "llm_latency_s" else sum(vals)) if vals else None
        per_stage[s] = d
    if per_stage and all(v.get("prompt_tokens") is None for v in per_stage.values()):
        not_recorded.append("per-stage tokens, failed calls and LLM latency (run predates "
                            "per-stage usage logging)")

    # totals across attempts (from each attempt's budget summary) -----------------------------
    budgets = [e.get("budget") or {} for e in finished]
    stage_calls = sum(v["llm_calls"] for v in per_stage.values()) if per_stage else None
    totals: dict[str, Any] = {
        # per-stage counts also cover attempts that were interrupted before run_finished
        "llm_calls": stage_calls if stage_calls is not None else
        (sum(b.get("calls", 0) for b in budgets) if budgets else None),
        "total_tokens": sum(b.get("tokens", 0) for b in budgets) if budgets else None,
        "prompt_tokens": None, "completion_tokens": None, "failed_calls": None,
        "llm_latency_s": None,
    }
    for f, key in (("prompt_tokens", "prompt_tokens"), ("completion_tokens", "completion_tokens"),
                   ("failed_calls", "failed_calls"), ("llm_latency_s", "llm_latency_s")):
        vals = [b[key] for b in budgets if key in b]
        if vals and len(vals) == len(budgets):
            totals[f] = round(sum(vals), 3) if f == "llm_latency_s" else sum(vals)
    if budgets and totals["prompt_tokens"] is None:
        not_recorded.append("prompt/completion split, failed calls and LLM latency for "
                            "attempts made before Step 12")
    if not budgets:
        not_recorded.append("run totals (no finished attempt recorded)")
    elif len(finished) < attempts:
        not_recorded.append(f"token totals for {attempts - len(finished)} interrupted attempt(s) "
                            "(tokens come from each finished attempt's budget summary)")
    not_recorded.append("retries inside a call (generate_json repairs count as separate calls)")

    # tools and judge from results ------------------------------------------------------------
    tool_calls: Counter[str] = Counter()
    prefetched = 0
    judge_calls = 0
    judged_cases = 0
    iters = sorted(run_dir.glob("iter_*/results.json"))
    for p in iters:
        for row in _json(p) or []:
            for t in (row.get("agent") or {}).get("tool_calls", []):
                tool_calls[t.get("tool", "?")] += 1
                prefetched += bool(t.get("prefetched"))
            votes = (row.get("result") or {}).get("llm_votes") or {}
            if votes:
                judged_cases += 1
                judge_calls += sum(len(v) for v in votes.values())
    if not iters:
        not_recorded.append("tool and judge calls (no evaluation results)")

    its = _json(run_dir / "iterations.json") or {}
    entries = its.get("entries", [])
    budget = _json(run_dir / "budget.json")
    last = finished[-1] if finished else {}
    return {
        "run_id": run_dir.name,
        "attempts": attempts,
        "final_status": last.get("status"),
        "wall_time_s": round(wall, 1) if finished else None,
        "stage_time_s": round(sum(v["seconds"] for v in per_stage.values()), 1)
        if per_stage else None,
        "totals": totals,
        "per_stage": per_stage,
        "tools": {"calls": sum(tool_calls.values()), "by_tool": dict(sorted(tool_calls.items())),
                  "prefetched_by_runtime": prefetched,
                  "requested_by_model": sum(tool_calls.values()) - prefetched,
                  "evaluations_scanned": len(iters)},
        "judge": {"llm_judge_calls": judge_calls, "cases_with_llm_votes": judged_cases},
        "optimizer": {"iterations": len(entries),
                      "accepted": sum(1 for e in entries if e.get("accepted")),
                      "reverted": sum(1 for e in entries if e.get("accepted") is False),
                      "stop_reason": its.get("stop_reason")},
        "budget": budget,
        "not_recorded": not_recorded,
    }


def observability_markdown(o: dict[str, Any]) -> str:
    """Readable version of `build_observability`."""
    def v(x: Any) -> str:
        return "not recorded" if x is None else str(x)

    t = o["totals"]
    L = [f"# Observability: {o['run_id']}", "",
         f"Attempts: {o['attempts']} · final status: {v(o['final_status'])} · wall time "
         f"{v(o['wall_time_s'])} s · stage time {v(o['stage_time_s'])} s", "",
         "## LLM usage (all attempts)", "",
         f"- calls: {v(t['llm_calls'])} (failed: {v(t['failed_calls'])})",
         f"- tokens: {v(t['total_tokens'])} (prompt {v(t['prompt_tokens'])}, completion "
         f"{v(t['completion_tokens'])})",
         f"- total LLM latency: {v(t['llm_latency_s'])} s", "",
         "## By stage", "", "| Stage | Runs | Seconds | LLM calls | Tokens (p + c) | Failed | "
         "LLM latency s |", "|---|---|---|---|---|---|---|"]
    for s, d in o["per_stage"].items():
        tok = (f"{d['prompt_tokens']} + {d['completion_tokens']}"
               if d.get("prompt_tokens") is not None else "not recorded")
        L.append(f"| {s} | {d['runs']} | {d['seconds']} | {d['llm_calls']} | {tok} | "
                 f"{v(d.get('failed_calls'))} | {v(d.get('llm_latency_s'))} |")
    tl, j, op = o["tools"], o["judge"], o["optimizer"]
    L += ["", "## Agent, judge and optimizer", "",
          f"- tool calls in evaluations: {tl['calls']} ({tl['prefetched_by_runtime']} prefetched "
          f"by the runtime, {tl['requested_by_model']} requested by the model)"
          + (f"; by tool: {tl['by_tool']}" if tl["by_tool"] else ""),
          f"- LLM judge calls: {j['llm_judge_calls']} over {j['cases_with_llm_votes']} gray-zone "
          "case verdicts",
          f"- optimizer: {op['iterations']} iterations ({op['accepted']} accepted, "
          f"{op['reverted']} reverted); stop: {v(op['stop_reason'])}"]
    b = o.get("budget")
    if b:
        c, u = b.get("configured", {}), b.get("used", {})
        L += ["", "## Budget (latest attempt)", "",
              f"- configured: calls {v(c.get('max_llm_calls'))}, minutes "
              f"{v(c.get('max_minutes'))}, tokens {v(c.get('max_tokens'))}, optimizer "
              f"iterations {v(c.get('max_optimizer_iterations'))}",
              f"- used: {u.get('llm_calls')} calls, {u.get('elapsed_minutes')} min, "
              f"{u.get('total_tokens')} tokens; stopped by budget: {b.get('stopped_by_budget')}"]
    if o["not_recorded"]:
        L += ["", "## Not recorded", ""] + [f"- {x}" for x in o["not_recorded"]]
    return "\n".join(L) + "\n"


def write_observability(run_dir: str | Path) -> dict[str, Path]:
    """Write `observability.json` and `observability.md`; returns their paths."""
    run_dir = Path(run_dir)
    o = build_observability(run_dir)
    j = run_dir / "observability.json"
    m = run_dir / "observability.md"
    j.write_text(json.dumps(o, indent=2, default=str), encoding="utf-8")
    m.write_text(observability_markdown(o), encoding="utf-8")
    return {"json": j, "md": m}
