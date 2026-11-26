"""Versioned prompt files and a tiny loader.

Prompts are files in this folder named `<name>.v<N>.md`. `load_prompt("doc_summary")`
returns the highest version; pass `version=` to pin one. Placeholders are `{{name}}`.
"""

from __future__ import annotations

import re
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent
_PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


class PromptError(KeyError):
    """Missing prompt file or unfilled placeholder."""


def prompt_path(name: str, version: int | None = None) -> Path:
    """Path of prompt `name` at `version` (latest if None)."""
    if version is not None:
        p = PROMPTS_DIR / f"{name}.v{version}.md"
        if not p.is_file():
            raise PromptError(f"prompt {p.name} not found")
        return p
    candidates = []
    for p in PROMPTS_DIR.glob(f"{name}.v*.md"):
        m = re.fullmatch(rf"{re.escape(name)}\.v(\d+)\.md", p.name)
        if m:
            candidates.append((int(m.group(1)), p))
    if not candidates:
        raise PromptError(f"no prompt named {name!r} in {PROMPTS_DIR}")
    return max(candidates)[1]


def prompt_id(name: str, version: int | None = None) -> str:
    """Identifier recorded in run artifacts, e.g. `doc_summary.v1`."""
    return prompt_path(name, version).name.removesuffix(".md")


def render(template: str, **values: object) -> str:
    """Fill `{{placeholders}}`; raises `PromptError` if any placeholder has no value."""
    missing = sorted({m.group(1) for m in _PLACEHOLDER_RE.finditer(template)} - values.keys())
    if missing:
        raise PromptError(f"missing values for placeholders: {missing}")
    return _PLACEHOLDER_RE.sub(lambda m: str(values[m.group(1)]), template)


def load_prompt(name: str, version: int | None = None, **values: object) -> str:
    """Load prompt `name` (latest version by default) and fill its placeholders."""
    return render(prompt_path(name, version).read_text(encoding="utf-8"), **values)
