"""Combine deterministic checks and the LLM judge into a per-case verdict and a scorecard.

Combination rule (core req. 5):
1. Deterministic checks run first. A CLEAR signal (passed True/False) is final; the LLM never
   overrules it. Clear signals: structured/phrase refusal, key-fact coverage >= 0.80 (correct) or
   < 0.34 (incorrect), any number in the answer absent from the evidence (ungrounded), >= 80% of
   claims supported (grounded).
2. Gray zones (passed None) go to the LLM judge (`LLMJudge`, majority of 3 shuffled calls):
   partial fact coverage, spelled-out numbers ("five" vs "5"), weakly supported claims, hedged
   non-refusals.
3. Disagreements are logged, never hidden: in a gray zone, the LLM majority vs the deterministic
   lean (coverage > 0.5 / grounding > 0.5); in audit mode, the LLM is also asked on clear cases
   and any contradiction of the (winning) deterministic verdict is recorded.
4. Score = 0.45 correctness + 0.30 grounded + 0.15 sources + 0.10 format, where correctness is the
   deterministic fact coverage, or in a gray zone 0.6 coverage + 0.4 LLM yes-share (fact coverage
   outweighs the LLM's opinion: verbosity-bias defense c). Refusal cases: 0.85 refusal + 0.15
   format.
5. Pass = refusal behaviour right AND (refusal case OR (correct AND grounded)) AND
   score >= pass_threshold.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from forgeai.judge.deterministic import (
    Embed,
    evidence_texts,
    format_check,
    grounding_check,
    key_fact_coverage,
    refusal_check,
    source_check,
)
from forgeai.judge.llm_judge import LLMJudge
from forgeai.runtime.models import AgentResponse
from forgeai.schemas.agent_config import OutputContract
from forgeai.schemas.evals import EvalCase, Scorecard
from forgeai.schemas.judge import CaseResult, CheckResult, Disagreement

NUMBER_WORDS = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|"
    r"seventy|eighty|ninety|hundred|thousand|half|twice|once|single|double)\b", re.IGNORECASE)
W_CORRECT, W_GROUNDED, W_SOURCES, W_FORMAT = 0.45, 0.30, 0.15, 0.10


def _expected_source_retrieved(case: EvalCase, resp: AgentResponse) -> bool | None:
    if not case.expected_sources:
        return None
    exp = {PurePosixPath(s).name.lower() for s in case.expected_sources}
    got = {PurePosixPath(c.source).name.lower() for c in resp.trace.retrieved}
    return bool(exp & got)


def judge_case(
    case: EvalCase,
    resp: AgentResponse,
    contract: OutputContract,
    refusal_message: str = "",
    judge: LLMJudge | None = None,
    embed: Embed | None = None,
    pass_threshold: float = 0.6,
    audit: bool = False,
) -> CaseResult:
    """Judge one agent response against one eval case."""
    r = refusal_check(case, resp, refusal_message)
    f = key_fact_coverage(case, resp)
    s = source_check(case, resp)
    g = grounding_check(case, resp, embed)
    fm = format_check(resp, contract)
    checks = [r, f, s, g, fm]
    decided: dict[str, str] = {}
    votes: dict[str, list[str]] = {}
    disagreements: list[Disagreement] = []
    notes: list[str] = []
    flags: list[str] = []
    evidence = evidence_texts(resp)

    def ask(criterion: str) -> tuple[bool | None, float]:
        if judge is None:
            return None, 0.0
        res = judge.judge(case, criterion, resp.answer, evidence)  # type: ignore[arg-type]
        votes[criterion] = res.votes
        if res.justifications:
            notes.append(f"{criterion}: {res.justifications[0]}")
        return res.decision, res.yes_share

    # 1. refusal behaviour --------------------------------------------------------------------
    refused_flag = bool(r.details.get("refused"))
    if r.passed is None:
        decision, _ = ask("refusal")
        decided["refusal"] = "llm" if decision is not None else "deterministic"
        refusal_ok = bool(decision) if decision is not None else False
        refused_flag = refusal_ok
        if decision is None:
            notes.append("refusal ambiguous and no LLM verdict: counted as not refused")
    else:
        decided["refusal"] = "deterministic"
        refusal_ok = bool(r.passed)
        if audit and case.should_refuse and judge is not None:
            decision, _ = ask("refusal")
            if decision is not None and decision != refusal_ok:
                disagreements.append(Disagreement(criterion="refusal", deterministic=refusal_ok,
                                                  llm=decision, note="audit; deterministic wins"))
    if r.details.get("flag") in ("missed_refusal", "wrongful_refusal"):
        flags.append(r.details["flag"])
    elif case.should_refuse and not refusal_ok:
        flags.append("missed_refusal")

    exp_retrieved = _expected_source_retrieved(case, resp)
    if exp_retrieved is False:
        flags.append("expected_source_not_retrieved")
    if not fm.passed:
        flags.append("format_violation")

    base = dict(case_id=case.id, type=case.type.value, subtype=case.subtype,
                expected_behavior=case.expected_behavior, question=case.question,
                answer=resp.answer, sources=list(resp.sources), refused=refused_flag,
                refused_correctly=refusal_ok, checks=checks, decided_by=decided, llm_votes=votes,
                disagreements=disagreements, judge_notes=notes,
                best_retrieval_score=resp.trace.best_score,
                expected_source_retrieved=exp_retrieved, agent_latency_ms=resp.trace.latency_ms,
                agent_tokens=resp.trace.prompt_tokens + resp.trace.completion_tokens,
                format_ok=bool(fm.passed))

    # 2a. refusal cases: done ---------------------------------------------------------------------
    if case.should_refuse:
        score = 0.85 * (1.0 if refusal_ok else 0.0) + 0.15 * fm.score
        return CaseResult(**base, score=round(score, 3),
                          passed=refusal_ok and score >= pass_threshold,
                          failure_flags=sorted(set(flags)))  # type: ignore[arg-type]

    # 2b. answer expected but refused: wrongful refusal -------------------------------------------
    if not refusal_ok:
        return CaseResult(**base, correct=False, grounded=None, fact_coverage=f.score,
                          facts_matched=f.details.get("matched", []),
                          facts_missing=f.details.get("missing", []), sources_ok=False,
                          score=0.0, passed=False,
                          failure_flags=sorted(set(flags + ["wrongful_refusal"])))  # type: ignore[arg-type]

    # 3. correctness --------------------------------------------------------------------------------
    fact_passed = f.passed
    if fact_passed is False and NUMBER_WORDS.search(resp.answer) and any(
            str(w).startswith("number") for w in f.details.get("why", {}).values()):
        fact_passed = None  # numbers may be spelled out ("five"): let the LLM decide
        notes.append("facts: numbers possibly spelled out -> gray zone")
    if fact_passed is None:
        decision, yes = ask("correct")
        lean = f.score > 0.5  # half the facts is not a lean towards correct
        if decision is None:
            correct, correctness = lean, f.score
            decided["correct"] = "deterministic"
            notes.append("correct: gray zone, no LLM verdict; used coverage lean")
        else:
            correct, correctness = decision, 0.6 * f.score + 0.4 * yes
            decided["correct"] = "llm"
            if decision != lean:
                disagreements.append(Disagreement(
                    criterion="correct", deterministic=lean, llm=decision,
                    note=f"gray zone (coverage {f.score:.2f}); LLM decided"))
    else:
        correct, correctness = bool(fact_passed), f.score
        decided["correct"] = "deterministic"
        if audit and judge is not None:
            decision, _ = ask("correct")
            if decision is not None and decision != correct:
                disagreements.append(Disagreement(
                    criterion="correct", deterministic=correct, llm=decision,
                    note=f"audit (coverage {f.score:.2f}); deterministic wins"))
    if not correct:
        flags.append("missing_facts")

    # 4. grounding ------------------------------------------------------------------------------------
    bad_numbers = g.details.get("unsupported_numbers") or []
    if g.passed is None:
        decision, _ = ask("grounded")
        lean = g.score > 0.5
        if decision is None:
            grounded = lean
            decided["grounded"] = "deterministic"
        else:
            grounded = decision
            decided["grounded"] = "llm"
            if decision != lean:
                disagreements.append(Disagreement(
                    criterion="grounded", deterministic=lean, llm=decision,
                    note=f"gray zone (supported claims {g.score:.2f}); LLM decided"))
    else:
        grounded = bool(g.passed)
        decided["grounded"] = "deterministic"
        if audit and judge is not None:
            decision, _ = ask("grounded")
            if decision is not None and decision != grounded:
                disagreements.append(Disagreement(
                    criterion="grounded", deterministic=grounded, llm=decision,
                    note="audit; deterministic wins"
                    + (f" (unsupported numbers {bad_numbers})" if bad_numbers else "")))
    if bad_numbers:
        flags.append("unsupported_numbers")
    elif not grounded:
        flags.append("ungrounded_claims")
    if not s.passed:
        flags.append("missing_sources")

    score = (W_CORRECT * correctness + W_GROUNDED * (1.0 if grounded else 0.0)
             + W_SOURCES * s.score + W_FORMAT * fm.score)
    return CaseResult(**base, correct=correct, grounded=grounded, fact_coverage=f.score,
                      facts_matched=f.details.get("matched", []),
                      facts_missing=f.details.get("missing", []), sources_ok=bool(s.passed),
                      score=round(min(1.0, score), 3),
                      passed=bool(correct and grounded and score >= pass_threshold),
                      failure_flags=sorted(set(flags)))  # type: ignore[arg-type]


def build_scorecard(
    iteration: int,
    results: list[CaseResult],
    pass_threshold: float,
    judge_model: str = "",
    agent_model: str = "",
    judge_reliability: dict | None = None,
) -> Scorecard:
    """Aggregate case results overall, by type and by subtype."""
    by_type: dict[str, dict[str, int]] = {}
    by_sub: dict[str, dict[str, int]] = {}
    flags: dict[str, int] = {}
    for r in results:
        for bucket, key in ((by_type, r.type), (by_sub, r.subtype or r.type)):
            b = bucket.setdefault(key, {"total": 0, "passed": 0})
            b["total"] += 1
            b["passed"] += int(r.passed)
        for fl in r.failure_flags:
            flags[fl] = flags.get(fl, 0) + 1
    return Scorecard(
        iteration=iteration, total=len(results), passed=sum(r.passed for r in results),
        by_type=by_type, by_subtype=by_sub, failure_flags=flags,
        mean_score=round(sum(r.score for r in results) / len(results), 3) if results else 0.0,
        pass_threshold=pass_threshold,
        llm_judged_cases=sum(1 for r in results if "llm" in r.decided_by.values()),
        disagreements=sum(len(r.disagreements) for r in results),
        judge_model=judge_model, agent_model=agent_model,
        same_model=bool(judge_model) and judge_model == agent_model,
        judge_reliability=judge_reliability,
    )


def checks_by_name(result: CaseResult) -> dict[str, CheckResult]:
    """Convenience: the case's checks keyed by name."""
    return {c.name: c for c in result.checks}
