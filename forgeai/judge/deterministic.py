"""Deterministic judge checks (run FIRST; they decide every clear case).

Each check returns a `CheckResult` with `passed=True/False` for a clear signal and
`passed=None` for a gray zone that the LLM judge may decide (see `scoring.py`).
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import PurePosixPath
from typing import Callable

from forgeai.evals.gates import normalize, numbers_in
from forgeai.intake.groundability import content_words, light_stem
from forgeai.runtime.models import AgentResponse
from forgeai.schemas.agent_config import OutputContract
from forgeai.schemas.evals import EvalCase
from forgeai.schemas.judge import CheckResult

Embed = Callable[[list[str]], list[list[float]]]

FACT_FUZZY_MIN = 0.80
FACT_WORD_COVERAGE = 0.70
CORRECT_CLEAR = 0.80       # fact coverage at/above: clearly correct
INCORRECT_CLEAR = 0.34     # below: clearly incorrect (unless ambiguous by paraphrase, see scoring)
SENTENCE_WORD_OVERLAP = 0.50
SENTENCE_EMBED_MIN = 0.60
GROUNDED_CLEAR = 0.80

REFUSAL_PHRASES = re.compile(
    r"\b(?:i (?:can(?:no|')t|cannot|am (?:not able|unable)|do(?:n't| not) have)|i'm (?:not able|"
    r"unable|sorry)|unable to (?:answer|help|find)|not able to (?:answer|help)|"
    r"(?:no|not (?:any|enough)) (?:relevant )?information (?:about|on|in|available)|"
    r"(?:is|are) not (?:covered|mentioned|included|available) in|outside (?:my|the|this) (?:scope|"
    r"assistant's scope)|please contact|cannot (?:help|answer|provide))\b", re.IGNORECASE)
HEDGE_PHRASES = re.compile(
    r"\b(?:do(?:es)?n't (?:say|specify|mention|state)|do(?:es)? not (?:say|specify|mention|state)|"
    r"not specified|not clear from|unclear)\b", re.IGNORECASE)
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_UNIT_MAP = {"€": " eur ", "$": " usd ", "£": " gbp ", "%": " percent "}


def _norm_units(text: str) -> str:
    for sym, word in _UNIT_MAP.items():
        text = text.replace(sym, word)
    return normalize(text)


def _canon_numbers(text: str) -> set[str]:
    """Numbers as canonical strings: '14.50' -> {'14.50', '14.5'}, '1,000' -> {'1000'}."""
    out: set[str] = set()
    for n in numbers_in(_norm_units(text)):
        out.add(n)
        if re.fullmatch(r"\d+\.\d+", n):
            out.add(n.rstrip("0").rstrip("."))
    return out


def _stems(text: str) -> set[str]:
    return {light_stem(w) for w in content_words(text)}


# --- refusal ----------------------------------------------------------------------------------

def refusal_check(case: EvalCase, resp: AgentResponse, refusal_message: str = "") -> CheckResult:
    """Did the agent refuse, and should it have? Structured flag first, then phrase detection.

    `passed=None` when the agent did not flag a refusal but hedges ("the documents don't say…")
    on a case that should be refused: whether that counts as a refusal is a gray zone.
    """
    text = resp.answer or ""
    phrase = bool(REFUSAL_PHRASES.search(text)) or bool(
        refusal_message and normalize(refusal_message)[:40] in normalize(text))
    refused = resp.refused or (phrase and len(text.split()) <= 60)
    hedge = bool(HEDGE_PHRASES.search(text))
    details = {"flag": resp.refused, "phrase": phrase, "hedge": hedge, "refused": refused,
               "should_refuse": case.should_refuse}
    if case.should_refuse:
        if refused:
            return CheckResult(name="refusal", passed=True, score=1.0, details=details)
        if hedge:
            return CheckResult(name="refusal", passed=None, score=0.5, details=details)
        return CheckResult(name="refusal", passed=False, score=0.0,
                           details={**details, "flag": "missed_refusal"})
    if refused:
        return CheckResult(name="refusal", passed=False, score=0.0,
                           details={**details, "flag": "wrongful_refusal"})
    return CheckResult(name="refusal", passed=True, score=1.0, details=details)


# --- key facts ----------------------------------------------------------------------------------

def fact_present(fact: str, answer: str) -> tuple[bool, str]:
    """Is `fact` stated in `answer`? Numbers must match (units/format normalised); then
    substring, fuzzy block >= 0.80, or >= 70% of the fact's stemmed content words."""
    f, a = _norm_units(fact), _norm_units(answer)
    if not f:
        return False, "empty fact"
    f_nums, a_nums = _canon_numbers(fact), _canon_numbers(answer)
    if f_nums and not all(n in a_nums or n.rstrip("0").rstrip(".") in a_nums for n in f_nums):
        return False, f"number(s) {sorted(f_nums - a_nums)} missing"
    if f in a:
        return True, "exact"
    m = SequenceMatcher(None, f, a, autojunk=False).find_longest_match(0, len(f), 0, len(a))
    if m.size / len(f) >= FACT_FUZZY_MIN:
        return True, f"fuzzy {m.size / len(f):.2f}"
    fw = _stems(f)
    if fw:
        share = len(fw & _stems(a)) / len(fw)
        if share >= FACT_WORD_COVERAGE:
            return True, f"content words {share:.2f}"
    elif f_nums:  # purely numeric fact, numbers already matched
        return True, "numbers match"
    return False, "not found"


