"""Deterministic csv_lookup planning: which table rows does a question point at?

Small models often answer table questions from retrieved CSV row *chunks* instead of calling
`csv_lookup` (Step 11 procurement demo: 0 tool calls in 22 cases, some answers taken from the
wrong row). When an agent has `csv_lookup` attached, the runtime therefore plans the lookups a
question clearly calls for and executes them itself, before the LLM call; the rows go into the
context as a citable `tool:csv_lookup` passage. Nothing here is domain-specific:

  * identifier match: a question token that is exactly a cell value of an identifier-like column
    value (letters + digits, or joined by - _ / .), e.g. "PMP-3196", "INS-004";
  * text match: a text-column value with >= 2 content words named in the question, and either
    >= 60% of the value's words named or its two leading content words named ("turbocharger
    cartridge" -> "turbocharger cartridge MAN 6S50"; model suffixes are rarely asked for).

Only values that identify at most `MAX_ROWS_PER_VALUE` rows are keys: a repeated value such as a
supplier or category name is a grouping, not a row reference (a payment-terms question naming a
supplier must not pull 10 catalogue rows into the context). Columns that are (almost) all
numbers are never used as keys.
"""

from __future__ import annotations

import re
from typing import Any

from forgeai.docproc.models import TableData
from forgeai.generator.tool_selection import numeric_columns
from forgeai.intake.groundability import content_words, light_stem

MAX_PREFETCH = 3                 # lookups per question
MIN_TEXT_WORDS = 2               # matched content words for a text-value match
MIN_TEXT_COVERAGE = 0.6          # share of the value's content words found in the question
MAX_ROWS_PER_VALUE = 3           # a key value must identify at most this many rows
_IDENT = re.compile(r"\b[A-Za-z0-9]+(?:[-_/.][A-Za-z0-9]+)+\b|\b(?=[A-Za-z]*\d)[A-Za-z0-9]{3,}\b")


def _stems(text: str) -> set[str]:
    return {light_stem(w) for w in content_words(text)}


def _ordered_stems(text: str) -> list[str]:
    return list(dict.fromkeys(light_stem(w) for w in content_words(text)))


def plan_csv_lookups(question: str, tables: list[TableData],
                     max_calls: int = MAX_PREFETCH) -> list[dict[str, Any]]:
    """`csv_lookup` argument dicts for the rows `question` clearly refers to (best first)."""
    if not tables or not question.strip():
        return []
    plans: list[tuple[tuple[float, ...], dict[str, Any]]] = []
    seen: set[tuple[str, str, str]] = set()
    idents = {m.group(0).lower() for m in _IDENT.finditer(question)}
    q_stems = _stems(question)
    for t in tables:
        numeric = set(numeric_columns(t))
        text_cols = [c for c in t.columns if c not in numeric]
        for col in text_cols:
            counts: dict[str, int] = {}
            for row in t.rows:
                v = str(row.get(col, "")).strip().lower()
                counts[v] = counts.get(v, 0) + 1
            for row in t.rows:
                val = str(row.get(col, "")).strip()
                if not val:
                    continue
                key = (t.source, col, val.lower())
                if key in seen or counts.get(val.lower(), 0) > MAX_ROWS_PER_VALUE:
                    continue
                if val.lower() in idents and re.search(r"\d", val):
                    seen.add(key)
                    plans.append(((2.0, len(val)), {"table": t.source, "key_column": col,
                                                    "key_value": val, "match": "exact"}))
                    continue
                ordered = _ordered_stems(val)
                if len(ordered) < MIN_TEXT_WORDS:
                    continue
                hit = len(set(ordered) & q_stems)
                cov = hit / len(ordered)
                lead = all(s in q_stems for s in ordered[:2])
                if hit >= MIN_TEXT_WORDS and (cov >= MIN_TEXT_COVERAGE or lead):
                    seen.add(key)
                    plans.append(((1.0, cov, hit), {"table": t.source, "key_column": col,
                                                    "key_value": val, "match": "exact"}))
    plans.sort(key=lambda p: p[0], reverse=True)
    return [args for _, args in plans[:max_calls]]
