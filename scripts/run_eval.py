r"""Run a generated agent over its eval set and judge it.

Example (PowerShell):
    .venv\Scripts\python scripts/run_eval.py runs/<run_id> [--iteration 0] [--limit 5] [--audit]

Writes runs/<run_id>/iter_<n>/results.json, scorecard.json, scorecard.md.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.judge.runner import run_eval, scorecard_markdown  # noqa: E402
from forgeai.llm import LLMError, get_llm  # noqa: E402
from forgeai.runtime import AgentLoadError  # noqa: E402


def main() -> int:
    """Run the eval and print the scorecard."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("run_dir", type=Path)
    p.add_argument("--iteration", type=int, default=0)
    p.add_argument("--limit", type=int, default=None, help="Only the first N cases")
    p.add_argument("--audit", action="store_true",
                   help="Also ask the LLM on clear cases and log disagreements (more LLM calls)")
    p.add_argument("--no-llm-judge", action="store_true", help="Deterministic checks only")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    llm = get_llm()
    if not llm.ping():
        print("LLM not reachable. Run scripts/check_setup.py first.")
        return 1
    try:
        out = run_eval(args.run_dir, iteration=args.iteration, llm=llm, audit=args.audit,
                       limit=args.limit, use_llm_judge=not args.no_llm_judge)
    except (FileNotFoundError, AgentLoadError, LLMError) as exc:
        print(f"Eval failed: {exc}")
        return 1
    print(scorecard_markdown(out.scorecard, out.results))
    print("\nArtifacts:")
    for name, path in out.artifacts.items():
        print(f"  {name:<13} {path}")
    print(f"LLM usage (agent + judge): {llm.usage.summary()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
