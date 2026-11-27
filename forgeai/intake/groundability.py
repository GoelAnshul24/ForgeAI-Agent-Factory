"""Groundability guard (core req. 2): can the documents support each requested topic?

For each must-answer topic:
  1. Deterministic signal: retrieve evidence, compare the best cosine similarity and the
     number of supporting chunks against thresholds -> supported / partial / unsupported.
  2. LLM check: "does this evidence actually answer questions on this topic?" Skipped when
     the deterministic verdict is already `unsupported` (the LLM can only downgrade).
  3. Final verdict = the more conservative of the two.

Then a policy is applied to the requirements:
  - ``downgrade_to_refuse`` (default): unsupported topics move to must_refuse_topics with a
    reason; partial topics stay, flagged.
  - ``block``: requirements are only flagged and the report is marked `blocked`, so the
    pipeline stops before generating an agent.
  - ``warn``: topics stay where they are, only flagged (an explicit, logged risk).
In every policy, non-supported topics are recorded in `Requirements.groundability_flags`.
"""

from __future__ import annotations

import logging
import re
from difflib import SequenceMatcher
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from forgeai.config import get_settings
from forgeai.docproc.models import RetrievedChunk
from forgeai.llm.base import LLMClient, LLMError
from forgeai.prompts import load_prompt, prompt_id
from forgeai.schemas.groundability import (
    EvidenceSnippet,
    GroundabilityPolicy,
    GroundabilityReport,
    GroundabilityThresholds,
    TopicVerdict,
    most_conservative,
)
from forgeai.schemas.requirements import GroundabilityFlag, GroundabilityStatus, Requirements

logger = logging.getLogger(__name__)

Retriever = Callable[[str, int], list[RetrievedChunk]]
_SNIPPET_CHARS = 500
S = GroundabilityStatus


class GroundabilityCheck(BaseModel):
    """LLM output for `groundability_check`. The quote is verified against the evidence."""

    model_config = ConfigDict(extra="forbid")

    quote: str = Field(default="", max_length=1000)
    example_question: str = Field(default="", max_length=300)
    verdict: Literal["supported", "partial", "unsupported"]
    reason: str = Field(default="", max_length=500)


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def quote_in_evidence(quote: str, snippets: list[EvidenceSnippet], min_ratio: float = 0.85) -> bool:
    """True if `quote` (ignoring case/punctuation) appears in, or nearly matches part of, the
    evidence. Guards against the LLM claiming support with an invented quote."""
    q = _squash(quote)
    if len(q) < 8:
        return False
    for s in snippets:
        text = _squash(s.text)
        if q in text:
            return True
        m = SequenceMatcher(None, q, text, autojunk=False).find_longest_match(0, len(q), 0, len(text))
        if m.size / len(q) >= min_ratio:
            return True
    return False


def default_thresholds() -> GroundabilityThresholds:
    """Thresholds from settings."""
    s = get_settings()
    return GroundabilityThresholds(supported_min_score=s.groundability_supported_min,
                                   partial_min_score=s.groundability_partial_min,
                                   top_k=s.groundability_top_k)


_GENERIC_WORDS = frozenset("""
a an the and or of for to in on at by with about from into is are be can how what which when
where who whether any all their our your its this that these those vs per via
rules rule policy policies information info details detail general questions question overview
guidelines guideline guidance process processes procedure procedures requirements requirement
options faq faqs topics topic things matters issues related etc
""".split())
_SUFFIXES = ("ings", "ing", "ied", "ies", "es", "ed", "s")


def light_stem(word: str) -> str:
    """Crude, deterministic stemmer: strip a common suffix, keep at most 6 chars."""
    w = word.lower()
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)] + ("y" if suf in ("ies", "ied") else "")
            break
    return w[:6]


def content_words(text: str) -> list[str]:
    """Lower-cased words of `text` minus generic/filler words and very short tokens."""
    return [w for w in re.findall(r"[a-z0-9]+", text.lower())
            if w not in _GENERIC_WORDS and len(w) > 2]


