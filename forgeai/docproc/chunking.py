"""Deterministic chunking strategies driven by `ChunkingParams`.

Every chunk is an exact slice of its parent document (`doc.text[char_start:char_end]`),
so offsets are verifiable and citations can point back to the original text.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from forgeai.docproc.models import Chunk, Document
from forgeai.schemas.agent_config import ChunkingParams

_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t#]*$", re.MULTILINE)
_BLOCK_RE = re.compile(r"[^\n]*\S[^\n]*(?:\n[^\n]*\S[^\n]*)*")  # runs of non-blank lines
_LINE_RE = re.compile(r"[^\n]*\S[^\n]*")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class _Unit:
    """A span of text treated as indivisible by the packer (paragraph, sentence or row)."""

    start: int
    end: int
    is_heading: bool = False

    @property
    def length(self) -> int:
        return self.end - self.start


def find_headings(text: str) -> list[tuple[int, str]]:
    """Return `(offset, title)` for every markdown-style heading line in `text`."""
    return [(m.start(), m.group(1).strip()) for m in _HEADING_RE.finditer(text)]


def section_at(headings: list[tuple[int, str]], pos: int) -> str | None:
    """Title of the last heading at or before `pos`, or None."""
    title = None
    for off, t in headings:
        if off > pos:
            break
        title = t
    return title


def fixed_spans(start: int, end: int, size: int, overlap: int) -> list[tuple[int, int]]:
    """Character windows over `[start, end)`: width `size`, consecutive windows share `overlap`."""
    spans: list[tuple[int, int]] = []
    step = size - overlap
    s = start
    while s < end:
        e = min(s + size, end)
        spans.append((s, e))
        if e == end:
            break
        s += step
    return spans


def _pack(units: list[_Unit], size: int, overlap: int) -> list[tuple[int, int]]:
    """Greedily pack units into spans of at most `size` chars.

    Units longer than `size` are split with `fixed_spans`. A heading unit always starts a
    new span. When a span is closed because it is full, the next span re-uses trailing
    units of the closed one totalling at most `overlap` characters (never all of them).
    """
    spans: list[tuple[int, int]] = []
    cur: list[_Unit] = []

    def flush() -> None:
        if cur:
            spans.append((cur[0].start, cur[-1].end))

    for u in units:
        if u.length > size:
            flush()
            cur = []
            spans.extend(fixed_spans(u.start, u.end, size, overlap))
            continue
        if cur and u.is_heading:
            flush()
            cur = []
        elif cur and u.end - cur[0].start > size:
            flush()
            carry: list[_Unit] = []
            for prev in reversed(cur[1:]):  # never carry the whole previous span
                if cur[-1].end - prev.start > overlap or u.end - prev.start > size:
                    break
                carry.insert(0, prev)
            cur = carry
        cur.append(u)
    flush()
    return spans


def _paragraph_units(text: str) -> list[_Unit]:
    return [
        _Unit(m.start(), m.end(), is_heading=text.startswith("#", m.start()))
        for m in _BLOCK_RE.finditer(text)
    ]


def _sentence_units(text: str) -> list[_Unit]:
    units: list[_Unit] = []
    for line in _LINE_RE.finditer(text):
        ls, le = line.start(), line.end()
        if text.startswith("#", ls):
            units.append(_Unit(ls, le, is_heading=True))
            continue
        pos = ls
        for sep in _SENT_SPLIT_RE.finditer(text, ls, le):
            units.append(_Unit(pos, sep.start()))
            pos = sep.end()
        if pos < le:
            units.append(_Unit(pos, le))
    return units


def _line_units(text: str) -> list[_Unit]:
    return [_Unit(m.start(), m.end()) for m in _LINE_RE.finditer(text)]


def make_chunk_id(doc: Document, start: int, end: int) -> str:
    """Deterministic, human-readable chunk id: `<file-stem>-<10 hex digest>`."""
    key = f"{doc.source}|{doc.page}|{doc.meta.get('row_start', '')}|{start}|{end}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    stem = re.sub(r"[^A-Za-z0-9]+", "_", PurePosixPath(doc.source).stem)[:32].strip("_") or "doc"
    return f"{stem}-{digest}"


def chunk_spans(doc: Document, params: ChunkingParams) -> list[tuple[int, int]]:
    """Compute chunk `(start, end)` offsets for one document.

    CSV row-group documents are always packed row-by-row (rows are never split and never
    overlap), whatever the strategy, because a half row is useless to retrieval.
    """
    text = doc.text
    size, overlap = params.chunk_size, params.chunk_overlap
    if doc.file_type == "csv":
        return _pack(_line_units(text), size, 0)
    if params.strategy == "fixed":
        return fixed_spans(0, len(text), size, overlap)
    if params.strategy == "sentence_window":
        return _pack(_sentence_units(text), size, overlap)
    return _pack(_paragraph_units(text), size, overlap)


def chunk_document(doc: Document, params: ChunkingParams) -> list[Chunk]:
    """Split one document into chunks with provenance metadata. Whitespace-only spans are dropped."""
    headings = find_headings(doc.text)
    chunks: list[Chunk] = []
    for start, end in chunk_spans(doc, params):
        piece = doc.text[start:end]
        if not piece.strip():
            continue
        chunks.append(Chunk(
            chunk_id=make_chunk_id(doc, start, end),
            text=piece,
            source=doc.source,
            file_type=doc.file_type,
            page=doc.page,
            section=section_at(headings, start),
            char_start=start,
            char_end=end,
            meta=dict(doc.meta),
        ))
    return chunks


def chunk_documents(docs: list[Document], params: ChunkingParams) -> list[Chunk]:
    """Chunk many documents, preserving input order. Chunk ids are guaranteed unique."""
    out: list[Chunk] = []
    seen: dict[str, int] = {}
    for d in docs:
        for c in chunk_document(d, params):
            n = seen.get(c.chunk_id, 0)
            seen[c.chunk_id] = n + 1
            if n:  # identical provenance twice (e.g. duplicate documents): disambiguate
                c = c.model_copy(update={"chunk_id": f"{c.chunk_id}-{n + 1}"})
            out.append(c)
    return out
