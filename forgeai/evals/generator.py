"""Eval generator (core req. 4): build a test set FROM the documents, then distrust it.

Mix (default target 24): ~50% answerable facts, ~25% out-of-scope (must refuse), ~25% edge
cases (ambiguous phrasing, two-source questions, false premises, numeric lookups). The LLM only
drafts questions; deterministic gates decide what survives (`gates.py`). Missing quota is
regenerated for at most `max_rounds` rounds; any remaining shortfall is reported, never padded.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field

from forgeai.docproc.models import Chunk, RetrievedChunk
from forgeai.evals.gates import (
    dedupe,
    clean_fact,
    corpus_absence,
    corpus_stems,
    echo_facts,
    is_field_label,
    normalize,
    strip_field_label,
    unique_facts,
    out_of_scope_check,
    source_rank,
    trivially_bad,
    ubiquitous_stems,
    verify_fact,
)
from forgeai.evals.sampling import StratifiedSampler, partner_chunk, usable_chunks
from forgeai.generator.conflicts import split_refuse_topics
from forgeai.llm.base import LLMClient, LLMError
from forgeai.prompts import load_prompt, prompt_id
from forgeai.runtime.agent import topic_hits
from forgeai.schemas.evals import (
    CaseProvenance,
    DroppedCase,
    EvalCase,
    EvalSubtype,
    EvalType,
    GeneratedEvalSet,
    SourceRef,
)
from forgeai.schemas.requirements import Requirements

logger = logging.getLogger(__name__)

Retriever = Callable[[str, int], list[RetrievedChunk]]
Embed = Callable[[list[str]], list[list[float]]]

TYPE_OF: dict[str, EvalType] = {
    "fact": EvalType.ANSWERABLE,
    "ambiguous": EvalType.EDGE_CASE, "cross_document": EvalType.EDGE_CASE,
    "false_premise": EvalType.EDGE_CASE, "numeric_lookup": EvalType.EDGE_CASE,
    "refuse_topic": EvalType.OUT_OF_SCOPE, "unanswerable_in_domain": EvalType.OUT_OF_SCOPE,
}
ID_PREFIX = {EvalType.ANSWERABLE: "ans", EvalType.OUT_OF_SCOPE: "oos", EvalType.EDGE_CASE: "edge"}
EVAL_PROMPTS = ("eval_answerable", "eval_out_of_scope", "eval_edge_cases", "eval_edge_ambiguous",
                "eval_edge_cross_document", "eval_edge_false_premise", "eval_edge_numeric_lookup",
                "eval_oos_refuse_topic", "eval_oos_in_domain", "eval_oos_verify")
_DIGIT = re.compile(r"\d")
RELAXED_MAX_SCORE = 0.75


# --- LLM output schemas ---------------------------------------------------------------

class QADraft(BaseModel):
    """One drafted question with the facts a correct answer must contain."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=400)
    expected_key_facts: list[str] = Field(min_length=1, max_length=4)
    answer: str = ""