def lexical_coverage(topic: str, evidence_texts: list[str]) -> tuple[float, list[str]]:
    """Share of the topic's content words that occur (stemmed) in the evidence.

    Embedding similarity cannot tell "excursion rules" (covered) from "excursion ticket
    prices" (not covered) when both retrieve the same chunk; the missing distinctive words
    ("ticket", "prices") can. Returns `(coverage, missing_words)`; a topic with no content
    words has coverage 1.0.
    """
    words = list(dict.fromkeys(content_words(topic)))
    if not words:
        return 1.0, []
    stems = {light_stem(w) for t in evidence_texts for w in content_words(t)}
    missing = [w for w in words if light_stem(w) not in stems]
    return round(1 - len(missing) / len(words), 3), missing


def deterministic_verdict(
    hits: list[RetrievedChunk], th: GroundabilityThresholds, topic: str | None = None
) -> tuple[GroundabilityStatus, float, int]:
    """Verdict from retrieval scores and (if `topic` given) lexical coverage of the evidence.

    Returns `(verdict, max_score, supporting_chunks)`.
    """
    max_score = max((h.score for h in hits), default=0.0)
    supporting = sum(1 for h in hits if h.score >= th.partial_min_score)
    coverage = 1.0
    if topic is not None:
        coverage, _ = lexical_coverage(topic, _evidence_texts(hits, th))
    if (max_score >= th.supported_min_score and supporting >= th.min_supporting_chunks
            and coverage >= th.supported_min_coverage):
        return S.SUPPORTED, max_score, supporting
    if max_score >= th.partial_min_score and coverage >= th.partial_min_coverage:
        return S.PARTIAL, max_score, supporting
    return S.UNSUPPORTED, max_score, supporting


def _evidence_texts(hits: list[RetrievedChunk], th: GroundabilityThresholds) -> list[str]:
    """Texts used for lexical coverage: chunks above the partial threshold (or the best one)."""
    good = [h for h in hits if h.score >= th.partial_min_score]
    chosen = good or sorted(hits, key=lambda h: h.score, reverse=True)[:1]
    return [h.chunk.text for h in chosen]


def _evidence_text(snippets: list[EvidenceSnippet]) -> str:
    if not snippets:
        return "(no excerpts were found)"
    parts = []
    for i, e in enumerate(snippets, 1):
        loc = f", page {e.page}" if e.page else ""
        parts.append(f"[Excerpt {i} | {e.source}{loc}]\n{e.text}")
    return "\n\n".join(parts)


def llm_check(
    llm: LLMClient, topic: str, scope: str, snippets: list[EvidenceSnippet]
) -> GroundabilityCheck:
    """Ask the LLM whether the evidence answers questions on `topic`."""
    prompt = load_prompt("groundability_check", topic=topic, scope=scope,
                         evidence=_evidence_text(snippets))
    return llm.generate_json(prompt, GroundabilityCheck, temperature=0.0)


