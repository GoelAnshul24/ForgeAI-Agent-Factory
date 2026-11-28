"""Deterministic quality gates for generated eval cases (no LLM).

The eval set judges an agent nobody hand-checked, so the eval set itself must not lie: every
key fact must be found in its source chunk, questions must not give the answer away, must be
self-contained, and out-of-scope questions must really be unanswerable from the documents.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Callable

from forgeai.docproc.models import RetrievedChunk
from forgeai.intake.groundability import content_words, light_stem

MAX_FACT_WORDS = 15            # beyond this a fact must be a (near-)verbatim copy
MAX_VERBATIM_FACT_WORDS = 25
FUZZY_MIN = 0.85
DEDUPE_THRESHOLD = 0.90

_NUM = re.compile(r"\d+(?:[.,:]\d+)*")
_CONTEXT_REFS = re.compile(
    r"\b(?:the|this|that|above|given|provided|following)\s+(?:text|passage|excerpt|document|"
    r"paragraph|section|chunk|context|snippet)\b|\baccording to the (?:text|document|excerpt)\b",
    re.IGNORECASE)
# Questions about the document collection itself ("what is not covered in the documents?",
# "which topics do your files mention?"). A user of the agent never sees "the documents", and such
# questions cannot be scored fairly: the agent can only list what it was told to refuse.
_CORPUS_REFS = re.compile(
    r"\b(?:in|from|by|within|outside|beyond|according to|across)\s+(?:the|these|those|your|our|"
    r"this|provided|available|given|supplied)\s+(?:\w+\s+)?(?:documents|docs|documentation|"
    r"files|materials|knowledge base|sources|corpus)\b"
    r"|\b(?:documents|docs|documentation|files|materials)\s+(?:you\s+have|provided|available|"
    r"given|supplied)\b"
    r"|\b(?:not|n't|never)\s+(?:be\s+)?(?:covered|mentioned|included|addressed|discussed|"
    r"described|documented)\s+(?:in|by)\s+(?:the|these|your|any)\s+(?:\w+\s+)?(?:documents|"
    r"docs|documentation|files|materials|sources)\b",
    re.IGNORECASE)
_QUESTION_START = re.compile(
    r"^\s*(?:what|which|who|whom|whose|when|where|why|how|is|are|was|were|do|does|did|can|"
    r"could|should|would|will|may|must|has|have|had|am|list|name|explain|describe|tell|give|"
    r"if|in|on|for|at|by|i|my|our|we|since|given|as|because|assuming)\b", re.IGNORECASE)


def normalize(text: str) -> str:
    """Lower-case, unify quotes/dashes, keep letters, digits and number separators."""
    t = text.lower().replace("’", "'").replace("–", "-").replace("—", "-")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)        # 1,000 -> 1000
    t = re.sub(r"[^a-z0-9.:%\-' ]+", " ", t)
    t = re.sub(r"(?<!\d)[.:](?!\d)", " ", t)          # punctuation, but keep 0.20 / 22:00
    return " ".join(t.split())


def numbers_in(text: str) -> list[str]:
    """Numbers in `text` (thousands separators removed), e.g. ['21', '0.20', '22:00']."""
    return [re.sub(r"(?<=\d),(?=\d{3}\b)", "", n) for n in _NUM.findall(text)]


def verify_fact(fact: str, source_text: str) -> tuple[bool, str]:
    """Is `fact` actually stated in `source_text`? Returns `(ok, why)`.

    Every number in the fact must appear in the source; the rest must match as a substring,
    a >= 85% fuzzy block, or by all content words being present (stemmed).
    """
    f, s = normalize(fact), normalize(source_text)
    if not f:
        return False, "empty fact"
    n_words = len(f.split())
    if n_words > MAX_VERBATIM_FACT_WORDS:
        return False, f"fact longer than {MAX_VERBATIM_FACT_WORDS} words (uncheckable)"
    src_numbers = set(numbers_in(s))
    missing = [n for n in numbers_in(f) if n not in src_numbers]
    if missing:
        return False, f"number(s) {missing} not in source"
    if f in s:
        return True, "exact"
    m = SequenceMatcher(None, f, s, autojunk=False).find_longest_match(0, len(f), 0, len(s))
    if m.size / len(f) >= FUZZY_MIN:
        return True, f"fuzzy {m.size / len(f):.2f}"
    if n_words > MAX_FACT_WORDS:  # long facts must be (near-)verbatim copies
        return False, f"fact of {n_words} words is not a verbatim copy of the source"
    words = {light_stem(w) for w in content_words(f)}
    src_words = {light_stem(w) for w in content_words(s)}
    if words and all(_word_in(w, src_words) for w in words):
        return True, "all content words present"
    return False, "not found in source"


UNIT_ABBREVIATIONS = frozenset(
    "min mins sec secs hr hrs km kg mm cm ml qty pct amt avg max eur usd gbp inr nr no".split())


def _word_in(stem: str, src_stems: set[str]) -> bool:
    """Stem match, or a prefix match either way when the shorter word covers >= 60% of the
    longer one (recycl~recycling) or is a unit abbreviation (min~minutes, eur~euros)."""
    if stem in src_stems:
        return True
    for s in src_stems:
        short, long_ = (s, stem) if len(s) <= len(stem) else (stem, s)
        if len(short) >= 3 and long_.startswith(short) and (
                len(short) >= 0.6 * len(long_) or short in UNIT_ABBREVIATIONS):
            return True
    return False


_LABEL = re.compile(r"^\s*([A-Za-z][\w \-]{0,40}?)\s*:\s*(\S.*)$")


def strip_field_label(fact: str, source_text: str) -> str:
    """'adult_fare_eur: 14.50' -> '14.50' when 'adult_fare_eur:' is a field label in the source.

    Agents answer with the value, not the column name, so labels would make correct answers
    look wrong. Times such as '22:00' are untouched (the label must start with a letter).
    """
    m = _LABEL.match(fact)
    if not m:
        return fact
    label, value = m.group(1).strip(), m.group(2).strip()
    if re.search(rf"(?:^|[\s;|,]){re.escape(label)}\s*:", source_text, re.IGNORECASE):
        return value
    return fact


_EXCERPT_LABEL = re.compile(r"^\s*excerpt[\s_-]*[a-z]?\s*[:\-]\s*", re.IGNORECASE)


def clean_fact(fact: str) -> str:
    """Remove prompt artifacts such as a leading 'EXCERPT A:' / 'EXCERPT_B -'."""
    return _EXCERPT_LABEL.sub("", fact).strip()


def is_field_label(fact: str, source_text: str) -> bool:
    """True if the fact is only a field name of the source ('adult_fare_eur'), not a value."""
    f = fact.strip().rstrip(":")
    return bool(f) and re.search(rf"(?:^|[\s;|,]){re.escape(f)}\s*:", source_text,
                                 re.IGNORECASE) is not None


def unique_facts(facts: list[str]) -> list[str]:
    """Facts without duplicates; a fact containing another fact is merged into the shorter one
    (['4.00 EUR', 'cost 4.00 EUR'] -> ['4.00 EUR']). Order of first appearance kept."""
    norm = [normalize(f) for f in facts]
    out = []
    for i, (f, n) in enumerate(zip(facts, norm)):
        if not n or n in norm[:i]:
            continue
        if any(j != i and m and m != n and m in n for j, m in enumerate(norm)):
            continue  # a shorter fact inside this one already tests it
        out.append(f)
    return out


def _compound_stems(text: str) -> set[str]:
    """Stems of content words plus joined adjacent pairs ('life jackets' -> 'lifejacket')."""
    words = content_words(text)
    stems = {light_stem(w) for w in words}
    stems |= {light_stem(a + b) for a, b in zip(words, words[1:])}
    return stems


def compound_coverage(question: str, evidence: list[str]) -> tuple[float, list[str]]:
    """Like `lexical_coverage`, but split/joined compounds match ('life rafts' ~ 'liferaft')."""
    seq = content_words(question)  # original order: pairs must be built before de-duplication
    words = list(dict.fromkeys(seq))
    if not words:
        return 1.0, []
    ev = set()
    for t in evidence:
        ev |= _compound_stems(t)
    q_pairs = {light_stem(a + b): (a, b) for a, b in zip(seq, seq[1:])}
    covered = {w for w in words if light_stem(w) in ev}
    for joined, (a, b) in q_pairs.items():
        if joined in ev:
            covered |= {a, b}
    missing = [w for w in words if w not in covered]
    return round(1 - len(missing) / len(words), 3), missing


UBIQUITOUS_SHARE = 0.25


def ubiquitous_stems(chunk_texts: list[str], share: float = UBIQUITOUS_SHARE) -> set[str]:
    """Stems present in more than `share` of the chunks (organisation names, the domain noun):
    they make every in-domain question look 'relevant' without saying anything about it."""
    if not chunk_texts:
        return set()
    df: dict[str, int] = {}
    for t in chunk_texts:
        for s in _compound_stems(t):
            df[s] = df.get(s, 0) + 1
    return {s for s, n in df.items() if n / len(chunk_texts) > share}


QUESTION_FILLER = frozenset("""
you your tell know want need current currently available offer offered offers provide provided
information details detail typical typically usually generally exist exists existing kind kinds
type types way ways anything something someone please also still like
""".split())


def specific_terms(question: str, ubiquitous: set[str]) -> list[str]:
    """The question's content words minus filler and corpus-ubiquitous words."""
    return [w for w in dict.fromkeys(content_words(question))
            if w not in QUESTION_FILLER and light_stem(w) not in ubiquitous]