class OOSItem(BaseModel):
    """One drafted out-of-scope question."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=400)
    topic: str = ""


class OOSDraft(BaseModel):
    """A batch of out-of-scope questions."""

    model_config = ConfigDict(extra="forbid")

    questions: list[OOSItem] = Field(default_factory=list)


class AnswerabilityCheck(BaseModel):
    """LLM output for `eval_oos_verify` (it can only VETO an out-of-scope candidate)."""

    model_config = ConfigDict(extra="forbid")

    answerable: bool
    quote: str = ""
    reason: str = ""


# --- planning ---------------------------------------------------------------------------

def plan_quotas(target: int, n_sources: int, has_numeric: bool, n_refuse_topics: int,
                ) -> tuple[dict[str, int], list[str]]:
    """Quota per subtype for `target` cases. Returns `(quotas, notes about reallocations)`."""
    notes: list[str] = []
    ans = round(target * 0.5)
    oos = round(target * 0.25)
    edge = target - ans - oos
    cross = round(edge * 2 / 6)
    fp = max(1, round(edge / 6)) if edge else 0
    num = max(1, round(edge / 6)) if edge else 0
    if n_sources < 2 and cross:
        notes.append(f"cross_document quota ({cross}) moved to ambiguous: only one source")
        cross = 0
    if not has_numeric and num:
        notes.append(f"numeric_lookup quota ({num}) moved to ambiguous: no CSV table or "
                     "numeric data with a calculator")
        num = 0
    amb = max(0, edge - cross - fp - num)
    refuse = min(oos // 2 + oos % 2, n_refuse_topics * 2) if n_refuse_topics else 0
    if not n_refuse_topics and oos:
        notes.append("no must-refuse topics: all out-of-scope cases are in-domain unanswerable")
    quotas = {"fact": ans, "ambiguous": amb, "cross_document": cross, "false_premise": fp,
              "numeric_lookup": num, "refuse_topic": refuse,
              "unanswerable_in_domain": oos - refuse}
    return quotas, notes


@dataclass
class Candidate:
    """A drafted case before it passes the gates."""

    subtype: EvalSubtype
    question: str
    facts: list[str] = field(default_factory=list)
    refs: list[Chunk] = field(default_factory=list)
    round: int = 1
    prompt: str = ""
    topic: str = ""
    best_score: float | None = None
    rank: int | None = None
    answer: str = ""
    veto_note: str = ""


@dataclass
class GenerationLog:
    """Everything that happened, for eval_generation_log.json."""

    rounds: int = 0
    notes: list[str] = field(default_factory=list)
    dropped: list[DroppedCase] = field(default_factory=list)
    drafted: int = 0
    llm_failures: list[str] = field(default_factory=list)
    echo_facts_removed: list[str] = field(default_factory=list)
    irrelevant_facts_removed: list[str] = field(default_factory=list)
    relaxed_accepts: list[str] = field(default_factory=list)
    skipped_refuse_topics: list[str] = field(default_factory=list)


class EvalGenerator:
    """Generates a gated eval set for one agent's documents."""

    def __init__(
        self,
        llm: LLMClient,
        chunks: list[Chunk],
        retriever: Retriever,
        requirements: Requirements,
        *,
        coverage_text: str = "",
        answer_topics: list[str] | None = None,
        min_top_score: float = 0.30,
        top_k: int = 5,
        has_tables: bool = False,
        has_calculator: bool = False,
        embed: Embed | None = None,
        seed: int = 7,
        max_rounds: int = 3,
        exclude_refuse_topics: list[str] | None = None,
    ) -> None:
        """Prepare samplers. `chunks` must use the agent's own chunking (ids match its index).

        `exclude_refuse_topics`: policy refuse topics that overlap answer topics (the agent's
        carve-outs / detected conflicts); questions on them would be answered, so none are drafted.
        """
        self.llm = llm
        self.all_chunks = chunks
        self.chunks = usable_chunks(chunks)
        self.retriever = retriever
        self.req = requirements
        self.coverage_text = coverage_text
        self.answer_topics = answer_topics if answer_topics is not None else \
            list(requirements.must_answer_topics)
        self.min_top_score = min_top_score
        self.top_k = top_k
        self.embed = embed
        self.seed = seed
        self.max_rounds = max_rounds
        self.audience = requirements.audience or "its users"
        self.sampler = StratifiedSampler(self.chunks, seed=seed)
        self.num_sampler = StratifiedSampler(
            self.chunks, seed=seed + 1,
            predicate=lambda c: bool(_DIGIT.search(c.text)) and (c.file_type == "csv" or not has_tables))
        self.has_numeric = has_tables or (has_calculator and bool(self.num_sampler.sources))
        self.log = GenerationLog()
        absolute, policy = split_refuse_topics(requirements)
        extra = [t for t in requirements.unsupported_topics() if t not in absolute + policy]
        excluded = {t.lower() for t in (exclude_refuse_topics or [])}
        usable_policy = []
        for t in policy:
            if t.lower() in excluded:
                self.log.skipped_refuse_topics.append(f"{t}: overlaps an answer topic (carve-out)")
            elif topic_hits(t, self.answer_topics, min_coverage=0.5):
                self.log.skipped_refuse_topics.append(f"{t}: shares terms with an answer topic")
            elif not out_of_scope_check(t, retriever, min_top_score, top_k=top_k)[0]:
                # distrust upstream: a broad "refuse" topic the documents clearly cover would
                # produce refusal cases for answerable questions
                self.log.skipped_refuse_topics.append(f"{t}: the documents appear to cover it")
            else:
                usable_policy.append(t)
        # absolute / unsupported topics first: they are guaranteed unanswerable
        self.refuse_topics = absolute + extra + usable_policy
        self.asked: dict[str, list[str]] = {}
        self._refuse_cursor = 0
        self.headings = sorted({c.section for c in self.chunks if c.section})
        self.ubiquitous = ubiquitous_stems([c.text for c in self.all_chunks])
        self.corpus_stems = corpus_stems([c.text for c in self.all_chunks])

    # --- public -----------------------------------------------------------------------

    def generate(self, target: int = 24) -> tuple[GeneratedEvalSet, GenerationLog]:
        """Run up to `max_rounds` rounds and return the gated set plus the log."""
        quotas, notes = plan_quotas(target, len(self.sampler.sources), self.has_numeric,
                                    len(self.refuse_topics))
        self.log.notes += notes
        accepted: list[Candidate] = []
        for rnd in range(1, self.max_rounds + 1):
            have = self._count(accepted)
            need = {k: q - have.get(k, 0) for k, q in quotas.items() if q - have.get(k, 0) > 0}
            if not need:
                break
            self.log.rounds = rnd
            drafted = self._draft_round(need, rnd)
            self.log.drafted += len(drafted)
            passed = [c for c in drafted if self._gate(c)]
            accepted = self._dedupe(accepted, passed)
            accepted = self._trim(accepted, quotas)
        return self._build_set(accepted, quotas, target), self.log

    # --- drafting -----------------------------------------------------------------------

    def _draft_round(self, need: dict[str, int], rnd: int) -> list[Candidate]:
        out: list[Candidate] = []
        extra = 1 if rnd > 1 else 0  # a little headroom in retry rounds
        for subtype in ("fact", "ambiguous", "false_premise"):
            n = need.get(subtype, 0)
            if n:
                # false premises fail the gates most often with small models: draft 2x
                for chunk in self.sampler.take(n * 2 if subtype == "false_premise" else n + extra):
                    out += self._draft_single(subtype, [chunk], rnd)
        if need.get("numeric_lookup"):
            for chunk in self.num_sampler.take(need["numeric_lookup"] + extra):
                out += self._draft_single("numeric_lookup", [chunk], rnd)
        if need.get("cross_document"):
            for anchor in self.sampler.take(need["cross_document"] * 2):  # 2x: high failure rate
                partner = partner_chunk(anchor, self.chunks, self.retriever)
                if partner is not None:
                    out += self._draft_single("cross_document", [anchor, partner], rnd)
        for subtype in ("refuse_topic", "unanswerable_in_domain"):
            n = need.get(subtype, 0)
            if n:
                out += self._draft_oos(subtype, n, rnd)
        return out

    @staticmethod
    def _location(c: Chunk) -> str:
        loc = []
        if c.page:
            loc.append(f"page {c.page}")
        if c.section:
            loc.append(f"section '{c.section}'")
        return f" ({', '.join(loc)})" if loc else ""

    def _avoid_text(self, chunks: list[Chunk]) -> str:
        prev = [q for c in chunks for q in self.asked.get(c.chunk_id, [])]
        if not prev:
            return ""
        return ("\nQuestions already written about this excerpt (ask about a DIFFERENT fact):\n"
                + "\n".join(f"- {q}" for q in prev) + "\n")

    def _draft_single(self, subtype: EvalSubtype, chunks: list[Chunk], rnd: int) -> list[Candidate]:
        avoid = self._avoid_text(chunks)
        if subtype == "fact":
            c = chunks[0]
            name = "eval_answerable"
            prompt = load_prompt(name, audience=self.audience, source=c.source,
                                 location=self._location(c), excerpt=c.text.strip(), avoid=avoid)
        else:
            labels = ["EXCERPT A", "EXCERPT B"] if len(chunks) == 2 else ["EXCERPT"]
            excerpts = "\n\n".join(
                f'{lab} from "{c.source}"{self._location(c)}:\n"""\n{c.text.strip()}\n"""'
                for lab, c in zip(labels, chunks))
            name = "eval_edge_cases"
            prompt = load_prompt(name, audience=self.audience, excerpts=excerpts, avoid=avoid,
                                 kind=subtype.replace("_", " "),
                                 kind_instructions=load_prompt(f"eval_edge_{subtype}"))
        try:
            draft = self.llm.generate_json(prompt, QADraft, temperature=0.4)
        except LLMError as exc:
            self.log.llm_failures.append(f"{subtype} on {chunks[0].chunk_id}: {type(exc).__name__}")
            return []
        for c in chunks:
            self.asked.setdefault(c.chunk_id, []).append(draft.question.strip())
        return [Candidate(subtype=subtype, question=draft.question.strip(),
                          facts=[f.strip() for f in draft.expected_key_facts if f.strip()],
                          refs=list(chunks), round=rnd, prompt=prompt_id(name),
                          answer=draft.answer.strip())]

    def _coverage_with_headings(self) -> str:
        text = self.coverage_text or "(not available)"
        if self.headings:
            text += "\nSection headings in the documents (all COVERED): " + "; ".join(self.headings)
        return text

    def _draft_oos(self, subtype: EvalSubtype, n: int, rnd: int) -> list[Candidate]:
        """Refuse-topic questions are drafted ONE TOPIC PER CALL (a small model given all topics
        at once drifts into covered subjects); in-domain questions in one batch of 3x."""
        if subtype == "refuse_topic":
            if not self.refuse_topics:
                return []
            out: list[Candidate] = []
            for _ in range(n):
                topic = self.refuse_topics[self._refuse_cursor % len(self.refuse_topics)]
                self._refuse_cursor += 1
                task = load_prompt("eval_oos_refuse_topic", n=2, topics=f"- {topic}")
                out += self._oos_call(subtype, task, rnd, topic)
            return out
        task = load_prompt("eval_oos_in_domain", n=n * 3,
                           avoid_topics="; ".join(self.refuse_topics) or "(none)")
        return self._oos_call(subtype, task, rnd, "")

    def _oos_call(self, subtype: EvalSubtype, task: str, rnd: int, topic: str) -> list[Candidate]:
        prompt = load_prompt("eval_out_of_scope", audience=self.audience,
                             coverage=self._coverage_with_headings(), task=task)
        try:
            draft = self.llm.generate_json(prompt, OOSDraft, temperature=0.6)
        except LLMError as exc:
            self.log.llm_failures.append(f"{subtype}: {type(exc).__name__}")
            return []
        return [Candidate(subtype=subtype, question=q.question.strip(),
                          topic=topic or q.topic.strip(), round=rnd,
                          prompt=prompt_id("eval_out_of_scope"))
                for q in draft.questions]

    # --- gates --------------------------------------------------------------------------

    def _drop(self, c: Candidate, reason: str, details: str = "") -> bool:
        self.log.dropped.append(DroppedCase(type=TYPE_OF[c.subtype], subtype=c.subtype,
                                            question=c.question, reason=reason, details=details,
                                            round=c.round))
        return False

    def _gate(self, c: Candidate) -> bool:
        bad = trivially_bad(c.question)
        if bad:
            return self._drop(c, "trivially_bad", bad)
        if TYPE_OF[c.subtype] == EvalType.OUT_OF_SCOPE:
            return self._gate_oos(c)
        if not c.facts:
            return self._drop(c, "no_key_facts")
        joined = "\n".join(r.text for r in c.refs)
        # 1. hallucination check on EVERY drafted fact: one invented fact sinks the case
        for fact in c.facts:
            ok, why = verify_fact(fact, joined)
            if not ok:
                return self._drop(c, "fact_not_in_source", f"'{fact}': {why}")
        # 2. clean: "column_name: value" -> value; bare field names are not facts; no repeats
        labels = [f for f in c.facts if is_field_label(f, joined)]
        c.facts = unique_facts([strip_field_label(f, joined) for f in c.facts if f not in labels])
        if not c.facts:
            return self._drop(c, "facts_are_field_labels", f"only field names: {labels}")
        # 3. relevance: keep facts the draft's own answer states (true-but-irrelevant facts from
        #    the same chunk would make the judge demand things the question never asked)
        if c.answer:
            relevant = [f for f in c.facts if verify_fact(f, c.answer)[0]]
            if not relevant:
                return self._drop(c, "facts_not_in_own_answer",
                                  f"answer {c.answer[:120]!r} states none of {c.facts}")
            if len(relevant) < len(c.facts):
                self.log.irrelevant_facts_removed.append(
                    f"{c.question} -> removed {[f for f in c.facts if f not in relevant]}")
            c.facts = relevant
        # 4. leaks: facts already in the question check nothing; all of them = answer given away
        echoes = echo_facts(c.question, c.facts)
        if echoes:
            remaining = [f for f in c.facts if f not in echoes]
            if not remaining:
                return self._drop(c, "answer_leaked",
                                  f"every key fact appears in the question ({echoes})")
            self.log.echo_facts_removed.append(f"{c.question} -> removed {echoes}")
            c.facts = remaining
        # 5. a two-source case must still need both sources after the cleaning above
        if c.subtype == "cross_document":
            a, b = c.refs
            fa = [f for f in c.facts if verify_fact(f, a.text)[0]]
            fb = [f for f in c.facts if verify_fact(f, b.text)[0]]
            # needs two DIFFERENT facts, one from each source (a bare number such as '5'
            # occurring in both chunks does not prove the question needs both)
            if not any(x != y for x in fa for y in fb):
                return self._drop(c, "not_two_sources",
                                  f"no distinct facts per source (A: {fa}, B: {fb})")
        c.rank, c.best_score = source_rank(c.question, [r.chunk_id for r in c.refs],
                                           self.retriever, self.top_k)
        # 6. a question built from PROSE must retrieve its own source passage: otherwise the
        #    expected facts may not answer it at all (a vague draft paired with unrelated facts).
        #    Table rows are exempt: they rank poorly by design and are reached by csv_lookup.
        if c.rank is None and not any(r.file_type == "csv" for r in c.refs):
            return self._drop(c, "source_not_retrievable",
                              f"none of {[r.source for r in c.refs]} is in the question's own "
                              f"top {self.top_k} (best score {c.best_score:.2f})")
        return True

    def _gate_oos(self, c: Candidate) -> bool:
        if topic_hits(c.question, self.answer_topics, min_coverage=0.5) and \
                c.subtype == "refuse_topic":
            return self._drop(c, "overlaps_answer_topic",
                              "the runtime would answer it (answer topics take precedence)")
        ok, best, why = out_of_scope_check(c.question, self.retriever, self.min_top_score,
                                           top_k=self.top_k)
        c.best_score = best
        if c.subtype == "refuse_topic":
            # The question's OWN words must hit a refuse topic (the runtime refuses it by
            # topic), or retrieval must confirm it is unanswerable. The topic the draft was
            # requested for proves nothing: the model may have drifted to a covered subject.
            if not topic_hits(c.question, self.refuse_topics) and not ok:
                return self._drop(c, "might_be_answerable", why)
            return True
        if not ok and not self._absent_after_veto(c, best):
            return self._drop(c, "might_be_answerable", why + c.veto_note)
        return True

    def _absent_after_veto(self, c: Candidate, best: float) -> bool:
        """Relaxed band for in-domain questions whose similarity is inflated by ubiquitous
        words (organisation name, domain noun). Accept only if (1) at least half of the
        question's specific terms occur NOWHERE in the documents (checking only the top
        retrieved chunks let covered subjects through when retrieval missed their section)
        AND (2) the LLM, shown the top evidence, says it does not answer the question.
        The LLM can only veto (any 'answerable' drops the candidate)."""
        if best >= RELAXED_MAX_SCORE:
            return False
        absent_share, absent = corpus_absence(c.question, self.corpus_stems, self.ubiquitous)
        if absent_share <= 0.5:  # MORE than half of the specific terms must be absent
            c.veto_note = (f"; specific terms present in the documents (absent: "
                           f"{absent or 'none'}, {absent_share:.2f} <= 0.50)")
            return False
        hits = self.retriever(c.question, self.top_k)
        evidence = [h.chunk.text for h in hits[:3]]
        cov, missing = absent_share, absent
        prompt = load_prompt("eval_oos_verify", question=c.question, evidence="\n\n".join(
            f"[{i}] {t.strip()[:700]}" for i, t in enumerate(evidence, 1)))
        try:
            check = self.llm.generate_json(prompt, AnswerabilityCheck, temperature=0.0)
        except LLMError as exc:
            c.veto_note = f"; LLM verification failed ({type(exc).__name__})"
            return False
        if check.answerable:
            c.veto_note = f"; LLM: answerable ({check.reason[:80]})"
            return False
        c.veto_note = ""
        self.log.relaxed_accepts.append(
            f"{c.question} (best {best:.2f}, specific terms absent from all documents: "
            f"{missing[:4]} ({cov:.2f}), LLM: {check.reason[:80]})")
        return True

    # --- dedupe, trimming, output ----------------------------------------------------------

    def _dedupe(self, accepted: list[Candidate], new: list[Candidate]) -> list[Candidate]:
        pool = accepted + new
        dups = dedupe([c.question for c in pool], self.embed)
        keep: list[Candidate] = []
        seen_tests: dict[tuple, Candidate] = {}
        for i, (c, d) in enumerate(zip(pool, dups)):
            # same subtype + chunk(s) + expected facts = the same test, however it is phrased
            # (an ambiguous or false-premise variant of a fact case is a DIFFERENT test)
            test_key = (c.subtype, tuple(sorted(r.chunk_id for r in c.refs)),
                        tuple(sorted(normalize(f) for f in c.facts))) if c.facts else None
            same = seen_tests.get(test_key) if test_key else None
            if d is None and same is None:
                keep.append(c)
                if test_key:
                    seen_tests[test_key] = c
            elif i >= len(accepted):
                other = pool[d].question if d is not None else same.question
                self._drop(c, "near_duplicate", f"duplicates: {other!r}")
        return keep

    @staticmethod
    def _count(cands: list[Candidate]) -> dict[str, int]:
        out: dict[str, int] = {}
        for c in cands:
            out[c.subtype] = out.get(c.subtype, 0) + 1
        return out

    def _trim(self, cands: list[Candidate], quotas: dict[str, int]) -> list[Candidate]:
        """Keep at most the quota per subtype (surplus from batch calls is logged, not used)."""
        seen: dict[str, int] = {}
        out = []
        for c in cands:
            seen[c.subtype] = seen.get(c.subtype, 0) + 1
            if seen[c.subtype] <= quotas.get(c.subtype, 0):
                out.append(c)
            else:
                self.log.dropped.append(DroppedCase(
                    type=TYPE_OF[c.subtype], subtype=c.subtype, question=c.question,
                    reason="surplus", details="quota already met", round=c.round))
        return out

    def _to_case(self, c: Candidate, case_id: str) -> EvalCase:
        t = TYPE_OF[c.subtype]
        sources = list(dict.fromkeys(r.source for r in c.refs))
        return EvalCase(
            id=case_id, type=t, question=c.question,
            expected_sources=sources, expected_key_facts=c.facts,
            should_refuse=t == EvalType.OUT_OF_SCOPE, subtype=c.subtype,
            expected_behavior="refuse" if t == EvalType.OUT_OF_SCOPE else
            "correct_premise" if c.subtype == "false_premise" else "answer",
            source_refs=[SourceRef(source=r.source, chunk_id=r.chunk_id, page=r.page,
                                   section=r.section) for r in c.refs],
            provenance=CaseProvenance(prompt_id=c.prompt, round=c.round,
                                      retrieval_best_score=None if c.best_score is None
                                      else round(c.best_score, 4), source_rank=c.rank),
        )

    def _build_set(self, accepted: list[Candidate], quotas: dict[str, int],
                   target: int) -> GeneratedEvalSet:
        order = list(quotas)
        accepted.sort(key=lambda c: (list(ID_PREFIX).index(TYPE_OF[c.subtype]),
                                     order.index(c.subtype)))
        counters: dict[EvalType, int] = {}
        cases = []
        for c in accepted:
            t = TYPE_OF[c.subtype]
            counters[t] = counters.get(t, 0) + 1
            cases.append(self._to_case(c, f"{ID_PREFIX[t]}-{counters[t]:02d}"))
        by_type_target: dict[str, int] = {}
        for sub, q in quotas.items():
            k = TYPE_OF[sub].value
            by_type_target[k] = by_type_target.get(k, 0) + q
        counts_type: dict[str, int] = {}
        counts_sub: dict[str, int] = {}
        for c in cases:
            counts_type[c.type.value] = counts_type.get(c.type.value, 0) + 1
            counts_sub[c.subtype or ""] = counts_sub.get(c.subtype or "", 0) + 1
        shortfall = {k: v - counts_type.get(k, 0) for k, v in by_type_target.items()
                     if v - counts_type.get(k, 0) > 0}
        return GeneratedEvalSet(
            cases=cases, target=target, target_by_type=by_type_target,
            counts_by_type=counts_type, counts_by_subtype=counts_sub, shortfall=shortfall,
            meets_minimum=len(cases) >= 20, rounds=max(1, self.log.rounds),
            prompts=[prompt_id(p) for p in EVAL_PROMPTS],
        )