def assess_topic(
    topic: str,
    scope: str,
    retriever: Retriever,
    llm: LLMClient | None,
    th: GroundabilityThresholds,
) -> TopicVerdict:
    """Combine the deterministic and LLM signals for one topic."""
    hits = retriever(topic, th.top_k)
    det, max_score, supporting = deterministic_verdict(hits, th, topic)
    coverage, missing = lexical_coverage(topic, _evidence_texts(hits, th))
    snippets = [
        EvidenceSnippet(source=h.chunk.source, page=h.chunk.page, section=h.chunk.section,
                        score=round(h.score, 4), text=" ".join(h.chunk.text.split())[:_SNIPPET_CHARS])
        for h in hits
    ]
    llm_verdict: GroundabilityStatus | None = None
    reason = ""
    if det == S.UNSUPPORTED:
        reason = ("LLM check skipped: retrieval evidence below threshold"
                  if max_score < th.partial_min_score or coverage >= th.partial_min_coverage
                  else f"LLM check skipped: key topic terms absent from evidence: {', '.join(missing)}")
    elif llm is None:
        reason = "LLM check disabled"
    else:
        shown = [s for s in snippets if s.score >= th.partial_min_score]
        try:
            check = llm_check(llm, topic, scope, shown)
            llm_verdict, reason = S(check.verdict), check.reason
            if llm_verdict != S.UNSUPPORTED and not quote_in_evidence(check.quote, shown):
                # claimed support without a verifiable quote: do not trust the upgrade
                llm_verdict = S.UNSUPPORTED if not check.quote.strip() else S.PARTIAL
                reason = (f"{reason} [quote not found in evidence; LLM verdict "
                          f"'{check.verdict}' downgraded to '{llm_verdict.value}']").strip()
            elif check.quote and llm_verdict != S.UNSUPPORTED:
                reason = f'{reason} Quote: "{check.quote[:200]}"'.strip()
        except LLMError as exc:
            logger.warning("Groundability LLM check failed for %r: %s", topic, exc)
            reason = f"LLM check failed ({type(exc).__name__}); deterministic verdict used"
    final = most_conservative(det, llm_verdict)
    return TopicVerdict(
        topic=topic, verdict=final, deterministic_verdict=det, llm_verdict=llm_verdict,
        llm_reason=reason, disagreement=llm_verdict is not None and llm_verdict != det,
        max_score=round(max_score, 4), supporting_chunks=supporting, evidence=snippets,
        lexical_coverage=coverage, missing_terms=missing,
    )


def apply_policy(
    req: Requirements, report: GroundabilityReport
) -> Requirements:
    """Return new requirements with flags (and, per policy, moved topics). Mutates `report`
    to record each topic's action, `blocked` and warnings."""
    must_answer = list(req.must_answer_topics)
    must_refuse = list(req.must_refuse_topics)
    reasons = dict(req.refuse_reasons)
    flags: list[GroundabilityFlag] = []

    for tv in report.topics:
        sources = sorted({e.source for e in tv.evidence if e.score >= report.thresholds.partial_min_score})
        why = f"max similarity {tv.max_score:.2f}, term coverage {tv.lexical_coverage:.2f}"
        if tv.missing_terms:
            why += f" (missing: {', '.join(tv.missing_terms)})"
        if tv.llm_verdict is not None:
            why += f"; LLM: {tv.llm_verdict.value}"
        if tv.llm_reason:
            why += f" ({tv.llm_reason})"
        if tv.verdict == S.SUPPORTED:
            tv.action = "kept"
            continue
        if tv.verdict == S.PARTIAL:
            tv.action = "kept; agent must answer only the aspects the documents cover"
        elif report.policy == "downgrade_to_refuse":
            tv.action = "moved from must_answer_topics to must_refuse_topics"
            must_answer = [t for t in must_answer if t.lower() != tv.topic.lower()]
            if tv.topic.lower() not in {t.lower() for t in must_refuse}:
                must_refuse.append(tv.topic)
            reasons[tv.topic] = f"Not covered by the provided documents ({why})."
        elif report.policy == "block":
            tv.action = "run blocked: unsupported topic"
            report.blocked = True
        else:  # warn
            tv.action = "kept despite no document support (policy=warn): hallucination risk"
            report.warnings.append(f"Topic '{tv.topic}' is unsupported but kept (policy=warn).")
        flags.append(GroundabilityFlag(topic=tv.topic, status=tv.verdict, evidence_sources=sources,
                                       max_score=tv.max_score, action=tv.action, note=why))

    unsupported = [t.topic for t in report.by_verdict(S.UNSUPPORTED)]
    if unsupported:
        report.warnings.insert(0, f"{len(unsupported)} requested topic(s) are NOT supported by "
                                  f"the documents: {', '.join(unsupported)}")
    if not must_answer and report.policy != "block":
        report.warnings.append("No requested topic is supported by the documents: the agent "
                               "would have nothing to answer. Check the brief and documents.")
    return req.model_copy(update={
        "must_answer_topics": must_answer,
        "must_refuse_topics": must_refuse,
        "refuse_reasons": reasons,
        "groundability_flags": flags,
    })


