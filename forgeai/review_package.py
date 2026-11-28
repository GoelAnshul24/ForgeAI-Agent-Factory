"""Reviewer package for a completed run (stretch feature).

    python -m forgeai package <run folder> [--out DIR] [--zip]

Copies a fixed, ordered selection of review artifacts (requirements, groundability, final agent
config, eval and iteration summaries, final report, scorecards, budget / checkpoints /
observability / tournament / regression summaries when present) plus two generated files:
`eval_summary.md` and `run_metadata.json` (file list with sizes and SHA-256).

Never included: vector stores, SQLite, caches, raw logs, per-case results, documents, `.env`.
Absolute paths of this checkout are rewritten to repo-relative ones, files are size-capped, and
any file that looks like it contains a credential is refused. The optional ZIP is reproducible
(sorted entries, fixed timestamps).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from forgeai.config import PROJECT_ROOT, get_settings

# (relative path or glob, required?) in package order; the first existing alternative wins
SELECTION: list[tuple[tuple[str, ...], bool]] = [
    (("brief.txt",), False),
    (("requirements.md",), True),
    (("requirements.json",), True),
    (("groundability_report.md",), False),
    (("final_agent_config.json", "agent_config.json"), True),
    (("agent_config.md",), False),
    (("evals.md",), False),
    (("iterations.md",), False),
    (("iterations.json",), False),
    (("final_report.md",), True),
    (("budget.json",), False),
    (("checkpoints.json",), False),
    (("observability.md",), False),
    (("observability.json",), False),
]
GLOBS = ["iter_*/scorecard.md", "iter_*/tournament/tournament.md", "tournament/tournament.md",
         "regression/regression.md", "regression/regression.json"]
MAX_FILE_BYTES = 1_000_000
_SECRET = re.compile(r"(sk-[A-Za-z0-9]{20,}|api[_-]?key\s*[=:]\s*['\"]?[A-Za-z0-9_\-]{16,}"
                     r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)", re.IGNORECASE)
_ZIP_DATE = (2020, 1, 1, 0, 0, 0)


class PackageError(ValueError):
    """The run cannot be packaged (missing required artifacts, suspected secret)."""


def default_out_dir(run_dir: Path) -> Path:
    """runs/<id>/review for local runs; runs/_review/<name> for anything else (e.g. demos),
    so packaging never writes into committed demo folders."""
    runs = Path(get_settings().runs_dir).resolve()
    rd = Path(run_dir).resolve()
    if runs in rd.parents:
        return rd / "review"
    name = rd.parent.name if rd.name == "run" else rd.name
    return runs / "_review" / name


def _portable(text: str) -> str:
    """Rewrite absolute paths of this checkout (any separator style) to repo-relative ones."""
    root = str(PROJECT_ROOT)
    for sep in ("\\\\", "\\", "/"):          # JSON-escaped backslash, backslash, slash
        r = root.replace("\\", sep)
        text = text.replace(r + sep, "").replace(r, ".")
    return text


def select_files(run_dir: Path) -> list[str]:
    """The deterministic file selection (relative POSIX paths) for a run."""
    run_dir = Path(run_dir)
    out: list[str] = []
    missing = []
    for alts, required in SELECTION:
        hit = next((a for a in alts if (run_dir / a).is_file()), None)
        if hit:
            out.append(hit)
        elif required:
            missing.append(" or ".join(alts))
    if missing:
        raise PackageError(f"run is not complete enough to package; missing: {missing}")
    for g in GLOBS:
        out += sorted(p.relative_to(run_dir).as_posix() for p in run_dir.glob(g) if p.is_file())
    return out


def eval_summary(run_dir: Path) -> str:
    """Short eval summary: set composition and the baseline / final scorecards by type."""
    run_dir = Path(run_dir)
    lines = ["# Eval summary", ""]
    ev = run_dir / "evals.json"
    if ev.is_file():
        d = json.loads(ev.read_text("utf-8"))
        lines += [f"Generated cases: {len(d.get('cases', []))} (target {d.get('target')}); "
                  f"shortfall: {d.get('shortfall') or 'none'}", "",
                  "| Type | Cases |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in (d.get("counts_by_type") or {}).items()]
    its = run_dir / "iterations.json"
    if its.is_file():
        d = json.loads(its.read_text("utf-8"))
        for label in ("baseline", "final"):
            sc = d.get(label) or {}
            if sc.get("total"):
                lines += ["", f"**{label.title()}:** {sc['passed']}/{sc['total']} passed, mean "
                              f"score {sc.get('mean_score')}"]
        lines += ["", f"Optimizer: {len(d.get('entries', []))} iteration(s); stop: "
                      f"{d.get('stop_reason')}"]
    return "\n".join(lines) + "\n"


def build_package(run_dir: Path, out_dir: Path | None = None, make_zip: bool = False
                  ) -> dict[str, Any]:
    """Create the review folder (and optional ZIP). Returns the run metadata written."""
    run_dir = Path(run_dir)
    files = select_files(run_dir)
    out = Path(out_dir) if out_dir else default_out_dir(run_dir)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    entries = []
    for rel in files:
        src = run_dir / rel
        if src.stat().st_size > MAX_FILE_BYTES:
            continue
        text = _portable(src.read_text("utf-8", errors="replace"))
        if _SECRET.search(text):
            shutil.rmtree(out)
            raise PackageError(f"{rel} looks like it contains a credential; not packaged")
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8")
        entries.append(rel)
    (out / "eval_summary.md").write_text(eval_summary(run_dir), encoding="utf-8")
    entries.append("eval_summary.md")
    cfg_file = next(f for f in files if f.endswith("agent_config.json"))
    cfg = json.loads((out / cfg_file).read_text("utf-8"))
    from forgeai.paths import portable_path

    meta = {
        "run_id": (cfg.get("provenance") or {}).get("run_id") or run_dir.name,
        "agent": cfg.get("name"), "source_run": portable_path(run_dir),
        "files": [{"path": e, "bytes": (out / e).stat().st_size,
                   "sha256": hashlib.sha256((out / e).read_bytes()).hexdigest()}
                  for e in sorted(entries)],
        "excluded": "vector store, SQLite, caches, raw logs, per-case results, documents, .env",
    }
    (out / "run_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    if make_zip:
        zpath = out.with_suffix(".zip")
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(x for x in out.rglob("*") if x.is_file()):
                info = zipfile.ZipInfo(p.relative_to(out).as_posix(), date_time=_ZIP_DATE)
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, p.read_bytes())
        meta["zip"] = portable_path(zpath)
    meta["out_dir"] = portable_path(out)
    return meta