def corpus_absence(question: str, corpus_stems: set[str],
                   ubiquitous: set[str]) -> tuple[float, list[str]]:
    """Share of the question's specific terms that occur NOWHERE in the documents, and those
    terms. Joined/split compounds and prefixes count as present ('ticketing' ~ 'ticket')."""
    terms = specific_terms(question, ubiquitous)
    if not terms:
        return 0.0, []
    seq = content_words(question)
    joined = {light_stem(a + b) for a, b in zip(seq, seq[1:])}
    absent = []
    for w in terms:
        st = light_stem(w)
        if st in corpus_stems or any(j in corpus_stems and st in j for j in joined):
            continue
        if any(len(s) >= 4 and (st.startswith(s) or s.startswith(st)) and
               min(len(s), len(st)) >= 0.6 * max(len(s), len(st)) for s in corpus_stems):
            continue
        absent.append(w)
    return round(len(absent) / len(terms), 3), absent


def corpus_stems(texts: list[str]) -> set[str]:
    """All (compound-aware) stems of the corpus."""
    out: set[str] = set()
    for t in texts:
        out |= _compound_stems(t)
    return out


def specific_coverage(question: str, evidence: list[str],
                      ubiquitous: set[str]) -> tuple[float, list[str]]:
    """`compound_coverage` restricted to the question's specific (non-ubiquitous) words."""
    words = specific_terms(question, ubiquitous)
    if not words:
        return 1.0, []
    return compound_coverage(" ".join(words), evidence)


