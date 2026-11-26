"""Data models shared by the document-processing stage."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FileType = Literal["pdf", "md", "txt", "csv", "docx"]
MetaValue = str | int | float | bool


class Document(BaseModel):
    """A unit of extracted text: one PDF page, one text/markdown/docx file, or one CSV row group."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(description="Path relative to the loaded folder, POSIX style")
    file_type: FileType
    text: str
    page: int | None = Field(default=None, ge=1, description="1-based page number (PDF only)")
    meta: dict[str, MetaValue] = Field(default_factory=dict)


class TableData(BaseModel):
    """A CSV file kept as a raw table (for the CSV lookup tool, Step 5)."""

    model_config = ConfigDict(extra="forbid")

    source: str
    columns: list[str]
    rows: list[dict[str, str]]

    @property
    def row_count(self) -> int:
        """Number of data rows (header excluded)."""
        return len(self.rows)


class SkippedFile(BaseModel):
    """A file that could not be used, with the reason (reported, never fatal)."""

    model_config = ConfigDict(extra="forbid")

    source: str
    reason: str


class FileStats(BaseModel):
    """Per-file loading statistics."""

    model_config = ConfigDict(extra="forbid")

    source: str
    file_type: FileType
    size_bytes: int
    page_count: int | None = None
    empty_pages: int = 0
    warnings: list[str] = Field(default_factory=list)


class LoadResult(BaseModel):
    """Everything extracted from a folder."""

    model_config = ConfigDict(extra="forbid")

    folder: str
    documents: list[Document] = Field(default_factory=list)
    tables: list[TableData] = Field(default_factory=list)
    files: list[FileStats] = Field(default_factory=list)
    skipped: list[SkippedFile] = Field(default_factory=list)


class Chunk(BaseModel):
    """A retrievable piece of a document with full provenance."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    text: str
    source: str
    file_type: FileType
    page: int | None = None
    section: str | None = Field(default=None, description="Nearest preceding heading, if any")
    char_start: int = Field(ge=0, description="Offset into the parent Document.text")
    char_end: int = Field(ge=0)
    meta: dict[str, MetaValue] = Field(default_factory=dict)


class RetrievedChunk(BaseModel):
    """A chunk returned by retrieval, with its cosine similarity to the query."""

    model_config = ConfigDict(extra="forbid")

    chunk: Chunk
    score: float = Field(description="Cosine similarity in [-1, 1]; higher is closer")
