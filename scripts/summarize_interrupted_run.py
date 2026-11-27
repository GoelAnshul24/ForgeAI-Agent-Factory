r"""Summarize a factory run whose optimizer was stopped before writing iterations.json.

Deterministic, no LLM calls. Writes into the run folder:
  * iterations_partial.json / .md -- per completed iteration: config change vs the baseline
    (from iter_<n>/agent_config.json), pass rate / mean score before and after, cases fixed and
    regressed (per-case compare with iter_0), and whether the loop's own accept rule
    (pass rate up by > tolerance AND regressions < fixed) WOULD accept it. The loop's actual
    decision was never logged, so this is labelled as reconstructed.
  * final_report.md -- via `pipeline.write_partial_report` (PARTIAL header + stage table + the
    normal report body, built on the baseline iter_0 because no accepted state was recorded).

Usage: .venv\Scripts\python scripts/summarize_interrupted_run.py runs/<run_id> [--reason "..."]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TOLERANCE = 0.01   # same default as optimizer.loop.run_optimization


def _flat(obj, prefix=""):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_flat(v, f"{prefix}{k}."))
    else:
        out[prefix.rstrip(".")] = obj
    return out


def config_diff(base: dict, new: dict) -> list[str]:
    """Readable differences, system prompt reported as added lines only."""
    fb, fn = _flat(base), _flat(new)
    diff = []
    for k in sorted(set(fb) | set(fn)):
        if fb.get(k) == fn.get(k) or k.startswith("provenance") or k.startswith("design_notes"):
            continue
        if k == "system_prompt":
            old = set(str(fb.get(k, "")).splitlines())
            added = [l.strip() for l in str(fn.get(k, "")).splitlines() if l not in old and l.strip()]
            diff.append("system_prompt: + " + " | ".join(added)[:400])
        else:
            diff.append(f"{k}: {fb.get(k)!r} -> {fn.get(k)!r}")
    return diff


def _load_sc(path: Path) -> dict:
    sc = json.loads(path.read_text("utf-8"))
    sc["pass_rate"] = round(sc["passed"] / sc["total"], 4) if sc.get("total") else 0.0
    return sc


def _cases(it: Path) -> dict[str, bool]:
    rows = json.loads((it / "results.json").read_text("utf-8"))
    rows = rows if isinstance(rows, list) else rows.get("results", [])
    return {r["result"]["case_id"]: bool(r["result"]["passed"]) for r in rows}


def summarize(run_dir: Path) -> dict:
    """Build the reconstructed iteration log for `run_dir`."""
    base_cfg = json.loads((run_dir / "agent_config.json").read_text("utf-8"))
    sc0 = _load_sc(run_dir / "iter_0" / "scorecard.json")
    base = _cases(run_dir / "iter_0")
    entries = []
    n = 1
    while (run_dir / f"iter_{n}").is_dir():
        it = run_dir / f"iter_{n}"
        cfg = json.loads((it / "agent_config.json").read_text("utf-8")) \
            if (it / "agent_config.json").is_file() else None
        e = {"iteration": n, "config_diff_vs_baseline": config_diff(base_cfg, cfg) if cfg else [],
             "evaluated": (it / "scorecard.json").is_file()}
        if e["evaluated"]:
            sc = _load_sc(it / "scorecard.json")
            now = _cases(it)
            fixed = sorted(c for c, ok in now.items() if ok and not base.get(c, False))
            regr = sorted(c for c, ok in now.items() if not ok and base.get(c, False))
            e.update(pass_rate_before=sc0["pass_rate"], pass_rate_after=sc["pass_rate"],
                     mean_before=sc0["mean_score"], mean_after=sc["mean_score"],
                     passed=f"{sc['passed']}/{sc['total']}", fixed=fixed, regressions=regr,
                     accept_rule_met=(sc["pass_rate"] > sc0["pass_rate"] + TOLERANCE
                                      and len(regr) < len(fixed)))
        else:
            e["note"] = "config written, evaluation interrupted by the stop; no score"
        e["config_version"] = cfg.get("version") if cfg else None
        entries.append(e)
        n += 1
    # the loop builds iteration n+1 on the accepted state: a higher config version in n+1 means
    # n was ACCEPTED, the same version means n was REVERTED (n+1 restarted from the old state)
    for cur, nxt in zip(entries, entries[1:]):
        if cur["evaluated"] and cur["config_version"] and nxt["config_version"]:
            cur["loop_decision_inferred"] = ("accepted" if nxt["config_version"] > cur["config_version"]
                                             else "reverted")
    return {"run": run_dir.name, "reconstructed": True,
            "baseline": {"passed": f"{sc0['passed']}/{sc0['total']}", "pass_rate": sc0["pass_rate"],
                         "mean_score": sc0["mean_score"]},
            "iterations": entries,
            "note": ("The optimizer was stopped at the submission cutoff before it wrote "
                     "iterations.json. Comparisons are against the baseline iter_0 (each "
                     "iteration's candidate config is in iter_<n>/agent_config.json); "
                     "'accept_rule_met' applies the loop's rule post hoc. The loop's own decision "
                     "was not logged; it is inferred from the next iteration's config version where one exists "
                     "(higher = built on it = accepted). final_report.md is the pipeline's PARTIAL "
                     "report and scores the baseline iter_0.")}


def to_markdown(s: dict) -> str:
    """Readable version of `summarize` output."""
    L = [f"# Iterations (reconstructed after interruption): {s['run']}", "", f"> {s['note']}", "",
         f"Baseline iter_0: **{s['baseline']['passed']}** ({s['baseline']['pass_rate']:.0%}), "
         f"mean score {s['baseline']['mean_score']}", "",
         "| Iter | Change vs baseline | Passed | Pass rate before -> after | Mean before -> after "
         "| Fixed | Regressions | Accept rule met | Loop decision (inferred) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for e in s["iterations"]:
        ch = "<br>".join(e["config_diff_vs_baseline"]) or "-"
        if e["evaluated"]:
            L.append(f"| {e['iteration']} | {ch} | {e['passed']} | {e['pass_rate_before']:.0%} -> "
                     f"{e['pass_rate_after']:.0%} | {e['mean_before']} -> {e['mean_after']} | "
                     f"{', '.join(e['fixed']) or '-'} | {', '.join(e['regressions']) or '-'} | "
                     f"{'yes' if e['accept_rule_met'] else 'no'} | "
                     f"{e.get('loop_decision_inferred', 'not logged')} |")
        else:
            L.append(f"| {e['iteration']} | {ch} | - | {e['note']} | - | - | - | - | - |")
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--reason", default="optimizer stopped by the user at the submission cutoff")
    a = ap.parse_args(argv)
    from forgeai import db
    from forgeai.config import get_settings
    from forgeai.pipeline import write_partial_report

    s = summarize(a.run_dir)
    (a.run_dir / "iterations_partial.json").write_text(json.dumps(s, indent=2), "utf-8")
    (a.run_dir / "iterations_partial.md").write_text(to_markdown(s), "utf-8")
    conn = db.connect(get_settings().runs_dir / "forgeai.sqlite3") if hasattr(db, "connect") else None
    stages = db.get_stages(conn, a.run_dir.name) if conn is not None else []
    for st in stages:
        if st["status"] == "running":
            st["status"] = "interrupted"
    write_partial_report(a.run_dir, stages, "interrupted", a.reason)
    print(to_markdown(s))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
