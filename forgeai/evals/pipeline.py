"""Eval generation over a run folder (after intake + generate).

Reads requirements.json, inventory.json and agent_config.json; retrieves through the agent's
own runtime index; writes evals.json, evals.md and eval_generation_log.json.
"""

from __future__ import annotations

import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from forgeai import db
from forgeai.config import get_settings
from forgeai.docproc.chunking import chunk_documents
from forgeai.docproc.inventory import DocumentInventory
from forgeai.evals.artifacts import evals_markdown
from forgeai.evals.generator import Embed, EvalGenerator, GenerationLog
from forgeai.intake.artifacts import write_json, write_text
from forgeai.llm import LLMClient, get_llm
from forgeai.runtime.agent import Agent, Retriever
from forgeai.schemas.evals import GeneratedEvalSet
from forgeai.schemas.requirements import Requirements


class EvalGenOutcome(BaseModel):
    """Result of `run_evalgen`."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    run_id: str
    evalset: GeneratedEvalSet
    log: GenerationLog
    artifacts: dict[str, Path]


def coverage_text(inv: DocumentInventory, answer_topics: list[str]) -> str:
    """What the documents cover, for the out-of-scope prompt."""
    lines = [f"Topics the assistant answers: {'; '.join(answer_topics) or '(none)'}"]
    for f in inv.files:
        bits = [f"- {f.source}"]
        if f.summary:
            bits.append(f": {f.summary}")
        if f.topics:
            bits.append(f" (topics: {'; '.join(f.topics)})")
        if f.csv_columns:
            bits.append(f" (table columns: {', '.join(f.csv_columns)})")
        lines.append("".join(bits))
    return "\n".join(lines)


def _default_embed() -> Embed:
    from forgeai.docproc.indexer import get_embedder

    return get_embedder().embed


def run_evalgen(
    run_dir: str | Path,
    target: int = 24,
    seed: int = 7,
    llm: LLMClient | None = None,
    retriever: Retriever | None = None,
    embed: Embed | None = None,
    db_path: str | Path | None = None,
) -> EvalGenOutcome:
    """Generate the eval set for a run folder that already has an agent_config.json.

    Raises:
        FileNotFoundError: if a required artifact is missing.
    """
    s = get_settings()
    run_dir = Path(run_dir)
    run_id = run_dir.name
    for needed in ("requirements.json", "inventory.json", "agent_config.json"):
        if not (run_dir / needed).is_file():
            raise FileNotFoundError(f"{run_dir / needed} not found; run intake and generate first")
    req = Requirements.model_validate_json((run_dir / "requirements.json").read_text("utf-8"))
    inv = DocumentInventory.model_validate_json((run_dir / "inventory.json").read_text("utf-8"))
    llm = llm or get_llm()
    agent = Agent.from_config(run_dir / "agent_config.json", llm=llm, retriever=retriever)
    cfg = agent.config
    chunks = chunk_documents(agent.documents, cfg.chunking)

    conn = db.connect(db_path or s.db_path)
    if db.get_run(conn, run_id) is None:
        db.create_run(conn, req.brief, str(agent.docs_dir), meta={"imported": True}, run_id=run_id)
    t0 = time.perf_counter()
    try:
        gen = EvalGenerator(
            llm, chunks, agent.retrieve, req,
            coverage_text=coverage_text(inv, cfg.answer_topics),
            answer_topics=cfg.answer_topics,
            min_top_score=cfg.refusal_policy.min_top_score, top_k=cfg.retrieval.top_k,
            has_tables=bool(agent.tables), has_calculator="calculator" in cfg.tools,
            embed=embed if embed is not None else _default_embed(), seed=seed,
            exclude_refuse_topics=list(cfg.refusal_policy.refuse_topic_exceptions)
            + [c.refuse_topic for c in cfg.design_notes.topic_conflicts])
        evalset, log = gen.generate(target)
        strict_ok, strict_error = True, None
        try:
            evalset.as_eval_set()
        except ValidationError as exc:
            strict_ok, strict_error = False, str(exc.errors()[0]["msg"])
        artifacts = {
            "evals": write_json(run_dir / "evals.json", evalset),
            "evals_md": write_text(run_dir / "evals.md", evals_markdown(evalset, log)),
            "log": write_json(run_dir / "eval_generation_log.json", {
                "run_id": run_id, "target": target, "seed": seed, "rounds": log.rounds,
                "counts_by_type": evalset.counts_by_type, "shortfall": evalset.shortfall,
                "meets_minimum": evalset.meets_minimum, "strict_evalset_valid": strict_ok,
                "strict_evalset_error": strict_error, "notes": log.notes,
                "drafted": log.drafted, "dropped": [d.model_dump() for d in log.dropped],
                "accepted": [{"id": c.id, "subtype": c.subtype, "question": c.question,
                              "round": c.provenance.round} for c in evalset.cases],
                "llm_failures": log.llm_failures, "prompts": evalset.prompts,
                "echo_facts_removed": log.echo_facts_removed,
                "irrelevant_facts_removed": log.irrelevant_facts_removed,
                "relaxed_oos_accepts": log.relaxed_accepts,
                "skipped_refuse_topics": log.skipped_refuse_topics,
                "chunks_total": len(chunks),
                "llm": {"provider": llm.provider_name, "model": llm.model},
                "usage": llm.usage.summary(), "seconds": round(time.perf_counter() - t0, 1),
            }),
        }
        db.update_run_status(conn, run_id, "evals_generated")
        return EvalGenOutcome(run_id=run_id, evalset=evalset, log=log, artifacts=artifacts)
    except Exception:
        db.update_run_status(conn, run_id, "failed")
        raise
    finally:
        conn.close()