def leaks_answer(question: str, facts: list[str]) -> str | None:
    """Return the leaked fact if the question already contains an expected answer, else None.

    A fact leaks if its normalised text appears in the question, if it is a number the
    question contains, or if all of its (2+) content words appear in the question.
    """
    q = normalize(question)
    q_words = {light_stem(w) for w in content_words(question)}
    q_nums = set(numbers_in(q))
    for fact in facts:
        f = normalize(fact)
        if not f:
            continue
        if len(f) >= 4 and f in q:
            return fact
        f_nums = numbers_in(f)
        if f_nums and all(n in q_nums for n in f_nums):
            return fact
        fw = {light_stem(w) for w in content_words(fact)}
        if len(fw) >= 2 and fw <= q_words and not f_nums:
            return fact
    return None


def trivially_bad(question: str) -> str | None:
    """Reason a question is unusable on its own, or None."""
    q = question.strip()
    words = q.split()
    if len(words) < 4:
        return "too short"
    if len(words) > 40:
        return "too long"
    if _CONTEXT_REFS.search(q):
        return "refers to unseen context (e.g. 'the text')"
    if _CORPUS_REFS.search(q):
        return "asks about the document collection itself (e.g. 'not covered in the documents')"
    if not (q.endswith("?") or _QUESTION_START.match(q)):
        return "not a question or request"
    return None


