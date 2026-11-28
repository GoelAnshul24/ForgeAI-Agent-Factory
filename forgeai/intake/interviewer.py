"""Intake interviewer (core req. 1): brief + inventory -> ≤5 questions -> answers -> Requirements.

Answer modes:
  - ``interactive``: ask on the terminal (an empty reply falls back to an assumed default);
  - ``answers_file``: pre-written answers from JSON (missing ones fall back to defaults);
  - ``auto``: unattended; the LLM proposes defaults, each recorded as an assumption.

Unattended safety: no step in ``auto`` or ``answers_file`` mode reads stdin, and every LLM
failure degrades to a recorded, conservative fallback instead of crashing the run.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from forgeai.llm.base import LLMClient, LLMError
from forgeai.prompts import load_prompt
from forgeai.schemas.requirements import (
    MAX_CLARIFYING_QUESTIONS,
    AnswerSource,
    ClarifyingQA,
    Requirements,
)

logger = logging.getLogger(__name__)

AnswerMode = Literal["interactive", "answers_file", "auto"]

FALLBACK_ANSWER = (
    "No answer was provided. Stay strictly within the brief and the documents, and say "
    "plainly when the documents do not contain the information."
)
DEFAULT_TONE = "clear, concise and professional"
_PURPOSES = {"audience", "tone", "scope", "must_refuse", "sensitive", "gap", "other"}


class IntakeError(RuntimeError):
    """Raised for unusable input (e.g. an empty brief or a malformed answers file)."""


# --- LLM output schemas --------------------------------------------------------

class ProposedQuestion(BaseModel):
    """One clarifying question proposed by the LLM."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=400)
    purpose: str = "other"
    why: str = ""


class QuestionList(BaseModel):
    """LLM output for `intake_questions`. No max length here: the cap is applied in code."""

    model_config = ConfigDict(extra="forbid")

    questions: list[ProposedQuestion] = Field(default_factory=list)


class AutoAnswer(BaseModel):
    """A default answer proposed for question `index` (1-based)."""

    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=1)
    answer: str = Field(min_length=1)
    rationale: str = ""


class AutoAnswers(BaseModel):
    """LLM output for `intake_auto_answers`."""

    model_config = ConfigDict(extra="forbid")

    answers: list[AutoAnswer] = Field(default_factory=list)


class RequirementsDraft(BaseModel):
    """LLM output for `requirements_writer`."""

    model_config = ConfigDict(extra="forbid")

    scope: str = Field(min_length=10)
    audience: str = Field(min_length=2)
    tone: str = Field(min_length=2)
    must_answer_topics: list[str] = Field(min_length=1, max_length=15)
    must_refuse_topics: list[str] = Field(default_factory=list, max_length=15)
    assumptions: list[str] = Field(default_factory=list)


class InterviewResult(BaseModel):
    """Everything the interview produced (saved as run artifacts)."""

    questions: list[ProposedQuestion]
    dropped_questions: list[ProposedQuestion] = Field(default_factory=list)
    qa: list[ClarifyingQA]
    requirements: Requirements
    warnings: list[str] = Field(default_factory=list)
    restored_topics: list[str] = Field(default_factory=list)


# --- questions -----------------------------------------------------------------

def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def cap_questions(
    questions: list[ProposedQuestion], limit: int = MAX_CLARIFYING_QUESTIONS
) -> tuple[list[ProposedQuestion], list[ProposedQuestion]]:
    """Keep at most `limit` distinct questions in the model's priority order.

    Returns `(kept, dropped)`. Duplicates (ignoring case/punctuation) are dropped first.
    Unknown purposes are normalised to "other".
    """
    limit = max(0, min(limit, MAX_CLARIFYING_QUESTIONS))
    kept: list[ProposedQuestion] = []
    dropped: list[ProposedQuestion] = []
    seen: set[str] = set()
    for q in questions:
        key = _norm(q.question)
        purpose = q.purpose.strip().lower().replace("-", "_").replace(" ", "_")
        q = q.model_copy(update={"question": q.question.strip(),
                                 "purpose": purpose if purpose in _PURPOSES else "other"})
        if not key or key in seen or len(kept) >= limit:
            dropped.append(q)
            continue
        seen.add(key)
        kept.append(q)
    return kept, dropped


def generate_questions(
    llm: LLMClient, brief: str, inventory_text: str, limit: int = MAX_CLARIFYING_QUESTIONS
) -> tuple[list[ProposedQuestion], list[ProposedQuestion]]:
    """Ask the LLM for clarifying questions and enforce the cap. Returns `(kept, dropped)`."""
    prompt = load_prompt("intake_questions", brief=brief, inventory=inventory_text,
                         max_questions=limit)
    result = llm.generate_json(prompt, QuestionList, temperature=0.2)
    return cap_questions(result.questions, limit)