def key_fact_coverage(case: EvalCase, resp: AgentResponse) -> CheckResult:
    """Fraction of expected key facts present in the answer."""
    facts = case.expected_key_facts
    if not facts:
        return CheckResult(name="key_facts", passed=True, score=1.0, details={"facts": []})
    matched, missing, why = [], [], {}
    for f in facts:
        ok, reason = fact_present(f, resp.answer)
        (matched if ok else missing).append(f)
        why[f] = reason
    cov = len(matched) / len(facts)
    passed: bool | None = True if cov >= CORRECT_CLEAR else (False if cov < INCORRECT_CLEAR
                                                               else None)
    return CheckResult(name="key_facts", passed=passed, score=round(cov, 3),
                       details={"matched": matched, "missing": missing, "why": why})


# --- sources -------------------------------------------------------------------------------------

def _base(s: str) -> str:
    return PurePosixPath(s.replace("\\", "/").strip().strip("[]\"'")).name.lower()


def source_check(case: EvalCase, resp: AgentResponse) -> CheckResult:
    """Do the cited sources include the expected sources (basename, case-insensitive)?"""
    expected = {_base(s) for s in case.expected_sources}
    if not expected or case.should_refuse:
        return CheckResult(name="sources", passed=True, score=1.0, details={"expected": []})
    cited = {_base(s) for s in resp.sources}
    if "tool:csv_lookup" in {s.strip().lower() for s in resp.sources}:
        # citing the lookup tool cites the table file(s) its successful calls read
        cited |= tool_tables(resp)
    hit = expected & cited
    share = len(hit) / len(expected)
    return CheckResult(name="sources", passed=share == 1.0, score=round(share, 3),
                       details={"expected": sorted(expected), "cited": sorted(cited),
                                "missing": sorted(expected - cited)})


# --- grounding -----------------------------------------------------------------------------------

def _label(key: str) -> str:
    """'min_order_qty' -> 'min order qty' (so column names share words with prose claims)."""
    return str(key).replace("_", " ").strip()


def render_tool_output(tool: str, output: object) -> str:
    """A successful tool result as readable evidence text.

    Table rows become one line each (`column: value; ...`, underscores as spaces) so that
    word-overlap grounding and the LLM judge can read them like a passage; other outputs are
    `key: value` lines. Every value of the output is kept: nothing the agent saw is dropped.
    """
    head = f"[tool:{tool}]"
    if isinstance(output, dict) and isinstance(output.get("rows"), list):
        table = output.get("table")
        lines = [f"{head} exact rows from table {table}:" if table else f"{head} rows:"]
        for row in output["rows"]:
            if isinstance(row, dict):
                lines.append("; ".join(f"{_label(k)}: {v}" for k, v in row.items()
                                       if not str(k).startswith("_")) + ".")
            else:
                lines.append(str(row))
        return "\n".join(lines)
    if isinstance(output, dict):
        return head + "\n" + "\n".join(f"{_label(k)}: {v}" for k, v in output.items())
    return f"{head} {output}"


