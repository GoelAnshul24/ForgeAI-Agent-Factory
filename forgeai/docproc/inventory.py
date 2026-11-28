"""Document inventory: what is in a folder, read by the intake stage (Step 3).

Statistics are deterministic. Topic summaries come from the LLM on a few evenly spaced
sample chunks per file; if no LLM is given, or a call fails, the summary is left empty
and a warning is recorded (the inventory never fails because of the LLM).
"""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from forgeai.paths import portable_path
from forgeai.config import get_settings
from forgeai.docproc.chunking import chunk_documents
from forgeai.docproc.loaders import load_folder
from forgeai.docproc.models import Chunk, FileType, LoadResult, SkippedFile
from forgeai.llm.base import LLMClient, LLMError
from forgeai.prompts import load_prompt, prompt_id
from forgeai.schemas.agent_config import ChunkingParams

logger = logging.getLogger(__name__)

_EXCERPT_CHARS = 600


class TopicSummary(BaseModel):
    """LLM output schema for `doc_summary` prompt."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=3, max_length=600)
    topics: list[str] = Field(min_length=1, max_length=8)


class FileInventory(BaseModel):
    """Inventory entry for one usable file."""

    model_config = ConfigDict(extra="forbid")

    source: str
    file_type: FileType
    size_bytes: int
    page_count: int | None = None
    chunk_count: int
    char_count: int
    csv_columns: list[str] = Field(default_factory=list)
    csv_row_count: int | None = None
    summary: str | None = None
    topics: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DocumentInventory(BaseModel):
    """Inventory of a whole document folder."""

    model_config = ConfigDict(extra="forbid")

    folder: str
    files: list[FileInventory]
    skipped: list[SkippedFile]
    by_type: dict[str, int] = Field(description="Usable file count per file type")
    total_chunks: int
    total_chars: int
    chunking: ChunkingParams
    summary_prompt: str | None = Field(default=None, description="Prompt id used for summaries")

    def to_text(self) -> str:
        """Compact human/LLM-readable rendering (used by the CLI and the intake stage)."""
        lines = [f"Folder: {self.folder}",
                 f"Usable files: {len(self.files)} {self.by_type} | chunks: {self.total_chunks}"
                 f" | chars: {self.total_chars}"]
        for f in self.files:
            pages = f", {f.page_count} pages" if f.page_count else ""
            lines.append(f"- {f.source} [{f.file_type}, {f.size_bytes} B{pages}, "
                         f"{f.chunk_count} chunks]")
            if f.csv_columns:
                lines.append(f"    columns ({f.csv_row_count} rows): {', '.join(f.csv_columns)}")
            if f.summary:
                lines.append(f"    summary: {f.summary}")
            if f.topics:
                lines.append(f"    topics: {'; '.join(f.topics)}")
            for w in f.warnings:
                lines.append(f"    warning: {w}")
        for s in self.skipped:
            lines.append(f"- SKIPPED {s.source}: {s.reason}")
        return "\n".join(lines)


def sample_chunks(chunks: list[Chunk], k: int) -> list[Chunk]:
    """Pick `k` evenly spaced chunks (first and last included), deterministically."""
    if len(chunks) <= k:
        return list(chunks)
    if k == 1:
        return [chunks[0]]
    idx = sorted({round(i * (len(chunks) - 1) / (k - 1)) for i in range(k)})
    return [chunks[i] for i in idx]


def summarize_file(
    llm: LLMClient, source: str, file_type: str, chunks: list[Chunk], extra: str = ""
) -> TopicSummary:
    """Ask the LLM for a summary + topics of one file from sampled chunks."""
    samples = sample_chunks(chunks, get_settings().summary_sample_chunks)
    excerpts = "\n...\n".join(c.text[:_EXCERPT_CHARS] for c in samples)
    prompt = load_prompt("doc_summary", source=source, file_type=file_type,
                         extra=extra, excerpts=excerpts)
    return llm.generate_json(prompt, TopicSummary, temperature=0.0)


def build_inventory(
    folder: str | Path,
    chunking: ChunkingParams | None = None,
    llm: LLMClient | None = None,
    loaded: LoadResult | None = None,
) -> DocumentInventory:
    """Build the inventory for `folder`.

    Args:
        folder: document folder.
        chunking: parameters used to count chunks (defaults to `ChunkingParams()`).
        llm: if given, generate per-file topic summaries (up to `summary_max_files`).
        loaded: a pre-computed `load_folder` result, to avoid loading twice.
    """
    params = chunking or ChunkingParams()
    res = loaded or load_folder(folder)
    tables = {t.source: t for t in res.tables}
    max_summaries = get_settings().summary_max_files
    files: list[FileInventory] = []

    for stats in res.files:
        docs = [d for d in res.documents if d.source == stats.source]
        chunks = chunk_documents(docs, params)
        table = tables.get(stats.source)
        entry = FileInventory(
            source=stats.source,
            file_type=stats.file_type,
            size_bytes=stats.size_bytes,
            page_count=stats.page_count,
            chunk_count=len(chunks),
            char_count=sum(len(d.text) for d in docs),
            csv_columns=table.columns if table else [],
            csv_row_count=table.row_count if table else None,
            warnings=list(stats.warnings),
        )
        if llm is not None and chunks:
            if len(files) < max_summaries:
                extra = f", columns: {', '.join(table.columns)}" if table else ""
                try:
                    ts = summarize_file(llm, stats.source, stats.file_type, chunks, extra)
                    entry.summary, entry.topics = ts.summary, ts.topics
                except LLMError as exc:  # includes StructuredOutputError
                    logger.warning("Summary failed for %s: %s", stats.source, exc)
                    entry.warnings.append(f"topic summary unavailable: {type(exc).__name__}")
            else:
                entry.warnings.append("topic summary skipped (summary_max_files reached)")
        files.append(entry)

    by_type: dict[str, int] = {}
    for f in files:
        by_type[f.file_type] = by_type.get(f.file_type, 0) + 1
    return DocumentInventory(
        folder=portable_path(res.folder),
        files=files,
        skipped=res.skipped,
        by_type=by_type,
        total_chunks=sum(f.chunk_count for f in files),
        total_chars=sum(f.char_count for f in files),
        chunking=params,
        summary_prompt=prompt_id("doc_summary") if llm is not None else None,
    )
