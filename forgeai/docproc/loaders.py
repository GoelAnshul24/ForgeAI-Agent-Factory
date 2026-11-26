"""Load a folder of mixed files into `Document`s and raw CSV `TableData`.

Design rules: never crash on a bad file (record it in `LoadResult.skipped` and log a
warning), be deterministic (files sorted by relative path), and make no assumption
about the documents' domain.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from pathlib import Path
from typing import Callable

from forgeai.config import get_settings
from forgeai.docproc.models import Document, FileStats, FileType, LoadResult, SkippedFile, TableData

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS: dict[str, FileType] = {
    ".pdf": "pdf",
    ".md": "md",
    ".markdown": "md",
    ".txt": "txt",
    ".csv": "csv",
    ".docx": "docx",
}

_TEXT_ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")


class _SkipFile(Exception):
    """Raised inside a loader to skip the current file with a reason."""


def read_text_file(path: Path) -> str:
    """Read a text file, trying common encodings; latin-1 never fails, so this always returns."""
    raw = path.read_bytes()
    for enc in _TEXT_ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")  # pragma: no cover - latin-1 decodes anything


def _normalise(text: str) -> str:
    """Unify newlines and strip trailing spaces per line; keeps blank-line paragraph structure."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


# --- per-type loaders --------------------------------------------------------

def _load_plain(path: Path, rel: str, ftype: FileType, stats: FileStats) -> list[Document]:
    text = _normalise(read_text_file(path))
    if not text:
        raise _SkipFile("file is empty")
    return [Document(source=rel, file_type=ftype, text=text)]


def _load_pdf(path: Path, rel: str, ftype: FileType, stats: FileStats) -> list[Document]:
    from pypdf import PdfReader  # lazy: only needed when PDFs are present

    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise _SkipFile(f"encrypted PDF: {exc}") from exc
        pages = reader.pages
        n_pages = len(pages)
    except _SkipFile:
        raise
    except Exception as exc:  # noqa: BLE001 - pypdf raises many types on corrupt input
        raise _SkipFile(f"unreadable PDF: {type(exc).__name__}: {exc}") from exc

    stats.page_count = n_pages
    limit = get_settings().max_pdf_pages
    if n_pages > limit:
        stats.warnings.append(f"only the first {limit} of {n_pages} pages were read")
    docs: list[Document] = []
    for i in range(min(n_pages, limit)):
        try:
            text = _normalise(pages[i].extract_text() or "")
        except Exception as exc:  # noqa: BLE001
            stats.warnings.append(f"page {i + 1}: extraction failed ({type(exc).__name__})")
            text = ""
        if text:
            docs.append(Document(source=rel, file_type=ftype, text=text, page=i + 1))
        else:
            stats.empty_pages += 1
    if not docs:
        raise _SkipFile("no extractable text (scanned/image-only PDF? OCR is not supported)")
    if stats.empty_pages:
        stats.warnings.append(f"{stats.empty_pages} page(s) had no extractable text")
    return docs


def _load_docx(path: Path, rel: str, ftype: FileType, stats: FileStats) -> list[Document]:
    import docx  # lazy

    try:
        d = docx.Document(str(path))
    except Exception as exc:  # noqa: BLE001
        raise _SkipFile(f"unreadable DOCX: {type(exc).__name__}: {exc}") from exc
    lines: list[str] = []
    for para in d.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name if para.style is not None else "") or ""
        if style.lower().startswith("heading"):
            level = "".join(ch for ch in style if ch.isdigit()) or "1"
            lines.append(f"{'#' * min(int(level), 6)} {text}")
        elif style.lower() == "title":
            lines.append(f"# {text}")
        else:
            lines.append(text)
    for table in d.tables:  # tables appended as pipe-separated rows
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                lines.append(" | ".join(cells))
    text = _normalise("\n\n".join(lines))
    if not text:
        raise _SkipFile("DOCX contains no text")
    return [Document(source=rel, file_type=ftype, text=text)]


def _sniff_dialect(sample: str) -> type[csv.Dialect] | csv.Dialect:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        return csv.excel


def load_csv_table(path: Path, rel: str) -> TableData:
    """Parse a CSV into a `TableData` (header row + string rows). Raises `ValueError` if unusable."""
    text = read_text_file(path)
    if not text.strip():
        raise ValueError("file is empty")
    reader = csv.reader(io.StringIO(text), _sniff_dialect(text[:4096]))
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        raise ValueError("no rows")
    header = [h.strip() or f"column_{i + 1}" for i, h in enumerate(rows[0])]
    seen: dict[str, int] = {}
    columns: list[str] = []
    for h in header:  # de-duplicate column names deterministically
        seen[h] = seen.get(h, 0) + 1
        columns.append(h if seen[h] == 1 else f"{h}_{seen[h]}")
    records = []
    for r in rows[1:]:
        padded = (r + [""] * len(columns))[: len(columns)]
        records.append({c: v.strip() for c, v in zip(columns, padded)})
    return TableData(source=rel, columns=columns, rows=records)


def _is_number(value: str) -> bool:
    try:
        float(value.replace(",", ""))
        return True
    except ValueError:
        return False


