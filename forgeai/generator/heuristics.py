"""Deterministic chunking/retrieval parameter choice from the document inventory.

No LLM is involved: the parameters and their rationale strings are derived from measured
corpus statistics, so the rationale can never misstate the numbers.
"""

from __future__ import annotations

from pydantic import BaseModel

from forgeai.docproc.inventory import DocumentInventory
from forgeai.schemas.agent_config import ChunkingParams, ChunkingStrategy, RetrievalParams
from forgeai.schemas.groundability import GroundabilityThresholds

RETRIEVAL_FLOOR = 0.25  # recall filter; the refusal decision uses min_top_score (higher)

_STRATEGY_BY_TYPE: dict[str, ChunkingStrategy] = {
    "md": "paragraph",
    "docx": "paragraph",
    "pdf": "sentence_window",
    "txt": "sentence_window",
}


class RetrievalChoice(BaseModel):
    """Retrieval parameters plus the refusal threshold derived alongside them."""

    retrieval: RetrievalParams
    min_top_score: float
    rationale: str


def _prose_files(inv: DocumentInventory) -> list:
    return [f for f in inv.files if f.file_type != "csv"]


def choose_chunking(inv: DocumentInventory) -> tuple[ChunkingParams, str]:
    """Pick strategy, chunk size and overlap from the inventory. Returns `(params, rationale)`."""
    prose = _prose_files(inv)
    if not prose:
        params = ChunkingParams(strategy="paragraph", chunk_size=600, chunk_overlap=60)
        return params, ("Only tabular (CSV) files: CSV rows are always packed whole, so prose "
                        "settings are irrelevant; defaults paragraph/600/60 kept for completeness.")
    chars_by_type: dict[str, int] = {}
    for f in prose:
        chars_by_type[f.file_type] = chars_by_type.get(f.file_type, 0) + f.char_count
    dominant = max(sorted(chars_by_type), key=lambda t: chars_by_type[t])
    share = chars_by_type[dominant] / max(1, sum(chars_by_type.values()))
    strategy = _STRATEGY_BY_TYPE.get(dominant, "paragraph")
    mean_len = sum(f.char_count for f in prose) / len(prose)
    size = 600 if mean_len < 3_000 else 800 if mean_len < 30_000 else 1000
    overlap = round(size * (0.10 if strategy == "paragraph" else 0.15))
    why_strategy = ("heading/paragraph structure is preserved in this format"
                    if strategy == "paragraph" else
                    "extracted text of this format often loses blank-line paragraph structure, "
                    "so whole sentences are packed instead")
    rationale = (
        f"Dominant prose type is {dominant} ({share:.0%} of prose characters across "
        f"{len(prose)} file(s)) -> strategy '{strategy}' because {why_strategy}. Mean prose file "
        f"length is {mean_len:,.0f} chars -> chunk_size {size} (<3k: 600, <30k: 800, else 1000); "
        f"overlap {overlap} ({'10' if strategy == 'paragraph' else '15'}% of chunk size). "
        "CSV files are packed row-by-row regardless of strategy."
    )
    return ChunkingParams(strategy=strategy, chunk_size=size, chunk_overlap=overlap), rationale


def choose_retrieval(
    inv: DocumentInventory, thresholds: GroundabilityThresholds | None = None
) -> RetrievalChoice:
    """Pick top_k, the similarity floor and the refusal threshold."""
    th = thresholds or GroundabilityThresholds()
    n = inv.total_chunks
    top_k = 4 if n < 20 else 5 if n < 300 else 6
    min_top = th.partial_min_score
    floor = min(RETRIEVAL_FLOOR, min_top)
    rationale = (
        f"Corpus has {n} chunks -> top_k {top_k} (<20: 4, <300: 5, else 6) to leave room for "
        f"answers spanning two documents. Chunks below cosine {floor:.2f} are dropped; the agent "
        f"refuses when its best chunk scores below {min_top:.2f}, the same threshold the "
        "groundability guard used for 'partial' support (calibrated on MiniLM: unrelated "
        "queries score below ~0.30)."
    )
    return RetrievalChoice(retrieval=RetrievalParams(top_k=top_k, similarity_threshold=floor),
                           min_top_score=min_top, rationale=rationale)
