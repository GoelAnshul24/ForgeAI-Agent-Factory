"""FastAPI backend for the factory: create a run, upload documents, answer clarifying
questions, start the pipeline in a background worker, stream progress (SSE), browse artifacts
and chat with the generated agent.

Run:  python -m forgeai serve   (or: uvicorn forgeai.api.app:app)
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from forgeai import db
from forgeai.config import get_settings
from forgeai.docproc.loaders import SUPPORTED_EXTENSIONS
from forgeai.llm import LLMClient

RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
TEXT_SUFFIXES = {".md", ".json", ".txt", ".jsonl", ".csv", ".log"}


class CreateRun(BaseModel):
    """POST /runs body."""

    model_config = ConfigDict(extra="forbid")

    brief: str = Field(min_length=20, max_length=5000)
    run_id: str | None = Field(default=None, pattern=RUN_ID_RE.pattern)


class Answers(BaseModel):
    """POST /runs/{id}/answers body: one answer per question, in order (blank = assume)."""

    model_config = ConfigDict(extra="forbid")

    answers: list[str] = Field(max_length=5)


class StartRun(BaseModel):
    """POST /runs/{id}/start body."""

    model_config = ConfigDict(extra="forbid")

    eval_target: int = Field(default=24, ge=4, le=60)
    optimize_target: float = Field(default=0.85, ge=0, le=1)
    max_iterations: int = Field(default=3, ge=0, le=3)
    max_llm_calls: int | None = Field(default=None, ge=1)
    max_minutes: float | None = Field(default=None, gt=0)
    skip_optimize: bool = False
    summarize_docs: bool = True


class ChatRequest(BaseModel):
    """POST /runs/{id}/chat body."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=64)