# --- answers -------------------------------------------------------------------

def _format_questions(questions: list[ProposedQuestion]) -> str:
    return "\n".join(f"{i}. {q.question}" for i, q in enumerate(questions, 1))


def propose_default_answers(
    llm: LLMClient, brief: str, inventory_text: str, questions: list[ProposedQuestion]
) -> dict[int, tuple[str, str]]:
    """LLM-proposed default answers as `{index: (answer, rationale)}` (1-based).

    Questions the model skips get `FALLBACK_ANSWER`. Never raises on LLM failure.
    """
    if not questions:
        return {}
    out: dict[int, tuple[str, str]] = {}
    try:
        prompt = load_prompt("intake_auto_answers", brief=brief, inventory=inventory_text,
                             questions=_format_questions(questions))
        result = llm.generate_json(prompt, AutoAnswers, temperature=0.1)
        for a in result.answers:
            if 1 <= a.index <= len(questions) and a.index not in out:
                out[a.index] = (a.answer.strip(), a.rationale.strip())
    except LLMError as exc:
        logger.warning("Default-answer generation failed: %s", exc)
    for i in range(1, len(questions) + 1):
        out.setdefault(i, (FALLBACK_ANSWER, "no default could be generated"))
    return out


def load_answers_file(path: str | Path, questions: list[ProposedQuestion]) -> dict[int, str]:
    """Read pre-written answers. Accepted JSON shapes:

    - a list of strings, matched to questions by position;
    - an object keyed by 1-based number ("1"), or by the exact question text;
    - either of the above wrapped as {"answers": ...}.
    Blank answers are ignored (they fall back to defaults).
    """
    try:
        data: Any = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise IntakeError(f"cannot read answers file {path}: {exc}") from exc
    if isinstance(data, dict) and "answers" in data:
        data = data["answers"]
    out: dict[int, str] = {}
    if isinstance(data, list):
        for i, a in enumerate(data[: len(questions)], 1):
            if isinstance(a, str) and a.strip():
                out[i] = a.strip()
    elif isinstance(data, dict):
        by_text = {_norm(q.question): i for i, q in enumerate(questions, 1)}
        for k, v in data.items():
            if not isinstance(v, str) or not v.strip():
                continue
            idx = int(k) if str(k).strip().isdigit() else by_text.get(_norm(str(k)))
            if idx is not None and 1 <= idx <= len(questions):
                out[idx] = v.strip()
    else:
        raise IntakeError("answers file must contain a JSON list or object")
    return out


def collect_answers(
    questions: list[ProposedQuestion],
    mode: AnswerMode,
    defaults: Callable[[], dict[int, tuple[str, str]]],
    answers_file: str | Path | None = None,
    ask: Callable[[str], str] | None = None,
) -> list[ClarifyingQA]:
    """Produce one `ClarifyingQA` per question according to `mode`.

    `defaults` is called at most once, and only if some answer is missing.
    """
    given: dict[int, str] = {}
    source: AnswerSource = "auto"
    if mode == "answers_file":
        if answers_file is None:
            raise IntakeError("answers_file mode needs an answers file")
        given = load_answers_file(answers_file, questions)
        source = "answers_file"
    elif mode == "interactive":
        ask = ask or input
        source = "user"
        for i, q in enumerate(questions, 1):
            reply = ask(f"\nQ{i}/{len(questions)} [{q.purpose}] {q.question}\n> ").strip()
            if reply:
                given[i] = reply

    cache: dict[int, tuple[str, str]] | None = None
    qa: list[ClarifyingQA] = []
    for i, q in enumerate(questions, 1):
        if i in given:
            qa.append(ClarifyingQA(question=q.question, answer=given[i], purpose=q.purpose,
                                   source=source))
            continue
        if cache is None:
            cache = defaults()
        answer, _ = cache.get(i, (FALLBACK_ANSWER, ""))
        qa.append(ClarifyingQA(question=q.question, answer=answer, purpose=q.purpose,
                               source="auto"))
    return qa


# --- requirements --------------------------------------------------------------

def _format_qa(qa: list[ClarifyingQA]) -> str:
    if not qa:
        return "(no clarifying questions were asked)"
    return "\n".join(f"Q{i} [{x.source}]: {x.question}\nA{i}: {x.answer}" for i, x in
                     enumerate(qa, 1))


