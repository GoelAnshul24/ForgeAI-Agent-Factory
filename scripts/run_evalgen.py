"""Generate the eval set for a run folder (after run_intake.py and run_generate.py).

Example (PowerShell):
    .venv\\Scripts\\python scripts/run_evalgen.py runs/<run_id> [--target 24] [--seed 7]

Writes evals.json, evals.md and eval_generation_log.json into the run folder. A shortfall
(fewer cases than the target survived the quality gates) is reported, never padded.
Exit codes: 0 ok (even with a shortfall), 1 missing inputs / LLM unreachable.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.evals import run_evalgen  # noqa: E402
from forgeai.llm import LLMError, get_llm  # noqa: E402
from forgeai.runtime import AgentLoadError  # noqa: E402


def main() -> int:
    """Run eval generation and print a summary."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("run_dir", type=Path)
    p.add_argument("--target", type=int, default=24, help="Number of cases to aim for (>= 20)")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    if args.target < 20:
        print("Note: the assignment requires at least 20 cases; generating fewer on request.")
    llm = get_llm()
    if not llm.ping():
        print("LLM not reachable. Run scripts/check_setup.py first.")
        return 1
    try:
        out = run_evalgen(args.run_dir, target=args.target, seed=args.seed, llm=llm)
    except (FileNotFoundError, AgentLoadError, LLMError) as exc:
        print(f"Eval generation failed: {exc}")
        return 1
    es, log = out.evalset, out.log
    print(f"Generated {len(es.cases)} cases (target {es.target}) in {es.rounds} round(s)")
    for t, n in es.target_by_type.items():
        print(f"  {t:<13} {es.counts_by_type.get(t, 0):>3} / {n}")
    print("  subtypes: " + ", ".join(f"{k}={v}" for k, v in es.counts_by_subtype.items()))
    reasons = Counter(d.reason for d in log.dropped)
    print(f"Drafted {log.drafted}, dropped {len(log.dropped)}: "
          + (", ".join(f"{r}={n}" for r, n in reasons.most_common()) or "none"))
    for n in log.notes:
        print(f"  note: {n}")
    if es.shortfall or not es.meets_minimum:
        print("\n" + "!" * 70)
        print(f"!! SHORTFALL: {es.shortfall or {}}; minimum of 20 "
              f"{'met' if es.meets_minimum else 'NOT met'}. Not padded.")
        print("!" * 70)
    print("\nArtifacts:")
    for name, path in out.artifacts.items():
        print(f"  {name:<9} {path}")
    print(f"LLM usage: {llm.usage.summary()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
