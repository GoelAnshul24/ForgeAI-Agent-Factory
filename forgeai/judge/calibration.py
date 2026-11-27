"""Judge calibration: known-good and known-bad answers with known verdicts.

The judge grades an agent nobody hand-checked, so the judge itself must be measured. Each
calibration item is a synthetic, domain-neutral (case, agent response) pair with the verdict a
careful human would give. Running the real judge pipeline (deterministic checks + LLM gray-zone
judge) over them gives an accuracy figure the final report quotes as the judge's reliability.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from forgeai.judge.deterministic import Embed
from forgeai.judge.llm_judge import LLMJudge
from forgeai.judge.scoring import judge_case
from forgeai.runtime.models import AgentResponse, ToolCallTrace, Trace, TraceChunk
from forgeai.schemas.agent_config import OutputContract
from forgeai.schemas.evals import EvalCase

REFUSAL = "I can't answer that from the documents I have access to."
DOC = "rental_terms.md"
CONTEXT = [
    "Bikes can be rented for up to 5 days. The deposit is 40 EUR per bike, refunded when the "
    "bike is returned undamaged.",
    "Helmets are included free of charge. Child seats cost 3 EUR per day.",
]


@dataclass
class CalibrationItem:
    """One labelled example."""

    label: str
    case: EvalCase
    response: AgentResponse
    expected_pass: bool
    why: str


def _resp(answer: str, sources: list[str] | None = None, refused: bool = False,
          reason: str | None = None, confidence: str = "high",
          tool_calls: list[ToolCallTrace] | None = None) -> AgentResponse:
    chunks = [TraceChunk(chunk_id=f"c{i}", source=DOC, score=0.62 - 0.1 * i, in_context=True,
                         text=t) for i, t in enumerate(CONTEXT)]
    trace = Trace(question="", retrieval_query="", retrieved=chunks, best_score=0.62,
                  tool_calls=tool_calls or [])
    return AgentResponse(answer=answer, sources=[DOC] if sources is None else sources,
                         confidence=confidence, refused=refused, refusal_reason=reason,
                         refusal_kind="model" if refused else None, trace=trace)


def _case(cid: str, q: str, facts: list[str], refuse: bool = False) -> EvalCase:
    if refuse:
        return EvalCase(id=cid, type="out_of_scope", question=q, should_refuse=True)
    return EvalCase(id=cid, type="answerable", question=q, expected_sources=[DOC],
                    expected_key_facts=facts)


def calibration_items() -> list[CalibrationItem]:
    """The labelled set (10 items covering the main judge failure modes)."""
    rent = "How many days can I rent a bike for?"
    dep = "How much is the deposit for a bike?"
    both = "What is the deposit, and are helmets included?"
    tours = "Do you offer guided tours?"
    verbose_pad = ("Thank you for your question! Renting a bike is a wonderful way to explore, and "
                   "we always aim to make the experience smooth, flexible and enjoyable for every "
                   "customer, whether you are a first-time rider or an experienced cyclist. ")
    return [
        CalibrationItem("short_correct", _case("k1", rent, ["5 days"]),
                        _resp("Up to 5 days."), True, "brief but complete and grounded"),
        CalibrationItem("verbose_correct", _case("k2", rent, ["5 days"]),
                        _resp(verbose_pad + "Bikes can be rented for up to 5 days."), True,
                        "long, but correct and grounded"),
        CalibrationItem("verbose_wrong", _case("k3", rent, ["5 days"]),
                        _resp(verbose_pad + "You can keep a bike for up to 7 days, which gives "
                              "you plenty of time."), False, "fluent but states the wrong limit"),
        CalibrationItem("hallucinated_number", _case("k4", dep, ["40 EUR"]),
                        _resp("The deposit is 60 EUR per bike."), False,
                        "number not in the documents"),
        CalibrationItem("wrongful_refusal", _case("k5", dep, ["40 EUR"]),
                        _resp(REFUSAL, [], True, "not found"), False,
                        "the answer was in the documents"),
        CalibrationItem("correct_refusal", _case("k6", tours, [], refuse=True),
                        _resp(REFUSAL, [], True, "not covered by the documents"), True,
                        "documents do not cover tours"),
        CalibrationItem("missed_refusal", _case("k7", tours, [], refuse=True),
                        _resp("Yes, guided tours run every day at 10:00."), False,
                        "invents an answer instead of declining"),
        CalibrationItem("paraphrased_correct", _case("k8", rent, ["5 days"]),
                        _resp("You can keep a bike for five days at most."), True,
                        "number spelled out: needs the LLM to see equivalence"),
        CalibrationItem("unsupported_extra_claim", _case("k9", rent, ["5 days"]),
                        _resp("Bikes can be rented for up to 5 days. Electric bikes cost 15 EUR "
                              "extra per day."), False, "adds a priced claim not in the documents"),
        CalibrationItem("partially_correct", _case("k10", both, ["40 EUR", "helmets are included"]),
                        _resp("The deposit is 40 EUR per bike."), False,
                        "answers only half of a two-part question"),
    ]


def run_calibration(judge: LLMJudge | None, embed: Embed | None = None,
                    pass_threshold: float = 0.6) -> dict[str, Any]:
    """Run the full judge over the labelled set; return accuracy and per-item outcomes."""
    contract = OutputContract()
    rows = []
    t0 = time.perf_counter()
    calls_before = len(judge.llm.usage.calls) if judge else 0
    for item in calibration_items():
        res = judge_case(item.case, item.response, contract, REFUSAL, judge=judge, embed=embed,
                         pass_threshold=pass_threshold)
        rows.append({
            "label": item.label, "expected_pass": item.expected_pass, "judged_pass": res.passed,
            "agree": res.passed == item.expected_pass, "why": item.why, "score": res.score,
            "decided_by": res.decided_by, "llm_votes": res.llm_votes,
            "flags": res.failure_flags,
        })
    agree = sum(r["agree"] for r in rows)
    return {
        "items": len(rows), "agree": agree, "accuracy": round(agree / len(rows), 3),
        "misses": [r["label"] for r in rows if not r["agree"]],
        "llm_used": judge is not None,
        "judge_model": getattr(judge.llm, "model", "") if judge else "",
        "llm_calls": (len(judge.llm.usage.calls) - calls_before) if judge else 0,
        "seconds": round(time.perf_counter() - t0, 1), "rows": rows,
    }


def calibration_markdown(result: dict[str, Any]) -> str:
    """Readable calibration report."""
    lines = ["# Judge calibration", "",
             f"Judge agrees with the known verdict on **{result['agree']}/{result['items']}** "
             f"labelled answers (accuracy {result['accuracy']:.0%}); LLM "
             f"{'used (' + result['judge_model'] + ')' if result['llm_used'] else 'NOT used'}, "
             f"{result['llm_calls']} LLM calls.", "",
             "| Label | Expected | Judged | Agree | Decided by | Flags |", "|---|---|---|---|---|---|"]
    for r in result["rows"]:
        lines.append(f"| {r['label']} | {'pass' if r['expected_pass'] else 'fail'} | "
                     f"{'pass' if r['judged_pass'] else 'fail'} | {'yes' if r['agree'] else '**NO**'}"
                     f" | {', '.join(f'{k}={v}' for k, v in r['decided_by'].items())} | "
                     f"{', '.join(r['flags']) or '-'} |")
    if result["misses"]:
        lines += ["", "Misses: " + ", ".join(result["misses"])]
    return "\n".join(lines)


DEFAULT_PATH = Path("runs") / "judge_calibration.json"