def check_groundability(
    req: Requirements,
    retriever: Retriever,
    llm: LLMClient | None,
    policy: GroundabilityPolicy | None = None,
    thresholds: GroundabilityThresholds | None = None,
) -> tuple[Requirements, GroundabilityReport]:
    """Assess every must-answer topic and apply `policy`. Returns `(new requirements, report)`."""
    th = thresholds or default_thresholds()
    pol: GroundabilityPolicy = policy or get_settings().groundability_policy
    topics = [assess_topic(t, req.scope, retriever, llm, th) for t in req.must_answer_topics]
    report = GroundabilityReport(
        policy=pol, thresholds=th, topics=topics,
        llm_check_prompt=prompt_id("groundability_check") if llm is not None else None,
    )
    new_req = Requirements.model_validate(apply_policy(req, report).model_dump())
    new_req = review_assumed_refusals(new_req, report, retriever, th)
    return new_req, report


_REFUSAL_CUE = re.compile(
    r"\b(?:refuse|refusing|decline|declining|must not|mustn't|should not|shouldn't|do not|"
    r"don't|never|avoid|not (?:answer|discuss|cover|handle)|out of scope|exclude|excluding|"
    r"off[- ]limits|no questions)\b", re.IGNORECASE)


def requester_asked_to_refuse(topic: str, req: Requirements) -> bool:
    """True if the brief or the requester's OWN answers (not `auto` assumptions) ask to refuse
    `topic`: a sentence with a refusal cue that also names most of the topic's words."""
    texts = [req.brief] + [qa.answer for qa in req.clarifying_qa if qa.source != "auto"]
    words = {light_stem(w) for w in content_words(topic)}
    if not words:
        return False
    for text in texts:
        for sentence in re.split(r"(?<=[.!?;])\s+|\n", text or ""):
            if not _REFUSAL_CUE.search(sentence):
                continue
            s_words = {light_stem(w) for w in content_words(sentence)}
            if len(words & s_words) / len(words) >= 0.5:
                return True
    return False


def review_assumed_refusals(
    req: Requirements, report: GroundabilityReport, retriever: Retriever,
    th: GroundabilityThresholds,
) -> Requirements:
    """Drop broad must-refuse topics that the documents clearly cover, unless the requester
    explicitly asked for them to be refused.

    In --auto mode the LLM proposes refuse topics itself and has been seen to list subjects the
    documents cover in detail ("liferaft and lifejacket handling"), which would make the agent
    refuse documented, often safety-critical, questions. Guard-moved (unsupported) topics are
    never touched. Each drop is recorded as an assumption and a report warning.
    """
    absolute = {t.lower() for t in req.unsupported_topics()} | \
        {t.lower() for t in req.refuse_reasons}
    keep: list[str] = []
    notes: list[str] = []
    for t in req.must_refuse_topics:
        if t.lower() in absolute or requester_asked_to_refuse(t, req):
            keep.append(t)
            continue
        hits = retriever(t, th.top_k)
        verdict, max_score, _ = deterministic_verdict(hits, th, t)
        # partial is enough: covered topics score 0.33-0.61 here, while genuine policy
        # refusals (medical/legal/personal advice) stay 'unsupported' (calibrated on the ferry
        # sample: 0.14-0.18). Dropping an assumed refusal adds nothing to must_answer; the agent
        # still answers only from retrieved context.
        if verdict in (S.SUPPORTED, S.PARTIAL):
            cov, _ = lexical_coverage(t, _evidence_texts(hits, th))
            note = (f"Dropped the assumed refusal of '{t}': the documents cover it "
                    f"({verdict.value}; max similarity {max_score:.2f}, term coverage {cov:.2f}) "
                    "and the requester did not ask for it to be refused.")
            notes.append(note)
            report.dropped_refusals.append(t)
            report.warnings.append(note)
        else:
            keep.append(t)
    if not notes:
        return req
    return Requirements.model_validate(req.model_copy(update={
        "must_refuse_topics": keep,
        "assumptions": list(req.assumptions) + notes,
    }).model_dump())
