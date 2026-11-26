"""Generation stage over a run folder produced by intake.

Reads `requirements.json`, `inventory.json` and (optionally) `groundability_report.json` from
`runs/<run_id>/`; writes `agent_config.json`, `agent_config.md`, `generation_log.json`.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from forgeai import db
from forgeai.config import get_settings
from forgeai.docproc.indexer import build_index, collection_name_for
from forgeai.docproc.inventory import DocumentInventory
from forgeai.docproc.loaders import load_folder
from forgeai.generator.artifacts import agent_config_markdown
from forgeai.generator.generator import GenerationError, GenerationResult, generate_agent_config
from forgeai.intake.artifacts import write_json, write_text
from forgeai.llm import LLMClient, get_llm
from forgeai.schemas.groundability import GroundabilityReport
from forgeai.schemas.requirements import Requirements
from forgeai.tools.registry import default_registry


class GenerateOutcome(BaseModel):
    """Result of `run_generate`."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    run_id: str
    result: GenerationResult
    artifacts: dict[str, Path]
    indexed_chunks: int | None = None


def run_generate(
    run_dir: str | Path,
    llm: LLMClient | None = None,
    index: bool = True,
    db_path: str | Path | None = None,
) -> GenerateOutcome:
    """Generate the agent config for an intake run folder.

    Raises:
        FileNotFoundError: if requirements.json or inventory.json is missing.
        GenerationError: if the generated config fails validation (generation_log.json is
            still written).
    """
    s = get_settings()
    run_dir = Path(run_dir)
    run_id = run_dir.name
    for needed in ("requirements.json", "inventory.json"):
        if not (run_dir / needed).is_file():
            raise FileNotFoundError(f"{run_dir / needed} not found; run intake first")
    req = Requirements.model_validate_json((run_dir / "requirements.json").read_text("utf-8"))
    inv = DocumentInventory.model_validate_json((run_dir / "inventory.json").read_text("utf-8"))
    rep_path = run_dir / "groundability_report.json"
    report = GroundabilityReport.model_validate_json(rep_path.read_text("utf-8")) \
        if rep_path.is_file() else None

    conn = db.connect(db_path or s.db_path)
    if db.get_run(conn, run_id) is None:
        db.create_run(conn, req.brief, inv.folder, meta={"imported": True}, run_id=run_id)
    db.update_run_status(conn, run_id, "generating")
    llm = llm or get_llm()
    t0 = time.perf_counter()
    artifacts: dict[str, Path] = {}
    try:
        loaded = load_folder(inv.folder)
        registry = default_registry(tables=loaded.tables, timezone=s.tool_timezone)
        collection = collection_name_for(run_id, "agent") if index else ""
        try:
            result = generate_agent_config(
                req, inv, registry, loaded.tables, llm, report=report, run_id=run_id,
                collection_name=collection, embedding_model=s.embedding_model)
        except GenerationError as exc:
            artifacts["log"] = write_json(run_dir / "generation_log.json", {
                "run_id": run_id, "ok": False, "validation": exc.report.model_dump(),
                "usage": llm.usage.summary()})
            raise
        chunks = None
        if index:
            stats = build_index(loaded.documents, result.config.chunking, collection)
            chunks = stats.chunks
        cfg = result.config
        artifacts["config"] = write_json(run_dir / "agent_config.json", cfg)
        artifacts["config_md"] = write_text(run_dir / "agent_config.md",
                                            agent_config_markdown(cfg, result.validation))
        artifacts["log"] = write_json(run_dir / "generation_log.json", {
            "run_id": run_id, "ok": True, "tools": cfg.tools,
            "tool_decisions": [d.model_dump() for d in cfg.design_notes.tool_decisions],
            "llm_tool_proposal": [p.model_dump() for p in result.llm_tool_proposal],
            "persona_source": result.persona_source, "warnings": result.warnings,
            "validation": result.validation.model_dump(), "indexed_chunks": chunks,
            "collection": collection or None, "prompts": cfg.provenance.prompts,
            "llm": {"provider": llm.provider_name, "model": llm.model},
            "usage": llm.usage.summary(), "seconds": round(time.perf_counter() - t0, 2),
        })
        db.update_run_status(conn, run_id, "generated")
        db.record_iteration(conn, run_id, 0, config_path=str(artifacts["config"]),
                            changes=[{"what": "initial generation"}],
                            tokens=llm.usage.total_tokens, latency_s=llm.usage.total_latency_s)
        return GenerateOutcome(run_id=run_id, result=result, artifacts=artifacts,
                               indexed_chunks=chunks)
    except Exception:
        db.update_run_status(conn, run_id, "failed")
        raise
    finally:
        conn.close()


def load_agent_config(path: str | Path) -> dict:
    """Read an agent_config.json as plain data (helper for scripts)."""
    return json.loads(Path(path).read_text("utf-8"))
