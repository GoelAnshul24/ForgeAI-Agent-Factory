"""Generate the agent config for an intake run folder.

Example (PowerShell):
    .venv\\Scripts\\python scripts/run_generate.py runs/<run_id>
    .venv\\Scripts\\python scripts/run_generate.py runs/<run_id> --no-index

Writes agent_config.json, agent_config.md and generation_log.json into the run folder and
(unless --no-index) builds the agent's Chroma collection with the chosen chunking.
Exit codes: 0 ok, 1 validation failed or missing inputs.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.generator import GenerationError, run_generate  # noqa: E402
from forgeai.llm import LLMError, get_llm  # noqa: E402


def main() -> int:
    """Run generation and print tool decisions, validation and artifact paths."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("run_dir", type=Path, help="Run folder containing requirements.json")
    p.add_argument("--no-index", action="store_true", help="Do not build the agent's index")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    llm = get_llm()
    if not llm.ping():
        print("LLM not reachable. Run scripts/check_setup.py first.")
        return 1
    try:
        out = run_generate(args.run_dir, llm=llm, index=not args.no_index)
    except FileNotFoundError as exc:
        print(exc)
        return 1
    except GenerationError as exc:
        print("Generated config FAILED validation:")
        for e in exc.report.errors:
            print(f"  - {e}")
        return 1
    except LLMError as exc:
        print(f"LLM error: {exc}")
        return 1

    cfg = out.result.config
    print(f"Agent: {cfg.name}\n  {cfg.description}")
    print(f"\nTools attached: {cfg.tools or 'none'}")
    for d in cfg.design_notes.tool_decisions:
        mark = "+" if d.attached else "-"
        print(f"  {mark} {d.tool:<13} {d.reason}")
    print(f"\nChunking: {cfg.chunking.strategy}/{cfg.chunking.chunk_size}/{cfg.chunking.chunk_overlap}"
          f"  Retrieval: top_k={cfg.retrieval.top_k} floor={cfg.retrieval.similarity_threshold}"
          f"  refuse below {cfg.refusal_policy.min_top_score}")
    print(f"Refuse topics: {cfg.refusal_policy.refuse_topics or 'none'}")
    print(f"Persona source: {out.result.persona_source}")
    v = out.result.validation
    print(f"\nValidation: {'PASSED' if v.ok else 'FAILED'}")
    for w in v.warnings + out.result.warnings:
        print(f"  warning: {w}")
    if out.indexed_chunks is not None:
        print(f"Indexed {out.indexed_chunks} chunks into {cfg.knowledge.collection_name}")
    print("\nArtifacts:")
    for name, path in out.artifacts.items():
        print(f"  {name:<10} {path}")
    print(f"LLM usage: {llm.usage.summary()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
