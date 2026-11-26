"""Embedding + ChromaDB vector index, namespaced per run/agent.

The embedding model is loaded lazily on first use and cached per process, so importing
this module (or running tests that do not embed) costs nothing.
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from forgeai.config import get_settings
from forgeai.docproc.chunking import chunk_documents
from forgeai.docproc.models import Chunk, Document, RetrievedChunk
from forgeai.schemas.agent_config import ChunkingParams

logger = logging.getLogger(__name__)

_BATCH = 256


class Embedder(Protocol):
    """Anything that turns texts into L2-normalised vectors."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts."""
        ...


class SentenceTransformerEmbedder:
    """`Embedder` backed by sentence-transformers; the model loads on first `embed` call."""

    def __init__(self, model_name: str) -> None:
        """Remember `model_name`; nothing is downloaded or loaded yet."""
        self.model_name = model_name
        self._model: Any = None

    def _load(self) -> Any:
        """Load the model from the local cache if possible, else download it once.

        Trying the cache first keeps runs fast and lets them work offline once the model
        has been downloaded.
        """
        import os

        for var in ("HF_HUB_DISABLE_SYMLINKS_WARNING", "HF_HUB_DISABLE_PROGRESS_BARS"):
            os.environ.setdefault(var, "1")
        os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
        logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
        from sentence_transformers import SentenceTransformer  # heavy import, deferred

        logger.info("Loading embedding model %s", self.model_name)
        try:
            return SentenceTransformer(self.model_name, device="cpu", local_files_only=True)
        except Exception:  # noqa: BLE001 - not cached yet: download
            logger.info("Embedding model not cached; downloading %s", self.model_name)
            return SentenceTransformer(self.model_name, device="cpu")

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed `texts` with normalised embeddings (cosine == dot product)."""
        if self._model is None:
            self._model = self._load()
        vecs = self._model.encode(
            texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False
        )
        return [v.tolist() for v in vecs]


@lru_cache(maxsize=4)
def get_embedder(model_name: str | None = None) -> SentenceTransformerEmbedder:
    """Process-wide cached embedder for `model_name` (default from settings)."""
    return SentenceTransformerEmbedder(model_name or get_settings().embedding_model)


@lru_cache(maxsize=4)
def _persistent_client(path: str) -> Any:
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    Path(path).mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=path, settings=ChromaSettings(anonymized_telemetry=False))


def get_client(persist_dir: str | Path | None = None, ephemeral: bool = False) -> Any:
    """Return a ChromaDB client: in-memory if `ephemeral`, else persistent at `persist_dir`."""
    if ephemeral:
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        return chromadb.EphemeralClient(settings=ChromaSettings(anonymized_telemetry=False))
    return _persistent_client(str(Path(persist_dir or get_settings().chroma_dir).resolve()))


def collection_name_for(run_id: str, agent: str = "agent") -> str:
    """Build a valid, namespaced Chroma collection name from a run id and agent name.

    Chroma requires 3-63 chars of `[A-Za-z0-9._-]`, starting and ending alphanumeric.
    """
    raw = f"forge_{run_id}_{agent}"
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._-")
    if len(name) > 63:
        import hashlib

        digest = hashlib.sha1(raw.encode()).hexdigest()[:8]
        name = f"{name[:54].rstrip('._-')}_{digest}"
    return name if len(name) >= 3 else f"{name}_col"


class IndexStats(BaseModel):
    """Summary returned by `build_index`."""

    collection_name: str
    documents: int
    chunks: int
    embedding_model: str
    chunking: ChunkingParams


def _to_meta(c: Chunk) -> dict[str, str | int | float | bool]:
    meta: dict[str, str | int | float | bool] = {
        "source": c.source,
        "file_type": c.file_type,
        "char_start": c.char_start,
        "char_end": c.char_end,
    }
    if c.page is not None:
        meta["page"] = c.page
    if c.section:
        meta["section"] = c.section
    for k, v in c.meta.items():
        meta[f"m_{k}"] = v
    return meta


def _from_meta(chunk_id: str, text: str, meta: dict[str, Any]) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        text=text,
        source=meta["source"],
        file_type=meta["file_type"],
        page=meta.get("page"),
        section=meta.get("section"),
        char_start=meta["char_start"],
        char_end=meta["char_end"],
        meta={k[2:]: v for k, v in meta.items() if k.startswith("m_")},
    )


def delete_collection(collection_name: str, client: Any = None) -> bool:
    """Delete a collection. Returns False if it did not exist."""
    client = client or get_client()
    try:
        client.delete_collection(collection_name)
        return True
    except Exception:  # noqa: BLE001 - chroma raises different types across versions
        return False


def build_index(
    documents: list[Document],
    chunking: ChunkingParams,
    collection_name: str,
    client: Any = None,
    embedder: Embedder | None = None,
) -> IndexStats:
    """Chunk, embed and store `documents` in a fresh collection (any old one is replaced).

    The chunking parameters and embedding model are stored on the collection's metadata
    so a later `retrieve` can detect a model mismatch.
    """
    client = client or get_client()
    emb = embedder or get_embedder()
    model_name = getattr(emb, "model_name", type(emb).__name__)
    delete_collection(collection_name, client)
    col = client.create_collection(
        collection_name,
        embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
        metadata={"embedding_model": model_name, "chunking": chunking.model_dump_json()},
    )
    chunks = chunk_documents(documents, chunking)
    for i in range(0, len(chunks), _BATCH):
        batch = chunks[i : i + _BATCH]
        col.add(
            ids=[c.chunk_id for c in batch],
            documents=[c.text for c in batch],
            embeddings=emb.embed([c.text for c in batch]),
            metadatas=[_to_meta(c) for c in batch],
        )
    logger.info("Indexed %d chunks from %d documents into %s", len(chunks), len(documents),
                collection_name)
    return IndexStats(collection_name=collection_name, documents=len(documents),
                      chunks=len(chunks), embedding_model=model_name, chunking=chunking)


def retrieve(
    query: str,
    collection_name: str,
    top_k: int = 5,
    min_score: float = 0.0,
    client: Any = None,
    embedder: Embedder | None = None,
) -> list[RetrievedChunk]:
    """Return up to `top_k` chunks with cosine similarity >= `min_score`, best first.

    Raises:
        KeyError: if the collection does not exist.
    """
    client = client or get_client()
    emb = embedder or get_embedder()
    try:
        col = client.get_collection(collection_name)
    except Exception as exc:  # noqa: BLE001
        raise KeyError(f"collection {collection_name!r} not found; build the index first") from exc
    stored_model = (col.metadata or {}).get("embedding_model")
    model_name = getattr(emb, "model_name", type(emb).__name__)
    if stored_model and stored_model != model_name:
        logger.warning("Collection %s was built with %s but queried with %s",
                       collection_name, stored_model, model_name)
    n = col.count()
    if n == 0 or not query.strip():
        return []
    res = col.query(
        query_embeddings=emb.embed([query]),
        n_results=min(top_k, n),
        include=["documents", "metadatas", "distances"],
    )
    out: list[RetrievedChunk] = []
    for cid, text, meta, dist in zip(
        res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]
    ):
        score = 1.0 - float(dist)
        if score >= min_score:
            out.append(RetrievedChunk(chunk=_from_meta(cid, text, meta), score=round(score, 4)))
    return out


def collection_info(collection_name: str, client: Any = None) -> dict[str, Any]:
    """Return count and stored metadata (chunking parsed) for a collection."""
    client = client or get_client()
    col = client.get_collection(collection_name)
    meta = dict(col.metadata or {})
    if "chunking" in meta:
        meta["chunking"] = json.loads(meta["chunking"])
    return {"name": collection_name, "count": col.count(), "metadata": meta}
