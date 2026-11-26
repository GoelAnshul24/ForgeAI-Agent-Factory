"""CSV lookup over any table: column filters plus exact / contains / fuzzy key matching.

Column names are discovered from the data (or supplied by the agent config), never
hardcoded. Output is bounded by a row limit and a character budget.
"""

from __future__ import annotations

import json
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from forgeai.docproc.loaders import load_csv_table
from forgeai.docproc.models import TableData
from forgeai.tools.base import MAX_OUTPUT_CHARS, Tool, ToolError, ToolInput

MAX_ROWS = 50
_OUTPUT_BUDGET = MAX_OUTPUT_CHARS - 500  # headroom for the envelope

MatchMode = Literal["exact", "contains", "fuzzy"]


def _norm(s: str) -> str:
    return " ".join(s.casefold().split())


def _matches(cell: str, query: str, mode: MatchMode) -> bool:
    c, q = _norm(cell), _norm(query)
    if mode == "exact":
        return c == q
    return q in c


def _fuzzy_score(cell: str, query: str) -> float:
    c, q = _norm(cell), _norm(query)
    if not c or not q:
        return 0.0
    if q in c:
        return 1.0 if q == c else 0.9
    whole = SequenceMatcher(None, q, c).ratio()
    words = c.split()
    n = len(q.split())
    best_window = max(
        (SequenceMatcher(None, q, " ".join(words[i:i + n])).ratio()
         for i in range(max(1, len(words) - n + 1))),
        default=0.0,
    )
    return max(whole, best_window)


class CsvLookupInput(ToolInput):
    """Arguments for `csv_lookup`."""

    table: str | None = Field(
        default=None, description="CSV file name; may be omitted when only one table is loaded"
    )
    key_column: str | None = Field(default=None, description="Column to search in")
    key_value: str | None = Field(default=None, description="Value to look for in key_column")
    match: MatchMode = Field(
        default="fuzzy", description="exact, contains (substring) or fuzzy (typo-tolerant)"
    )
    filters: dict[str, str] = Field(
        default_factory=dict,
        description="Extra exact (case-insensitive) column=value filters, all must match",
    )
    columns: list[str] | None = Field(
        default=None, description="Columns to return (default: all)"
    )
    limit: int = Field(default=10, ge=1, le=MAX_ROWS)


class CsvLookupTool(Tool):
    """Look up rows in the CSV tables that were provided with the documents."""

    name = "csv_lookup"
    description = (
        "Finds rows in a CSV table supplied with the documents. Search one key column "
        "(exact, substring or typo-tolerant fuzzy match) and/or filter on exact column values; "
        "returns matching rows with only the requested columns."
    )
    when_to_use = (
        "The documents include CSV/tabular data (catalogues, price lists, inventories, "
        "schedules, directories) and users will ask about specific rows, codes, items or values."
    )
    when_not_to_use = (
        "No CSV files were provided, or the questions are about prose documents (policies, "
        "manuals, guides) whose answers come from text retrieval."
    )
    input_model = CsvLookupInput
    safe_timeout = 5.0
    example_args = {"key_column": "<column name>", "key_value": "<value>", "match": "fuzzy",
                    "limit": 5}

    def __init__(
        self,
        tables: list[TableData] | None = None,
        fuzzy_threshold: float = 0.6,
        key_columns: dict[str, str] | None = None,
    ) -> None:
        """Create the tool over `tables`.

        Args:
            tables: tables to query (usually `LoadResult.tables`).
            fuzzy_threshold: minimum similarity for fuzzy matches (0..1).
            key_columns: optional default key column per table, e.g. from the agent config.
        """
        self.tables: dict[str, TableData] = {t.source: t for t in (tables or [])}
        self.fuzzy_threshold = fuzzy_threshold
        self.key_columns = dict(key_columns or {})

    @classmethod
    def from_paths(cls, paths: list[str | Path], **kwargs: Any) -> "CsvLookupTool":
        """Build the tool directly from CSV files on disk (table name = file name)."""
        return cls([load_csv_table(Path(p), Path(p).name) for p in paths], **kwargs)

    def context_note(self) -> str:
        """List loaded tables and their columns, so a model can form valid calls."""
        if not self.tables:
            return "No CSV tables are loaded."
        parts = []
        for t in self.tables.values():
            key = f"; default key column: {self.key_columns[t.source]}" \
                if t.source in self.key_columns else ""
            parts.append(f"table '{t.source}' ({t.row_count} rows) columns: "
                         f"{', '.join(t.columns)}{key}")
        return "\n".join(parts)

    # --- helpers ---------------------------------------------------------------

    def _pick_table(self, name: str | None) -> TableData:
        if not self.tables:
            raise ToolError("no CSV tables are loaded for this agent")
        if name is None:
            if len(self.tables) == 1:
                return next(iter(self.tables.values()))
            raise ToolError(f"several tables loaded; set 'table' to one of {sorted(self.tables)}")
        if name in self.tables:
            return self.tables[name]
        by_base = {Path(k).name.casefold(): v for k, v in self.tables.items()}
        for cand in (name.casefold(), f"{name.casefold()}.csv"):
            if cand in by_base:
                return by_base[cand]
        raise ToolError(f"unknown table {name!r}; available: {sorted(self.tables)}")

    @staticmethod
    def _resolve_column(table: TableData, col: str) -> str:
        if col in table.columns:
            return col
        folded = {c.casefold().strip(): c for c in table.columns}
        if col.casefold().strip() in folded:
            return folded[col.casefold().strip()]
        raise ToolError(f"unknown column {col!r} in {table.source}; columns: {table.columns}")

    # --- run -------------------------------------------------------------------

    def _run(self, args: CsvLookupInput) -> dict[str, Any]:
        table = self._pick_table(args.table)
        filters = {self._resolve_column(table, k): v for k, v in args.filters.items()}
        key_col = args.key_column or self.key_columns.get(table.source)
        if args.key_value is not None and key_col is None:
            raise ToolError(f"key_value given without key_column; columns: {table.columns}")
        key_col = self._resolve_column(table, key_col) if key_col else None
        out_cols = [self._resolve_column(table, c) for c in args.columns] if args.columns \
            else table.columns
        if not filters and args.key_value is None:
            raise ToolError("give key_column+key_value and/or filters; refusing to dump the table")

        scored: list[tuple[float, int, dict[str, str]]] = []
        for idx, row in enumerate(table.rows):
            if not all(_matches(row.get(c, ""), v, "exact") for c, v in filters.items()):
                continue
            score = 1.0
            if key_col is not None and args.key_value is not None:
                cell = row.get(key_col, "")
                if args.match == "fuzzy":
                    score = _fuzzy_score(cell, args.key_value)
                    if score < self.fuzzy_threshold:
                        continue
                elif not _matches(cell, args.key_value, args.match):
                    continue
            scored.append((score, idx, row))
        scored.sort(key=lambda t: (-t[0], t[1]))  # best match first, then file order

        rows: list[dict[str, Any]] = []
        used = 0
        truncated = False
        for score, idx, row in scored[: args.limit]:
            rec: dict[str, Any] = {"_row": idx + 1, **{c: row.get(c, "") for c in out_cols}}
            if args.match == "fuzzy" and args.key_value is not None:
                rec["_score"] = round(score, 3)
            size = len(json.dumps(rec, ensure_ascii=False))
            if used + size > _OUTPUT_BUDGET:
                truncated = True
                break
            rows.append(rec)
            used += size
        return {
            "table": table.source,
            "total_matches": len(scored),
            "returned": len(rows),
            "truncated": truncated or len(scored) > len(rows),
            "rows": rows,
        }
