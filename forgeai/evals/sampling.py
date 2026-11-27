"""Deterministic, stratified chunk sampling for eval generation."""

from __future__ import annotations

import random
import re
from collections import OrderedDict
from typing import Callable

from forgeai.docproc.models import Chunk, RetrievedChunk

MIN_CHUNK_CHARS = 80
MAX_USES_PER_CHUNK = 2
_HEADING_ONLY = re.compile(r"^\s*#.*$")


def usable_chunks(chunks: list[Chunk]) -> list[Chunk]:
    """Chunks worth writing questions about: no CSV schema summaries, no near-empty chunks."""
    out = []
    for c in chunks:
        if c.meta.get("table_schema"):
            continue
        body = "\n".join(l for l in c.text.splitlines() if not _HEADING_ONLY.match(l)).strip()
        if len(body) >= MIN_CHUNK_CHARS:
            out.append(c)
    return out


class StratifiedSampler:
    """Round-robin over sources (shuffled per source with a seed), so no document dominates.

    A chunk may be handed out at most `max_uses` times in total (across rounds); callers can
    check `uses(chunk_id)` to tell the LLM which questions were already asked about it.
    """

    def __init__(self, chunks: list[Chunk], seed: int = 7, max_uses: int = MAX_USES_PER_CHUNK,
                 predicate: Callable[[Chunk], bool] | None = None) -> None:
        """Group `chunks` (optionally filtered by `predicate`) by source."""
        rng = random.Random(seed)
        groups: "OrderedDict[str, list[Chunk]]" = OrderedDict()
        for c in chunks:
            if predicate is None or predicate(c):
                groups.setdefault(c.source, []).append(c)
        for lst in groups.values():
            rng.shuffle(lst)
        self.groups = groups
        self.max_uses = max_uses
        self._uses: dict[str, int] = {}
        self._cursor = {s: 0 for s in groups}
        self._source_order = list(groups)
        rng.shuffle(self._source_order)
        self._next_source = 0

    def uses(self, chunk_id: str) -> int:
        """How many times `chunk_id` was handed out."""
        return self._uses.get(chunk_id, 0)

    @property
    def sources(self) -> list[str]:
        """Sources that have at least one eligible chunk."""
        return list(self.groups)

    def take(self, n: int) -> list[Chunk]:
        """Up to `n` chunks, cycling across sources; fresh chunks first, then reuse."""
        out: list[Chunk] = []
        for allowed_uses in range(1, self.max_uses + 1):  # pass 1: unused chunks; pass 2: reuse
            progress = True
            while len(out) < n and progress:
                progress = False
                for _ in range(len(self._source_order)):
                    if len(out) >= n:
                        break
                    src = self._source_order[self._next_source % len(self._source_order)]
                    self._next_source += 1
                    pick = self._next_from(src, allowed_uses)
                    if pick is not None:
                        out.append(pick)
                        progress = True
        return out

    def _next_from(self, source: str, allowed_uses: int) -> Chunk | None:
        lst = self.groups[source]
        for _ in range(len(lst)):
            c = lst[self._cursor[source] % len(lst)]
            self._cursor[source] += 1
            if self._uses.get(c.chunk_id, 0) < allowed_uses:
                self._uses[c.chunk_id] = self._uses.get(c.chunk_id, 0) + 1
                return c
        return None


def partner_chunk(
    anchor: Chunk,
    candidates: list[Chunk],
    retriever: Callable[[str, int], list[RetrievedChunk]] | None,
    top_k: int = 8,
) -> Chunk | None:
    """The most related chunk from a DIFFERENT source (for cross-document cases).

    Uses retrieval on the anchor's text; falls back to the first candidate from another
    source if retrieval finds none. Returns None when no other source exists.
    """
    others = {c.chunk_id: c for c in candidates if c.source != anchor.source}
    if not others:
        return None
    if retriever is not None:
        for h in retriever(anchor.text[:500], top_k):
            if h.chunk.chunk_id in others:
                return others[h.chunk.chunk_id]
            if h.chunk.source != anchor.source:
                match = next((c for c in others.values() if c.text == h.chunk.text), None)
                if match:
                    return match
    return next(iter(others.values()))
