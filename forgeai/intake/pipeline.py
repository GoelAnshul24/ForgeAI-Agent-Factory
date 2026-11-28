"""Intake stage orchestration: (brief, folder) -> requirements + groundability report on disk.

Artifacts written to `runs/<run_id>/`:
  brief.txt, inventory.json, inventory.md, clarifying_questions.json, requirements.json,
  requirements.md, groundability_report.json, groundability_report.md, intake_log.json
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict

from forgeai import db
from forgeai.config import get_settings
from forgeai.docproc.indexer import build_index, collection_name_for, retrieve
from forgeai.docproc.inventory import DocumentInventory, build_inventory
from forgeai.docproc.loaders import load_folder
from forgeai.intake.artifacts import (
    groundability_markdown,
    requirements_markdown,
    write_json,
    write_text,
)
from forgeai.intake.groundability import CorpusSignals, Retriever, check_groundability
from forgeai.intake.interviewer import AnswerMode, IntakeError, InterviewResult, run_interview
from forgeai.llm import LLMClient, get_llm
from forgeai.paths import portable_path
from forgeai.prompts import prompt_id
from forgeai.schemas.agent_config import ChunkingParams
from forgeai.schemas.groundability import GroundabilityPolicy, GroundabilityReport
from forgeai.schemas.requirements import Requirements

logger = logging.getLogger(__name__)

INTAKE_PROMPTS = ("intake_questions", "intake_auto_answers", "requirements_writer",
                  "requirements_coverage", "groundability_check", "doc_summary")


class IntakeOutcome(BaseModel):
    """Result of `run_intake`."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    run_id: str
    run_dir: Path
    requirements: Requirements
    report: GroundabilityReport
    interview: InterviewResult
    inventory: DocumentInventory
    collection_name: str | None
    blocked: bool
    warnings: list[str]
    artifacts: dict[str, Path]


def run_intake(
    brief: str,
    folder: str | Path,
    mode: AnswerMode = "auto",
    answers_file: str | Path | None = None,
    policy: GroundabilityPolicy | None = None,
    run_id: str | None = None,
    llm: LLMClient | None = None,
    ask: Callable[[str], str] | None = None,
    retriever: Retriever | None = None,
    summarize_docs: bool = True,
    runs_dir: Path | None = None,
    db_path: Path | str | None = None,
    preset_questions: list | None = None,
) -> IntakeOutcome:
    """Run inventory -> interview -> index -> groundability guard and write all artifacts.

    `retriever` may be injected (tests); otherwise the folder is indexed into a Chroma
    collection namespaced by the run id, which later stages can reuse.

    Raises:
        IntakeError: empty brief or no usable documents.
    """
    s = get_settings()
    llm = llm or get_llm()
    pol: GroundabilityPolicy = policy or s.groundability_policy
    conn = db.connect(db_path or s.db_path)
    if run_id is None or db.get_run(conn, run_id) is None:
        run_id = db.create_run(conn, brief, str(Path(folder).resolve()),
                               meta={"mode": mode, "policy": pol}, run_id=run_id)
    run_dir = (runs_dir or s.runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    db.update_run_status(conn, run_id, "intake")
    timings: dict[str, float] = {}
    artifacts: dict[str, Path] = {}

    def timed(name: str, fn: Callable[[], Any]) -> Any:
        t0 = time.perf_counter()
        try:
            return fn()
        finally:
            timings[name] = round(time.perf_counter() - t0, 2)

    try:
        if not brief or not brief.strip():
            raise IntakeError("the brief is empty")
        artifacts["brief"] = write_text(run_dir / "brief.txt", brief.strip())
        loaded = timed("load", lambda: load_folder(folder))
        inventory: DocumentInventory = timed("inventory", lambda: build_inventory(
            folder, llm=llm if summarize_docs else None, loaded=loaded))
        artifacts["inventory"] = write_json(run_dir / "inventory.json", inventory)
        artifacts["inventory_md"] = write_text(run_dir / "inventory.md", inventory.to_text())
        if not loaded.documents:
            raise IntakeError(f"no usable documents in {folder} (see inventory.md)")

        inv_topics = [t for f in inventory.files for t in f.topics]
        interview: InterviewResult = timed("interview", lambda: run_interview(
            llm, brief, inventory.to_text(), mode=mode, answers_file=answers_file, ask=ask,
            inventory_topics=inv_topics,
            column_names=[c for t in loaded.tables for c in t.columns],
            preset_questions=preset_questions))
        artifacts["questions"] = write_json(run_dir / "clarifying_questions.json", {
            "asked": [q.model_dump() for q in interview.questions],
            "dropped": [q.model_dump() for q in interview.dropped_questions],
            "answers": [qa.model_dump() for qa in interview.qa],
        })

        collection = None
        if retriever is None:
            collection = collection_name_for(run_id, "docs")
            timed("index", lambda: build_index(loaded.documents, ChunkingParams(), collection))

            def retriever(q: str, k: int) -> list:  # noqa: E306
                return retrieve(q, collection, top_k=k)

        corpus = CorpusSignals.build([d.text for d in loaded.documents],
                                     {t.source: list(t.columns) for t in loaded.tables})
        req, report = timed("groundability", lambda: check_groundability(
            interview.requirements, retriever, llm, policy=pol, corpus=corpus))
        report.restored_topics = list(interview.restored_topics)
        artifacts["requirements"] = write_json(run_dir / "requirements.json", req)
        artifacts["requirements_md"] = write_text(run_dir / "requirements.md",
                                                  requirements_markdown(req, report))
        artifacts["groundability"] = write_json(run_dir / "groundability_report.json", report)
        artifacts["groundability_md"] = write_text(run_dir / "groundability_report.md",
                                                   groundability_markdown(report))
        warnings = [*interview.warnings, *report.warnings]
        artifacts["log"] = write_json(run_dir / "intake_log.json", {
            "run_id": run_id, "mode": mode, "policy": pol, "folder": portable_path(folder),
            "collection": collection, "prompts": [prompt_id(p) for p in INTAKE_PROMPTS],
            "llm": {"provider": llm.provider_name, "model": llm.model},
            "usage": llm.usage.summary(), "timings_s": timings, "warnings": warnings,
            "blocked": report.blocked, "verdicts": report.counts(),
        })
        db.update_run_status(conn, run_id, "blocked" if report.blocked else "intake_done")
        return IntakeOutcome(run_id=run_id, run_dir=run_dir, requirements=req, report=report,
                             interview=interview, inventory=inventory, collection_name=collection,
                             blocked=report.blocked, warnings=warnings, artifacts=artifacts)
    except Exception:
        db.update_run_status(conn, run_id, "failed")
        raise
    finally:
        conn.close()
