"""Indexing and retrieval with the real embedding model and an in-memory Chroma client.

The embedding model is loaded once per test session. If it cannot be loaded (e.g. no
network on a fresh machine) these tests are skipped rather than failed.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from forgeai.docproc.indexer import (
    build_index,
    collection_info,
    collection_name_for,
    delete_collection,
    get_client,
    get_embedder,
    retrieve,
)
from forgeai.docproc.loaders import load_folder
from forgeai.schemas.agent_config import ChunkingParams

FIXTURES = Path(__file__).parent / "fixtures" / "docs"


@pytest.fixture(scope="session")
def embedder() -> Any:
    emb = get_embedder()
    try:
        emb.embed(["warm-up"])
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"embedding model unavailable: {exc}")
    return emb


@pytest.fixture(scope="session")
def client() -> Any:
    return get_client(ephemeral=True)


@pytest.fixture(scope="session")
def fixture_index(embedder: Any, client: Any) -> str:
    name = collection_name_for(f"test-{uuid.uuid4().hex[:8]}", "fixtures")
    docs = load_folder(FIXTURES).documents
    stats = build_index(docs, ChunkingParams(chunk_size=300, chunk_overlap=0), name,
                        client=client, embedder=embedder)
    assert stats.chunks >= 6
    return name


def _ask(q: str, name: str, client: Any, embedder: Any, **kw: Any):
    return retrieve(q, name, client=client, embedder=embedder, **kw)


@pytest.mark.parametrize("query, source, section", [
    ("How is grey water recycled?", "station_handbook.md", "Water Recycling"),
    ("When does the backup generator start?", "station_handbook.md", "Power Systems"),
    ("Can I bring my dog or a drone?", "visitor_guide.md", "Arrival"),
    ("How much does the salinity probe cost?", "instruments.csv", None),
])
def test_known_query_returns_expected_source(fixture_index: str, client: Any, embedder: Any,
                                             query: str, source: str, section: str | None) -> None:
    hits = _ask(query, fixture_index, client, embedder, top_k=3)
    assert hits[0].chunk.source == source
    if section:
        assert hits[0].chunk.section == section
    assert hits == sorted(hits, key=lambda h: h.score, reverse=True)


def test_top_k_and_min_score(fixture_index: str, client: Any, embedder: Any) -> None:
    assert len(_ask("supply ship", fixture_index, client, embedder, top_k=2)) == 2
    hits = _ask("supply ship", fixture_index, client, embedder, top_k=10, min_score=0.99)
    assert hits == []


def test_csv_metadata_roundtrip(fixture_index: str, client: Any, embedder: Any) -> None:
    hits = _ask("barometer stock", fixture_index, client, embedder, top_k=3)
    assert hits[0].chunk.file_type == "csv"
    metas = [h.chunk.meta for h in hits if h.chunk.source == "instruments.csv"]
    assert {"row_start": 1, "row_end": 5} in metas or {"table_schema": True} in metas


def test_csv_schema_chunk_makes_tables_findable(fixture_index: str, client: Any,
                                                embedder: Any) -> None:
    hit = _ask("instrument prices", fixture_index, client, embedder, top_k=1)[0]
    assert hit.chunk.source == "instruments.csv" and hit.score >= 0.45


def test_collection_metadata(fixture_index: str, client: Any) -> None:
    info = collection_info(fixture_index, client=client)
    assert info["count"] >= 6
    assert info["metadata"]["chunking"]["chunk_size"] == 300


def test_runs_are_isolated_and_deletable(embedder: Any, client: Any) -> None:
    docs = load_folder(FIXTURES).documents
    a = collection_name_for("iso-a", "x")
    b = collection_name_for("iso-b", "x")
    build_index([d for d in docs if d.source == "visitor_guide.md"], ChunkingParams(), a,
                client=client, embedder=embedder)
    build_index([d for d in docs if d.source == "station_handbook.md"], ChunkingParams(), b,
                client=client, embedder=embedder)
    assert {h.chunk.source for h in _ask("water", a, client, embedder, top_k=10)} == {
        "visitor_guide.md"}
    assert delete_collection(a, client) is True
    assert delete_collection(a, client) is False
    with pytest.raises(KeyError):
        _ask("water", a, client, embedder)
    delete_collection(b, client)


def test_rebuild_replaces_contents(embedder: Any, client: Any) -> None:
    docs = load_folder(FIXTURES).documents
    name = collection_name_for("rebuild", "x")
    build_index(docs, ChunkingParams(), name, client=client, embedder=embedder)
    build_index(docs[:1], ChunkingParams(), name, client=client, embedder=embedder)
    assert collection_info(name, client=client)["count"] == 1
    delete_collection(name, client)


@pytest.mark.parametrize("run_id, agent", [
    ("r1", "agent"), ("weird id/with spaces!", "Name"), ("x" * 100, "y" * 50), ("", ""),
])
def test_collection_names_valid(run_id: str, agent: str) -> None:
    import re

    name = collection_name_for(run_id, agent)
    assert 3 <= len(name) <= 63
    assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]", name)
    assert collection_name_for(run_id, agent) == name
