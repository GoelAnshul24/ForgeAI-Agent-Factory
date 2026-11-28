"""Path helpers for artifacts that get committed or shared."""

from __future__ import annotations

from pathlib import Path


def portable_path(path: str | Path) -> str:
    """`path` relative to the working directory (POSIX separators) when it lies inside it,
    otherwise unchanged. Keeps machine-specific absolute paths (user names, drives) out of
    configs, inventories and logs; the runtime resolves relative paths against the config file,
    then the working directory."""
    try:
        return Path(path).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)