def assumption_lines(qa: list[ClarifyingQA], rationales: dict[int, str] | None = None) -> list[str]:
    """One assumption sentence per auto-answered question."""
    out = []
    for i, x in enumerate(qa, 1):
        if x.source == "auto":
            why = (rationales or {}).get(i, "")
            out.append(f"Assumed answer to '{x.question}': {x.answer}" + (f" ({why})" if why else ""))
    return out


def fallback_requirements(brief: str, topics: list[str]) -> RequirementsDraft:
    """Conservative requirements used only if the writer LLM fails completely."""
    scope = " ".join(brief.split())[:400]
    return RequirementsDraft(
        scope=scope if len(scope) >= 10 else f"Answer questions as described: {scope}",
        audience="the users described in the brief",
        tone=DEFAULT_TONE,
        must_answer_topics=topics[:12] or ["questions answerable from the provided documents"],
        must_refuse_topics=["questions not covered by the provided documents"],
        assumptions=["The requirements writer failed; scope and topics were derived "
                     "mechanically from the brief and the document inventory."],
    )


def drop_column_name_topics(
    topics: list[str], column_names: list[str]
) -> tuple[list[str], list[str]]:
    """Remove topics that are just a CSV column name (e.g. "unit cost eur").

    Small models copy column labels from the inventory as "topics"; bare labels retrieve
    poorly and would be wrongly refused. Table contents are reachable via the table's
    other topics and the csv_lookup tool. Returns `(kept, dropped)`.
    """
    cols = {_norm(re.sub(r"[_\-]+", " ", c)) for c in column_names}
    kept, dropped = [], []
    for t in topics:
        (dropped if _norm(re.sub(r"[_\-]+", " ", t)) in cols else kept).append(t)
    return kept, dropped


def write_requirements(
    llm: LLMClient,
    brief: str,
    inventory_text: str,
    qa: list[ClarifyingQA],
    fallback_topics: list[str],
    extra_assumptions: list[str] | None = None,
    column_names: list[str] | None = None,
) -> tuple[Requirements, list[str]]:
    """Turn brief + Q&A into validated `Requirements`. Returns `(requirements, warnings)`."""
    warnings: list[str] = []
    try:
        prompt = load_prompt("requirements_writer", brief=brief, qa=_format_qa(qa),
                             inventory=inventory_text)
        draft = llm.generate_json(prompt, RequirementsDraft, temperature=0.1)
    except LLMError as exc:
        logger.warning("Requirements writer failed: %s", exc)
        warnings.append(f"requirements writer failed ({type(exc).__name__}); "
                        "used a conservative mechanical fallback")
        draft = fallback_requirements(brief, fallback_topics)
    answer_topics, dropped = drop_column_name_topics(draft.must_answer_topics, column_names or [])
    refuse_topics, _ = drop_column_name_topics(draft.must_refuse_topics, column_names or [])
    if dropped:
        warnings.append(f"dropped topic(s) that are only CSV column names: {', '.join(dropped)}")
    if not answer_topics:
        answer_topics = draft.must_answer_topics  # never drop everything
    assumptions: list[str] = []
    for a in [*(extra_assumptions or []), *draft.assumptions]:
        a = a.strip()
        if a and a not in assumptions:
            assumptions.append(a)
    req = Requirements(
        brief=brief,
        scope=draft.scope.strip(),
        audience=draft.audience.strip(),
        tone=draft.tone.strip(),
        must_answer_topics=answer_topics,
        must_refuse_topics=refuse_topics,
        assumptions=assumptions,
        clarifying_qa=qa,
    )
    return req, warnings


# --- orchestration -------------------------------------------------------------

