r"""Run the critic-optimizer loop and write the final report.

Example (PowerShell):
    .venv\Scripts\python scripts/run_optimize.py runs/<run_id> [--target 0.85] [--fresh-baseline]

Needs agent_config.json + evals.json in the run folder (iter_0 is reused if present).
Writes iter_<n>/, iterations.json, iterations.md, final_agent_config.json, final_report.md.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.llm import LLMError, get_llm  # noqa: E402
from forgeai.optimizer import run_optimization  # noqa: E402
from forgeai.reporting import write_report  # noqa: E402


def main() -> int:
    """Run the loop, print the iteration log, write the report."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("run_dir", type=Path)
    p.add_argument("--target", type=float, default=0.85)
    p.add_argument("--max-iterations", type=int, default=3)
    p.add_argument("--fresh-baseline", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    llm = get_llm()
    if not llm.ping():
        print("LLM not reachable. Run scripts/check_setup.py first.")
        return 1
    try:
        out = run_optimization(a.run_dir, max_iterations=a.max_iterations, target=a.target,
                               llm=llm, fresh_baseline=a.fresh_baseline)
    except (FileNotFoundError, LLMError) as exc:
        print(f"Optimization failed: {exc}")
        return 1
    print(out.artifacts["iterations_md"].read_text("utf-8"))
    report = write_report(a.run_dir)
    print(f"\nFinal report: {report}")
    print(f"LLM usage: {llm.usage.summary()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