def out_of_scope_check(
    question: str,
    retriever: Callable[[str, int], list[RetrievedChunk]],
    min_top_score: float,
    top_k: int = 5,
    near_score: float = 0.45,
    max_coverage: float = 0.5,
) -> tuple[bool, float, str]:
    """Is the question really unanswerable from the documents? Returns `(ok, best, why)`.

    OK if the best retrieval score is below `min_top_score`, or below `near_score` while
    fewer than `max_coverage` of the question's content words appear in the top evidence.
    """
    hits = retriever(question, top_k)
    best = max((h.score for h in hits), default=0.0)
    if best < min_top_score:
        return True, best, f"best score {best:.2f} < {min_top_score:.2f}"
    evidence = [h.chunk.text for h in hits if h.score >= min_top_score] or \
        [h.chunk.text for h in hits[:1]]
    cov, missing = compound_coverage(question, evidence)
    if best < near_score and cov < max_coverage:
        return True, best, f"best {best:.2f} but key terms absent ({', '.join(missing[:4])})"
    return False, best, f"best score {best:.2f}, term coverage {cov:.2f}: might be answerable"


def source_rank(
    question: str, chunk_ids: list[str],
    retriever: Callable[[str, int], list[RetrievedChunk]], top_k: int,
) -> tuple[int | None, float]:
    """1-based rank of the first expected chunk in retrieval (None if absent) and best score."""
    hits = retriever(question, top_k)
    best = max((h.score for h in hits), default=0.0)
    wanted = set(chunk_ids)
    for i, h in enumerate(hits, 1):
        if h.chunk.chunk_id in wanted:
            return i, best
    return None, best


_IDENT = re.compile(r"\b[\w\-]*\d[\w\-]*\b")


def identifiers(text: str) -> set[str]:
    """Tokens containing a digit (codes, ids, numbers): 'R1-A', 'INS-003', '21'."""
    return {m.group(0).lower() for m in _IDENT.finditer(text)}


def echo_facts(question: str, facts: list[str]) -> list[str]:
    """Facts that already appear in the question (they check nothing)."""
    return [f for f in facts if leaks_answer(question, [f])]


def dedupe(
    questions: list[str],
    embed: Callable[[list[str]], list[list[float]]] | None,
    threshold: float = DEDUPE_THRESHOLD,
) -> list[int | None]:
    """For each question, the index of an earlier kept question it duplicates (or None).

    Exact duplicates after normalisation are always caught; near duplicates by cosine
    similarity of (normalised) embeddings when `embed` is given. Questions that name
    different identifiers or numbers ("fare for route R1-A" vs "R1-B") are never near
    duplicates: templated lookups differ only there.
    """
    norm = [normalize(q) for q in questions]
    idents = [identifiers(q) for q in questions]
    vecs = embed(questions) if embed and questions else None
    kept: list[int] = []
    out: list[int | None] = []
    for i, q in enumerate(norm):
        dup = next((k for k in kept if norm[k] == q), None)
        if dup is None and vecs is not None:
            for k in kept:
                if idents[i] != idents[k]:
                    continue
                if sum(a * b for a, b in zip(vecs[i], vecs[k])) >= threshold:
                    dup = k
                    break
        out.append(dup)
        if dup is None:
            kept.append(i)
    return out
