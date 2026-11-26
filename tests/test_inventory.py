"""Folder inventory (with a scripted LLM, no network) and the prompt loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from forgeai.docproc.inventory import build_inventory, sample_chunks
from forgeai.docproc.models import Chunk
from forgeai.prompts import PromptError, load_prompt, prompt_id, render

FIXTURES = Path(__file__).parent / "fixtures" / "docs"
_SUMMARY = '{"summary": "Covers a topic.", "topics": ["topic a", "topic b"]}'


def test_inventory_without_llm() -> None:
    inv = build_inventory(FIXTURES)
    assert inv.by_type == {"csv": 1, "md": 2}
    csv = next(f for f in inv.files if f.file_type == "csv")
    assert csv.csv_columns[:2] == ["item_id", "name"] and csv.csv_row_count == 5
    assert all(f.chunk_count >= 1 and f.summary is None for f in inv.files)
    assert inv.total_chunks == sum(f.chunk_count for f in inv.files)
    assert inv.summary_prompt is None
    text = inv.to_text()
    assert "instruments.csv" in text and "columns (5 rows)" in text


def test_inventory_with_llm_summaries(scripted) -> None:
    llm = scripted([_SUMMARY] * 3)
    inv = build_inventory(FIXTURES, llm=llm)
    assert all(f.summary == "Covers a topic." and f.topics == ["topic a", "topic b"]
               for f in inv.files)
    assert inv.summary_prompt == "doc_summary.v1"
    first_prompt = llm.requests[0][-1]["content"]
    assert "instruments.csv" in first_prompt and "columns: item_id" in first_prompt


def test_inventory_survives_llm_failure(scripted) -> None:
    llm = scripted(["garbage"] * 3 + [_SUMMARY] * 2)  # first file exhausts its 3 retries
    inv = build_inventory(FIXTURES, llm=llm)
    assert inv.files[0].summary is None
    assert "topic summary unavailable" in inv.files[0].warnings[0]
    assert inv.files[1].summary == "Covers a topic."


def test_sample_chunks_even_and_deterministic() -> None:
    chunks = [Chunk(chunk_id=str(i), text=f"t{i}", source="s", file_type="txt",
                    char_start=0, char_end=1) for i in range(10)]
    assert [c.chunk_id for c in sample_chunks(chunks, 4)] == ["0", "3", "6", "9"]
    assert len(sample_chunks(chunks[:2], 4)) == 2


def test_prompt_loader() -> None:
    assert prompt_id("doc_summary") == "doc_summary.v1"
    text = load_prompt("doc_summary", source="a.md", file_type="md", extra="", excerpts="X")
    assert "a.md" in text and "{{" not in text
    with pytest.raises(PromptError):
        load_prompt("doc_summary", source="a.md")
    with pytest.raises(PromptError):
        load_prompt("does_not_exist")
    assert render("{{ a }}-{{b}}", a=1, b=2) == "1-2"