def create_app(runs_dir: Path | None = None, db_path: Path | None = None,
               llm_factory: Callable[[], LLMClient] | None = None) -> FastAPI:
    """Build the app. Tests inject `runs_dir`, `db_path` and a fake `llm_factory`."""
    s = get_settings()
    runs = Path(runs_dir or s.runs_dir)
    dbp = Path(db_path or s.db_path)

    def make_llm() -> LLMClient:
        if llm_factory:
            return llm_factory()
        from forgeai.llm import get_llm

        return get_llm()

    app = FastAPI(title="ForgeAI", version="0.1.0",
                  description="The agent that builds agents: brief + documents -> tested agent.")
    app.add_middleware(CORSMiddleware, allow_origins=s.api_cors_origins, allow_methods=["*"],
                       allow_headers=["*"])
    workers: dict[str, threading.Thread] = {}
    agents: dict[str, Any] = {}
    sessions: dict[tuple[str, str], list[dict[str, str]]] = {}

    def run_dir(run_id: str) -> Path:
        if not RUN_ID_RE.match(run_id):
            raise HTTPException(400, "invalid run id")
        d = runs / run_id
        if not (d / "brief.txt").is_file():
            raise HTTPException(404, f"run {run_id} not found")
        return d

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/runs", status_code=201)
    def create_run(body: CreateRun) -> dict[str, Any]:
        conn = db.connect(dbp)
        try:
            rid = body.run_id or db.new_run_id()
            if db.get_run(conn, rid) is not None or (runs / rid).exists():
                raise HTTPException(409, f"run {rid} already exists")
            d = runs / rid
            (d / "docs").mkdir(parents=True)
            (d / "brief.txt").write_text(body.brief.strip() + "\n", encoding="utf-8")
            db.create_run(conn, body.brief.strip(), str((d / "docs").resolve()),
                          meta={"source": "api"}, run_id=rid)
        finally:
            conn.close()
        return {"run_id": rid, "status": "created"}

    @app.post("/runs/{run_id}/documents")
    async def upload(run_id: str, files: list[UploadFile] = File(...)) -> dict[str, Any]:
        d = run_dir(run_id) / "docs"
        if len(files) > s.api_max_files:
            raise HTTPException(413, f"at most {s.api_max_files} files per request")
        limit = int(s.api_max_upload_mb * 1024 * 1024)
        saved = []
        for f in files:
            name = Path(f.filename or "").name
            if not name or name.startswith("."):
                raise HTTPException(400, f"invalid file name {f.filename!r}")
            if Path(name).suffix.lower() not in SUPPORTED_EXTENSIONS:
                raise HTTPException(415, f"unsupported file type {name!r}; allowed: "
                                         f"{sorted(SUPPORTED_EXTENSIONS)}")
            data = await f.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(413, f"{name} exceeds {s.api_max_upload_mb} MB")
            if not data:
                raise HTTPException(400, f"{name} is empty")
            (d / name).write_bytes(data)
            saved.append({"name": name, "bytes": len(data)})
        return {"run_id": run_id, "saved": saved}

    @app.get("/runs/{run_id}/questions")
    def questions(run_id: str) -> dict[str, Any]:
        d = run_dir(run_id)
        qp = d / "questions.json"
        if not qp.is_file():
            if not any((d / "docs").iterdir()):
                raise HTTPException(409, "upload documents first")
            from forgeai.docproc.inventory import build_inventory
            from forgeai.intake.interviewer import generate_questions
            from forgeai.llm.base import LLMError

            inv = build_inventory(d / "docs")
            try:
                qs, _ = generate_questions(make_llm(), (d / "brief.txt").read_text("utf-8"),
                                           inv.to_text())
            except LLMError as exc:
                raise HTTPException(503, f"LLM unavailable: {exc}") from exc
            qp.write_text(json.dumps({"questions": [q.model_dump() for q in qs]}, indent=2),
                          encoding="utf-8")
        return json.loads(qp.read_text("utf-8"))

    @app.post("/runs/{run_id}/answers")
    def answers(run_id: str, body: Answers) -> dict[str, Any]:
        d = run_dir(run_id)
        qp = d / "questions.json"
        if not qp.is_file():
            raise HTTPException(409, "fetch GET /runs/{id}/questions first")
        n = len(json.loads(qp.read_text("utf-8"))["questions"])
        if len(body.answers) > n:
            raise HTTPException(422, f"{len(body.answers)} answers for {n} questions")
        (d / "answers.json").write_text(json.dumps({"answers": body.answers}, indent=2),
                                        encoding="utf-8")
        return {"run_id": run_id, "answers": len(body.answers), "questions": n}

    @app.post("/runs/{run_id}/start", status_code=202)
    def start(run_id: str, body: StartRun | None = None) -> dict[str, Any]:
        d = run_dir(run_id)
        if not any(p.is_file() for p in (d / "docs").iterdir()):
            raise HTTPException(409, "upload documents first")
        w = workers.get(run_id)
        if w and w.is_alive():
            raise HTTPException(409, "run already in progress")
        body = body or StartRun()
        from forgeai.pipeline import FactoryOptions, run_factory

        opts = FactoryOptions(mode="auto", eval_target=body.eval_target,
                              optimize_target=body.optimize_target,
                              max_iterations=body.max_iterations,
                              max_llm_calls=body.max_llm_calls, max_minutes=body.max_minutes,
                              skip_optimize=body.skip_optimize,
                              summarize_docs=body.summarize_docs)

        def work() -> None:
            try:
                run_factory(None, None, run_id=run_id, options=opts, llm=make_llm(),
                            runs_dir=runs, db_path=dbp)
            except Exception as exc:  # noqa: BLE001 - surface in the event stream
                (d / "logs").mkdir(exist_ok=True)
                with open(d / "logs" / "events.jsonl", "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"type": "run_finished", "status": "failed",
                                         "error": f"{type(exc).__name__}: {exc}"}) + "\n")

        t = threading.Thread(target=work, name=f"forgeai-{run_id}", daemon=True)
        workers[run_id] = t
        t.start()
        return {"run_id": run_id, "status": "started"}

    def read_events(d: Path) -> list[dict[str, Any]]:
        p = d / "logs" / "events.jsonl"
        if not p.is_file():
            return []
        return [json.loads(l) for l in p.read_text("utf-8").splitlines() if l.strip()]

    @app.get("/runs/{run_id}/status")
    def status(run_id: str) -> dict[str, Any]:
        d = run_dir(run_id)
        conn = db.connect(dbp)
        try:
            run = db.get_run(conn, run_id) or {}
            stages = db.get_stages(conn, run_id)
            scores = db.get_scores(conn, run_id)
        finally:
            conn.close()
        w = workers.get(run_id)
        events = read_events(d)
        return {"run_id": run_id, "status": run.get("status"), "running": bool(w and w.is_alive()),
                "stages": stages, "scores": scores, "last_event": events[-1] if events else None,
                "report_ready": (d / "final_report.md").is_file()}

    @app.get("/runs/{run_id}/events")
    def events(run_id: str, timeout_s: float = 3600.0) -> StreamingResponse:
        d = run_dir(run_id)

        def gen() -> Iterator[str]:
            sent, idle, t0 = 0, 0, time.monotonic()
            while time.monotonic() - t0 < timeout_s:
                evs = read_events(d)
                for ev in evs[sent:]:
                    yield f"event: {ev.get('type', 'message')}\ndata: {json.dumps(ev)}\n\n"
                    if ev.get("type") == "run_finished":
                        return
                idle = 0 if len(evs) > sent else idle + 1
                sent = len(evs)
                w = workers.get(run_id)
                if not (w and w.is_alive()) and idle >= 3:
                    yield "event: idle\ndata: {\"type\": \"idle\"}\n\n"
                    return
                time.sleep(0.3)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    @app.get("/runs/{run_id}/files")
    def files(run_id: str) -> dict[str, Any]:
        d = run_dir(run_id)
        out = [{"path": str(p.relative_to(d)).replace("\\", "/"), "bytes": p.stat().st_size}
               for p in sorted(d.rglob("*")) if p.is_file()]
        return {"run_id": run_id, "files": out}

    @app.get("/runs/{run_id}/files/{path:path}")
    def file(run_id: str, path: str):
        d = run_dir(run_id).resolve()
        target = (d / path).resolve()
        if d not in target.parents or not target.is_file():
            raise HTTPException(404, "file not found")
        media = "text/plain; charset=utf-8" if target.suffix in TEXT_SUFFIXES else None
        if target.suffix == ".json":
            media = "application/json"
        return FileResponse(target, media_type=media)

    @app.post("/runs/{run_id}/chat")
    def chat(run_id: str, body: ChatRequest) -> dict[str, Any]:
        d = run_dir(run_id)
        cfg = d / "final_agent_config.json"
        if not cfg.is_file():
            cfg = d / "agent_config.json"
        if not cfg.is_file():
            raise HTTPException(409, "no agent yet: start the run first")
        key = f"{run_id}:{cfg.stat().st_mtime_ns}"
        if key not in agents:
            from forgeai.runtime import Agent, AgentLoadError

            try:
                agents[key] = Agent.from_config(cfg, llm=make_llm())
            except AgentLoadError as exc:
                raise HTTPException(500, f"agent cannot be loaded: {exc}") from exc
        agent = agents[key]
        sid = body.session_id or uuid.uuid4().hex[:12]
        history = sessions.setdefault((run_id, sid), [])
        resp = agent.answer(body.message, history=history)
        history += [{"role": "user", "content": body.message},
                    {"role": "assistant", "content": resp.answer}]
        return {"session_id": sid, **resp.contract_view(), "refusal_kind": resp.refusal_kind,
                "citations_verified": resp.citations_verified}

    return app


app = create_app()
