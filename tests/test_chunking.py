"""Chunking strategies: exact offsets, overlap correctness, no empty chunks, headings."""

from __future__ import annotations

import pytest

from forgeai.docproc.chunking import chunk_document, chunk_documents, fixed_spans
from forgeai.docproc.models import Document
from forgeai.schemas.agent_config import ChunkingParams

STRATEGIES = ["fixed", "paragraph", "sentence_window"]


def _doc(text: str, ftype: str = "md", **kw) -> Document:
    return Document(source="folder/sample.md", file_type=ftype, text=text, **kw)


def _long_text() -> str:
    paras = []
    for i in range(12):
        paras.append(f"## Section {i}" if i % 4 == 0 else
                     " ".join(f"Sentence {i}.{j} talks about item {j} in detail." for j in range(6)))
    return "\n\n".join(paras)


def test_fixed_spans_overlap_exact() -> None:
    spans = fixed_spans(0, 1000, 300, 50)
    assert spans[0] == (0, 300)
    for (s1, e1), (s2, _) in zip(spans, spans[1:]):
        assert e1 - s2 == 50
    assert spans[-1][1] == 1000


def test_fixed_chunks_overlap_text() -> None:
    doc = _doc("abcdefghij" * 50)
    chunks = chunk_document(doc, ChunkingParams(strategy="fixed", chunk_size=120, chunk_overlap=20))
    for a, b in zip(chunks, chunks[1:]):
        assert a.text[-20:] == b.text[:20]
        assert b.char_start == a.char_end - 20


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_offsets_exact_no_empty_and_bounded(strategy: str) -> None:
    doc = _doc(_long_text())
    params = ChunkingParams(strategy=strategy, chunk_size=200, chunk_overlap=60)
    chunks = chunk_document(doc, params)
    assert chunks
    for c in chunks:
        assert c.text.strip()
        assert doc.text[c.char_start:c.char_end] == c.text
        assert len(c.text) <= params.chunk_size
        assert c.source == "folder/sample.md"
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    covered = "".join(doc.text[c.char_start:c.char_end] for c in chunks)
    for word in ("Sentence 11.5", "Section 8"):  # nothing lost
        assert word in covered


@pytest.mark.parametrize("strategy", ["paragraph", "sentence_window"])
def test_packed_overlap_is_whole_units_and_bounded(strategy: str) -> None:
    doc = _doc(" ".join(f"Fact number {i} is recorded here." for i in range(40)))
    chunks = chunk_document(doc, ChunkingParams(strategy=strategy, chunk_size=150,
                                                chunk_overlap=70))
    assert len(chunks) > 2
    for a, b in zip(chunks, chunks[1:]):
        assert b.char_start > a.char_start  # always progresses
        shared = max(0, a.char_end - b.char_start)
        assert shared <= 70
    if strategy == "sentence_window":
        assert any(a.char_end > b.char_start for a, b in zip(chunks, chunks[1:]))
        assert all(c.text.endswith(".") for c in chunks)


def test_sections_detected() -> None:
    doc = _doc("# Title\n\nIntro text here.\n\n## Water\n\nTanks are tested daily.")
    chunks = chunk_document(doc, ChunkingParams(strategy="paragraph", chunk_size=100,
                                                chunk_overlap=0))
    assert [c.section for c in chunks] == ["Title", "Water"]
    assert chunks[1].text.startswith("## Water")


def test_no_section_when_no_headings_and_page_kept() -> None:
    doc = _doc("Plain text only.", ftype="pdf", page=3)
    (c,) = chunk_document(doc, ChunkingParams())
    assert c.section is None and c.page == 3


def test_csv_rows_never_split_or_overlapped() -> None:
    rows = "\n".join(f"id: {i}; name: item number {i}; qty: {i * 3}" for i in range(30))
    doc = _doc(rows, ftype="csv", meta={"row_start": 1, "row_end": 30})
    chunks = chunk_document(doc, ChunkingParams(strategy="fixed", chunk_size=200, chunk_overlap=50))
    for c in chunks:
        assert all(line.startswith("id: ") for line in c.text.split("\n"))
        assert c.meta == {"row_start": 1, "row_end": 30}
    for a, b in zip(chunks, chunks[1:]):
        assert b.char_start > a.char_end


def test_whitespace_document_yields_nothing() -> None:
    for s in STRATEGIES:
        assert chunk_document(_doc("   \n\n  "), ChunkingParams(strategy=s)) == []


def test_ids_deterministic_and_unique_across_duplicates() -> None:
    d = _doc("Same text.")
    a = chunk_documents([d, d], ChunkingParams())
    b = chunk_documents([d, d], ChunkingParams())
    assert [c.chunk_id for c in a] == [c.chunk_id for c in b]
    assert len({c.chunk_id for c in a}) == 2


def test_invalid_params_rejected() -> None:
    with pytest.raises(ValueError):
        ChunkingParams(strategy="semantic")