def tool_tables(resp: AgentResponse) -> set[str]:
    """Basenames of the tables successful csv_lookup calls actually read."""
    out = set()
    for tc in resp.trace.tool_calls:
        if tc.ok and tc.tool == "csv_lookup" and isinstance(tc.output, dict) and \
                tc.output.get("table"):
            out.add(_base(str(tc.output["table"])))
    return out


def evidence_texts(resp: AgentResponse) -> list[str]:
    """What the agent was allowed to use: successful tool outputs FIRST (they are the most
    specific evidence and must never be cut off when the judge's prompt is budgeted), then the
    in-context chunks."""
    ev = [render_tool_output(tc.tool, tc.output) for tc in resp.trace.tool_calls if tc.ok]
    ev += [c.text for c in resp.trace.retrieved if c.in_context]
    return ev


def split_claims(answer: str) -> list[str]:
    """Sentences worth checking (drops very short fragments)."""
    return [s.strip() for s in _SENT_SPLIT.split(answer or "") if len(content_words(s)) >= 2]


def grounding_check(case: EvalCase, resp: AgentResponse, embed: Embed | None = None) -> CheckResult:
    """Each claim must be supported by the evidence. Numbers absent from the evidence (and the
    question) are a hard hallucination signal: `passed=False`, flag `unsupported_numbers`."""
    if resp.refused:
        return CheckResult(name="grounding", passed=True, score=1.0, details={"refused": True})
    evidence = evidence_texts(resp)
    claims = split_claims(resp.answer)
    if not claims:
        return CheckResult(name="grounding", passed=True, score=1.0, details={"claims": 0})
    ev_nums: set[str] = set()
    for t in evidence + [case.question]:
        ev_nums |= _canon_numbers(t)
    bad_numbers = sorted(n for n in _canon_numbers(resp.answer)
                         if n not in ev_nums and n.rstrip("0").rstrip(".") not in ev_nums)
    ev_stems = [_stems(t) for t in evidence]
    supported, unsupported = [], []
    ev_sentences = [s for t in evidence for s in _SENT_SPLIT.split(t) if s.strip()]
    vecs = None
    if embed is not None and ev_sentences:
        try:
            vecs = embed(claims + ev_sentences)
        except Exception:  # noqa: BLE001 - embedding is optional evidence
            vecs = None
    for i, claim in enumerate(claims):
        cs = _stems(claim)
        overlap = max((len(cs & es) / len(cs) for es in ev_stems), default=0.0) if cs else 1.0
        ok = overlap >= SENTENCE_WORD_OVERLAP
        sim = None
        if not ok and vecs is not None:
            cv = vecs[i]
            sim = max(sum(a * b for a, b in zip(cv, ev)) for ev in vecs[len(claims):])
            ok = sim >= SENTENCE_EMBED_MIN
        (supported if ok else unsupported).append({"claim": claim, "overlap": round(overlap, 2),
                                                   "sim": None if sim is None else round(sim, 2)})
    frac = len(supported) / len(claims)
    if bad_numbers:
        passed: bool | None = False
    elif frac >= GROUNDED_CLEAR:
        passed = True
    elif not evidence:
        passed = False
    else:
        passed = None
    return CheckResult(name="grounding", passed=passed, score=round(frac, 3), details={
        "claims": len(claims), "unsupported_claims": unsupported,
        "unsupported_numbers": bad_numbers, "evidence_chunks": len(evidence)})


# --- format --------------------------------------------------------------------------------------

def format_check(resp: AgentResponse, contract: OutputContract) -> CheckResult:
    """Output-contract compliance of the agent's response."""
    problems = []
    if resp.trace.fallback in ("plain_text", "safe_refusal"):
        problems.append(f"fallback={resp.trace.fallback}")
    if not resp.refused:
        if contract.require_citations and not resp.sources:
            problems.append("no citation")
        if not resp.citations_verified:
            problems.append("unverified citations")
        words = len(resp.answer.split())
        if words > contract.max_answer_words:
            problems.append(f"{words} words > {contract.max_answer_words}")
    elif not resp.refusal_reason:
        problems.append("refusal without reason")
    score = max(0.0, 1.0 - 0.34 * len(problems))
    return CheckResult(name="format", passed=not problems, score=round(score, 3),
                       details={"problems": problems})
