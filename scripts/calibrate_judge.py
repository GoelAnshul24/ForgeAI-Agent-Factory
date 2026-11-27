r"""Measure the judge on labelled known-good / known-bad answers.

Example (PowerShell):
    .venv\Scripts\python scripts/calibrate_judge.py            # deterministic + LLM judge
    .venv\Scripts\python scripts/calibrate_judge.py --no-llm   # deterministic checks only

Writes runs/judge_calibration.json and .md; run_eval quotes it as the judge's reliability.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.config import get_settings  # noqa: E402
from forgeai.judge.calibration import calibration_markdown, run_calibration  # noqa: E402
from forgeai.judge.llm_judge import LLMJudge, get_judge_llm  # noqa: E402


def main() -> int:
    """Run calibration and save the result."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--no-llm", action="store_true", help="Deterministic checks only")
    args = p.parse_args()
    s = get_settings()
    judge = None
    if not args.no_llm:
        jllm = get_judge_llm()
        if not jllm.ping():
            print("Judge LLM not reachable; use --no-llm or start Ollama.")
            return 1
        judge = LLMJudge(jllm)
    from forgeai.docproc.indexer import get_embedder

    result = run_calibration(judge, embed=get_embedder().embed,
                             pass_threshold=s.judge_pass_threshold)
    s.runs_dir.mkdir(parents=True, exist_ok=True)
    (s.runs_dir / "judge_calibration.json").write_text(json.dumps(result, indent=2), "utf-8")
    md = calibration_markdown(result)
    (s.runs_dir / "judge_calibration.md").write_text(md + "\n", "utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