def csv_schema_document(table: TableData, max_samples: int = 8, max_text_cols: int = 3) -> Document:
    """A one-line description of a table: columns in plain words plus sample values.

    Row text such as ``unit_cost_eur: 240`` embeds poorly against natural questions
    ("what does X cost?"); this summary gives retrieval a semantic handle on what the
    table contains. Sample values come from up to `max_text_cols` non-numeric columns.
    """
    def human(name: str) -> str:
        return re.sub(r"[_\-]+", " ", name).strip()

    parts = [f"Table {table.source} ({table.row_count} rows). Columns: "
             + ", ".join(human(c) for c in table.columns) + "."]
    text_cols = []
    for c in table.columns:
        values = [r.get(c, "") for r in table.rows if r.get(c, "")]
        if values and sum(not _is_number(v) for v in values) / len(values) > 0.8:
            text_cols.append((c, list(dict.fromkeys(values))))
    for c, distinct in text_cols[:max_text_cols]:
        sample = ", ".join(v[:40] for v in distinct[:max_samples])
        more = ", ..." if len(distinct) > max_samples else ""
        parts.append(f"{human(c)} values include: {sample}{more}.")
    return Document(source=table.source, file_type="csv", text=" ".join(parts),
                    meta={"table_schema": True})


def csv_row_groups(table: TableData, rows_per_group: int) -> list[Document]:
    """Render a table as text documents of `rows_per_group` rows, one `col: value` line per row."""
    docs: list[Document] = []
    for start in range(0, table.row_count, rows_per_group):
        group = table.rows[start : start + rows_per_group]
        lines = [
            "; ".join(f"{c}: {row[c]}" for c in table.columns if row.get(c, "") != "")
            for row in group
        ]
        text = "\n".join(line for line in lines if line)
        if text:
            docs.append(Document(
                source=table.source, file_type="csv", text=text,
                meta={"row_start": start + 1, "row_end": start + len(group)},
            ))
    return docs


_LOADERS: dict[FileType, Callable[[Path, str, FileType, FileStats], list[Document]]] = {
    "pdf": _load_pdf,
    "md": _load_plain,
    "txt": _load_plain,
    "docx": _load_docx,
}


# --- folder entry point -------------------------------------------------------

def iter_files(folder: Path) -> list[Path]:
    """All regular, non-hidden files under `folder`, sorted by relative path."""
    out = []
    for p in folder.rglob("*"):
        rel_parts = p.relative_to(folder).parts
        if p.is_file() and not any(part.startswith((".", "~$")) for part in rel_parts):
            out.append(p)
    return sorted(out, key=lambda p: p.relative_to(folder).as_posix().lower())


def load_folder(
    folder: str | Path,
    max_file_mb: float | None = None,
    rows_per_group: int | None = None,
) -> LoadResult:
    """Load every supported file under `folder` (recursively).

    Args:
        folder: directory to scan.
        max_file_mb: files larger than this are skipped (default from settings).
        rows_per_group: CSV rows per text document (default from settings).

    Returns:
        A `LoadResult`; unreadable / empty / unsupported files are listed in `skipped`.

    Raises:
        NotADirectoryError: if `folder` does not exist or is not a directory.
    """
    s = get_settings()
    root = Path(folder)
    if not root.is_dir():
        raise NotADirectoryError(f"not a directory: {root}")
    max_bytes = int((max_file_mb if max_file_mb is not None else s.max_file_mb) * 1024 * 1024)
    per_group = rows_per_group or s.csv_rows_per_group
    result = LoadResult(folder=str(root.resolve()))

    for path in iter_files(root):
        rel = path.relative_to(root).as_posix()
        ftype = SUPPORTED_EXTENSIONS.get(path.suffix.lower())

        def skip(reason: str) -> None:
            logger.warning("Skipping %s: %s", rel, reason)
            result.skipped.append(SkippedFile(source=rel, reason=reason))

        if ftype is None:
            skip(f"unsupported file type '{path.suffix or '(none)'}'")
            continue
        try:
            size = path.stat().st_size
        except OSError as exc:
            skip(f"cannot stat file: {exc}")
            continue
        if size == 0:
            skip("file is empty")
            continue
        if size > max_bytes:
            skip(f"file too large ({size / 1048576:.1f} MB > {max_bytes / 1048576:.0f} MB limit)")
            continue

        stats = FileStats(source=rel, file_type=ftype, size_bytes=size)
        try:
            if ftype == "csv":
                table = load_csv_table(path, rel)
                docs = csv_row_groups(table, per_group)
                if not docs:
                    raise _SkipFile("CSV has a header but no data rows")
                docs.insert(0, csv_schema_document(table))
                result.tables.append(table)
            else:
                docs = _LOADERS[ftype](path, rel, ftype, stats)
        except _SkipFile as exc:
            skip(str(exc))
            continue
        except Exception as exc:  # noqa: BLE001 - one bad file must never stop the run
            skip(f"{type(exc).__name__}: {exc}")
            continue
        for w in stats.warnings:
            logger.warning("%s: %s", rel, w)
        result.documents.extend(docs)
        result.files.append(stats)
    return result
