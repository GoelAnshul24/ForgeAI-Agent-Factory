"""Resolve overlaps between must-refuse and must-answer topics.

Refuse topics come from two sources with different authority:
  - **absolute**: moved to must_refuse by the groundability guard because the documents do not
    cover them. Always refused, never overridden.
  - **policy**: broad categories written by the requirements writer or assumed in --auto mode
    ("financial matters", "personal matters"). These are weaker than the post-groundability
    must_answer_topics, which passed an evidence check.

Rule: an answer topic takes precedence over an overlapping policy refuse topic. Detection only
makes the carve-outs explicit and reportable; the system prompt also states the precedence
rule generally, so an overlap that detection misses is still resolved. A false-positive carve-out
is harmless: it only lets the agent answer a topic it was supposed to answer anyway.

Calibration (MiniLM, topic phrases): real overlaps scored 0.26-0.33 (e.g. "financial matters"
vs "instruments in stock and their costs" 0.31, "medical advice" vs "sick leave" 0.26), unrelated
pairs up to 0.25 -> threshold 0.25, plus shared content words.
"""

from __future__ import annotations

import logging
from typing import Callable

from forgeai.intake.groundability import content_words, light_stem
from forgeai.schemas.agent_config import TopicConflict
from forgeai.schemas.requirements import Requirements

logger = logging.getLogger(__name__)

SEMANTIC_THRESHOLD = 0.25
Similarity = Callable[[list[str], list[str]], list[list[float]]]


def split_refuse_topics(req: Requirements) -> tuple[list[str], list[str]]:
    """Return `(absolute, policy)` refuse topics.

    Absolute = flagged unsupported by the guard or given a guard reason in `refuse_reasons`.
    """
    guard = {t.lower() for t in req.unsupported_topics()} | {t.lower() for t in req.refuse_reasons}
    absolute = [t for t in req.must_refuse_topics if t.lower() in guard]
    policy = [t for t in req.must_refuse_topics if t.lower() not in guard]
    return absolute, policy


def embedding_similarity(a: list[str], b: list[str]) -> list[list[float]]:
    """Cosine similarity matrix with the project's (cached, lazy) embedding model."""
    from forgeai.docproc.indexer import get_embedder

    emb = get_embedder()
    va, vb = emb.embed(a), emb.embed(b)
    return [[sum(x * y for x, y in zip(u, v)) for v in vb] for u in va]


def _shared_terms(x: str, y: str) -> list[str]:
    sx = {light_stem(w): w for w in content_words(x)}
    sy = {light_stem(w) for w in content_words(y)}
    return sorted(sx[s] for s in sx.keys() & sy)


def detect_conflicts(
    policy_refuse: list[str],
    answer_topics: list[str],
    similarity: Similarity | None = None,
    threshold: float = SEMANTIC_THRESHOLD,
) -> tuple[list[TopicConflict], list[str]]:
    """Find (policy refuse topic, answer topic) overlaps. Returns `(conflicts, warnings)`.

    `similarity` defaults to the embedding model; if it fails, only shared terms are used.
    """
    warnings: list[str] = []
    if not policy_refuse or not answer_topics:
        return [], warnings
    sim = similarity or embedding_similarity
    matrix: list[list[float]] | None
    try:
        matrix = sim(policy_refuse, answer_topics)
    except Exception as exc:  # noqa: BLE001 - detection is best effort; precedence rule still holds
        logger.warning("Semantic conflict detection unavailable: %s", exc)
        warnings.append(f"semantic conflict detection unavailable ({type(exc).__name__}); "
                        "shared-term detection only")
        matrix = None
    conflicts: list[TopicConflict] = []
    for i, r in enumerate(policy_refuse):
        for j, a in enumerate(answer_topics):
            if _shared_terms(r, a):
                conflicts.append(TopicConflict(refuse_topic=r, answer_topic=a, method="shared_terms"))
            elif matrix is not None and matrix[i][j] >= threshold:
                conflicts.append(TopicConflict(refuse_topic=r, answer_topic=a, method="semantic",
                                               score=round(matrix[i][j], 3)))
    return conflicts, warnings


def exceptions_from(conflicts: list[TopicConflict]) -> dict[str, list[str]]:
    """Group conflicts into `{refuse_topic: [answer topics carved out]}`."""
    out: dict[str, list[str]] = {}
    for c in conflicts:
        lst = out.setdefault(c.refuse_topic, [])
        if c.answer_topic not in lst:
            lst.append(c.answer_topic)
    return out