def run_interview(
    llm: LLMClient,
    brief: str,
    inventory_text: str,
    mode: AnswerMode = "auto",
    answers_file: str | Path | None = None,
    ask: Callable[[str], str] | None = None,
    inventory_topics: list[str] | None = None,
    max_questions: int = MAX_CLARIFYING_QUESTIONS,
    column_names: list[str] | None = None,
    preset_questions: list[ProposedQuestion] | None = None,
) -> InterviewResult:
    """Run the full interview and return the (pre-groundability) requirements.

    Args:
        llm: model client.
        brief: the requester's paragraph.
        inventory_text: `DocumentInventory.to_text()`.
        mode: "interactive", "answers_file" or "auto".
        answers_file: JSON answers for "answers_file" mode.
        ask: prompt function for "interactive" mode (default `input`).
        inventory_topics: topics from the inventory, used only by the writer fallback.
        max_questions: cap (never above 5).
        column_names: CSV column names; topics equal to one are dropped.
    """
    if not brief or not brief.strip():
        raise IntakeError("the brief is empty")
    brief = brief.strip()
    warnings: list[str] = []
    try:
        if preset_questions is not None:  # e.g. already shown to the requester via the API
            questions, dropped = cap_questions(list(preset_questions), max_questions)
        else:
            questions, dropped = generate_questions(llm, brief, inventory_text, max_questions)
    except LLMError as exc:
        logger.warning("Question generation failed: %s", exc)
        warnings.append(f"clarifying questions could not be generated ({type(exc).__name__}); "
                        "proceeding without them")
        questions, dropped = [], []
    if dropped:
        warnings.append(f"{len(dropped)} extra/duplicate question(s) dropped to respect the "
                        f"limit of {MAX_CLARIFYING_QUESTIONS}")

    rationales: dict[int, str] = {}

    def defaults() -> dict[int, tuple[str, str]]:
        d = propose_default_answers(llm, brief, inventory_text, questions)
        rationales.update({i: r for i, (_, r) in d.items()})
        return d

    qa = collect_answers(questions, mode, defaults, answers_file=answers_file, ask=ask)
    req, w = write_requirements(llm, brief, inventory_text, qa, inventory_topics or [],
                                extra_assumptions=assumption_lines(qa, rationales),
                                column_names=column_names)
    warnings.extend(w)
    req, restored, w = restore_requested_subjects(llm, req)
    warnings.extend(w)
    return InterviewResult(questions=questions, dropped_questions=dropped, qa=qa,
                           requirements=req, warnings=warnings, restored_topics=restored)


# --- completeness check --------------------------------------------------------

class SubjectList(BaseModel):
    """LLM output for `requirements_coverage`."""

    model_config = ConfigDict(extra="forbid")

    subjects: list[str] = Field(default_factory=list, max_length=30)


def _stems(text: str) -> set[str]:
    from forgeai.intake.groundability import content_words, light_stem

    return {light_stem(w) for w in content_words(text)}


def in_brief(phrase: str, brief: str) -> bool:
    """Is `phrase` copied (nearly) verbatim from the brief? Guards against invented subjects."""
    p, b = _norm(phrase), _norm(brief)
    if not p:
        return False
    if p in b:
        return True
    from difflib import SequenceMatcher

    m = SequenceMatcher(None, p, b, autojunk=False).find_longest_match(0, len(p), 0, len(b))
    return m.size / len(p) >= 0.9


SUBJECT_COVERED_SHARE = 0.5   # a single topic must contain >= this share of a subject's words


def uncovered_subjects(subjects: list[str], req: Requirements) -> list[str]:
    """Subjects that no single must-answer / must-refuse topic covers, and that are not just the
    audience.

    A topic covers a subject when it contains at least half of the subject's content words. (v1
    counted ONE shared word with ANY topic as coverage, so "annual salary review timetable" was
    swallowed by "annual leave" in the HR demo and never checked by the guard.)
    """
    topics = [_stems(t) for t in req.must_answer_topics + req.must_refuse_topics]
    audience = _stems(req.audience)
    out: list[str] = []
    for s in subjects:
        st = _stems(s)
        if not st or st <= audience:
            continue
        if any(len(st & t) / len(st) >= SUBJECT_COVERED_SHARE for t in topics if t):
            continue
        if s.lower() not in {o.lower() for o in out}:
            out.append(s)
    return out


def restore_requested_subjects(
    llm: LLMClient, req: Requirements
) -> tuple[Requirements, list[str], list[str]]:
    """Re-add subjects the brief asks for that the requirements writer silently dropped.

    The LLM only EXTRACTS phrases; each must be copied from the brief (checked in code) and not
    already covered by a topic. Restored subjects go to must_answer_topics, where the
    groundability guard judges them like any other topic (unsupported ones get refused).
    Returns `(requirements, restored, warnings)`. Never raises.
    """
    if not req.brief:
        return req, [], []
    try:
        draft = llm.generate_json(load_prompt("requirements_coverage", brief=req.brief),
                                  SubjectList, temperature=0.0)
    except LLMError as exc:
        return req, [], [f"completeness check skipped ({type(exc).__name__})"]
    verified = [s.strip() for s in draft.subjects if s.strip() and in_brief(s, req.brief)]
    restored = uncovered_subjects(verified, req)
    if not restored:
        return req, [], []
    note = ("Restored subject(s) the brief asks for but the requirements writer dropped: "
            + ", ".join(f"'{s}'" for s in restored))
    new = Requirements.model_validate(req.model_copy(update={
        "must_answer_topics": list(req.must_answer_topics) + restored,
        "assumptions": list(req.assumptions) + [note],
    }).model_dump())
    return new, restored, [note]
