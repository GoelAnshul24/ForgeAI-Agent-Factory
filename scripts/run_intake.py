"""Run the intake stage (interviewer + groundability guard) on a brief and a document folder.

Examples (PowerShell):
    # unattended (what the review uses)
    .venv\\Scripts\\python scripts/run_intake.py tests/fixtures/docs --brief-file tests/fixtures/intake/brief_gap.txt --auto
    # pre-written answers
    .venv\\Scripts\\python scripts/run_intake.py <folder> --brief "..." --answers-file answers.json
    # interactive dialogue (default when stdin is a terminal)
    .venv\\Scripts\\python scripts/run_intake.py <folder> --brief "..."

Exit codes: 0 ok, 3 blocked by the groundability guard (policy=block), 1 error.
Artifacts are written to runs/<run_id>/.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.intake import IntakeError, run_intake  # noqa: E402
from forgeai.llm import LLMError, get_llm  # noqa: E402
from forgeai.schemas.requirements import GroundabilityStatus  # noqa: E402


def _parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("folder", type=Path, help="Document folder")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--brief", help="Brief text")
    g.add_argument("--brief-file", type=Path, help="File containing the brief")
    m = p.add_mutually_exclusive_group()
    m.add_argument("--auto", action="store_true",
                   help="Unattended: the LLM proposes answers, recorded as assumptions")
    m.add_argument("--answers-file", type=Path, help="JSON answers (list, or {number: answer})")
    p.add_argument("--policy", choices=["block", "downgrade_to_refuse", "warn"], default=None,
                   help="Groundability policy (default from settings: downgrade_to_refuse)")
    p.add_argument("--run-id", default=None, help="Run id (default: generated)")
    p.add_argument("--no-doc-summaries", action="store_true",
                   help="Skip per-file LLM summaries in the inventory (faster)")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args()


def main() -> int:
    """Run intake and print a summary with loud groundability warnings."""
    args = _parse()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    brief = args.brief if args.brief is not None else args.brief_file.read_text(encoding="utf-8")
    mode = "auto" if args.auto else "answers_file" if args.answers_file else "interactive"
    if mode == "interactive" and not sys.stdin.isatty():
        print("stdin is not a terminal: switching to --auto (answers recorded as assumptions).")
        mode = "auto"

    llm = get_llm()
    if not llm.ping():
        print("LLM not reachable. Run scripts/check_setup.py first.")
        return 1
    if mode == "interactive":
        print("Answer each question (press Enter to accept an assumed default).")

    try:
        out = run_intake(brief, args.folder, mode=mode, answers_file=args.answers_file,
                         policy=args.policy, run_id=args.run_id, llm=llm,
                         summarize_docs=not args.no_doc_summaries)
    except (IntakeError, LLMError) as exc:
        print(f"Intake failed: {exc}")
        return 1

    req, rep = out.requirements, out.report
    print(f"\nRun {out.run_id}  ->  {out.run_dir}")
    print(f"\nClarifying questions ({len(req.clarifying_qa)}):")
    for i, qa in enumerate(req.clarifying_qa, 1):
        print(f"  Q{i} [{qa.purpose}] {qa.question}\n      A ({qa.source}): {qa.answer}")
    print(f"\nScope: {req.scope}\nAudience: {req.audience}\nTone: {req.tone}")
    print("Must answer: " + ("; ".join(req.must_answer_topics) or "(none)"))
    print("Must refuse: " + ("; ".join(req.must_refuse_topics) or "(none)"))
    print(f"\nGroundability ({rep.policy}): {rep.counts()}")
    for t in rep.topics:
        llm_v = t.llm_verdict.value if t.llm_verdict else "-"
        print(f"  {t.verdict.value:<11} max={t.max_score:.2f} retrieval={t.deterministic_verdict.value:<11}"
              f" llm={llm_v:<11} {t.topic}")
    bad = rep.by_verdict(GroundabilityStatus.UNSUPPORTED)
    if bad or rep.warnings:
        print("\n" + "!" * 78)
        for w in out.warnings:
            print(f"!! {w}")
        for t in bad:
            print(f"!! UNSUPPORTED: '{t.topic}' -> {t.action}")
        print("!" * 78)
    print("\nArtifacts:")
    for name, path in out.artifacts.items():
        print(f"  {name:<16} {path}")
    print(f"LLM usage: {llm.usage.summary()}")
    if out.blocked:
        print("\nBLOCKED: resolve the unsupported topics (or change policy) before generation.")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
