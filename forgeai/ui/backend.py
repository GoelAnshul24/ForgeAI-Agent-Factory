"""UI adapter: everything the Streamlit app needs from ForgeAI, without importing Streamlit.

The UI never re-implements a stage. It reads the artifacts the pipeline writes (the source of
truth), starts the existing `pipeline.run_factory` in a background thread (the same pattern as the
REST API worker), and chats through the existing generic `runtime.Agent`.

Everything here is importable and testable without a browser, an LLM or the network.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from forgeai.config import PROJECT_ROOT, get_settings

DEMOS_DIR = PROJECT_ROOT / "demos"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")

# Pipeline stages as the UI names them (pipeline stage -> label). Intake includes the
# groundability guard, which runs inside the intake stage.
STAGE_LABELS: dict[str, str] = {
    "intake": "Intake + groundability",
    "generate": "Agent generation",
    "evalgen": "Eval generation",
    "eval": "Baseline evaluation",
    "optimize": "Optimization",
    "report": "Final report",
}

# Artifacts worth showing, in reading order: (relative path, label).
KEY_ARTIFACTS: list[tuple[str, str]] = [
    ("final_report.md", "Final report"),
    ("requirements.md", "Requirements"),
    ("groundability_report.md", "Groundability report"),
    ("agent_config.md", "Agent definition (readable)"),
    ("final_agent_config.json", "Final agent config (JSON)"),
    ("agent_config.json", "Generated agent config (JSON)"),
    ("evals.md", "Eval set"),
    ("iterations.md", "Optimization log"),
    ("iterations.json", "Optimization log (JSON)"),
    ("clarifying_questions.json", "Clarifying questions"),
    ("inventory.md", "Document inventory"),
    ("brief.txt", "Brief"),
]
VIEWABLE_SUFFIXES = {".md", ".json", ".txt", ".jsonl", ".log", ".csv"}
MAX_VIEW_BYTES = 2_000_000


SHOWCASE_FACTORY_MSG = ("Full agent generation is available when ForgeAI is run locally or with "
                        "a configured hosted worker/model.")
SHOWCASE_CHAT_MSG = ("Live agent chat requires a configured model provider. Clone/run ForgeAI "
                     "locally to use the full agent runtime.")


class ShowcaseDisabled(RuntimeError):
    """An action that needs a model or writes runs was requested in the public showcase."""


def showcase_mode() -> bool:
    """True in the read-only public showcase (`FORGEAI_SHOWCASE_MODE=true`)."""
    return bool(get_settings().showcase_mode)


def _guard(action: str) -> None:
    if showcase_mode():
        raise ShowcaseDisabled(f"{action} is disabled in the public showcase. "
                               + (SHOWCASE_CHAT_MSG if "chat" in action else
                                  SHOWCASE_FACTORY_MSG))


class ArtifactError(ValueError):
    """A requested artifact is outside the run folder, missing, or not viewable."""


# --- run discovery ----------------------------------------------------------------------------

@dataclass(frozen=True)
class RunRef:
    """A run folder the UI can show: a committed demo or a local run under runs/."""

    key: str            # stable identifier used in the UI ("demo:hr", "run:<id>")
    label: str
    kind: str           # "demo" | "run"
    path: Path

    @property
    def is_demo(self) -> bool:
        """True for committed demo runs."""
        return self.kind == "demo"


def list_demos(demos_dir: Path | None = None) -> list[RunRef]:
    """Committed demos: demos/<name>/run with an eval set."""
    root = Path(demos_dir or DEMOS_DIR)
    out = []
    for d in sorted(root.glob("*/run")):
        if (d / "evals.json").is_file() or (d / "requirements.json").is_file():
            name = d.parent.name
            out.append(RunRef(key=f"demo:{name}", label=f"{_title(name)} demo", kind="demo",
                              path=d))
    return out


def list_local_runs(runs_dir: Path | None = None) -> list[RunRef]:
    """Local runs under runs/ (newest first). Internal folders (`_…`, chroma) are skipped."""
    root = Path(runs_dir or get_settings().runs_dir)
    if not root.is_dir():
        return []
    dirs = [d for d in root.iterdir() if d.is_dir() and not d.name.startswith(("_", "."))
            and d.name != "chroma" and (d / "brief.txt").is_file()]
    dirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    return [RunRef(key=f"run:{d.name}", label=d.name, kind="run", path=d) for d in dirs]


def list_all_runs(demos_dir: Path | None = None, runs_dir: Path | None = None) -> list[RunRef]:
    """Demos first, then local runs. The public showcase lists the committed demos only."""
    if showcase_mode():
        return list_demos(demos_dir)
    return list_demos(demos_dir) + list_local_runs(runs_dir)


def _title(name: str) -> str:
    return name.upper() if len(name) <= 3 else name.replace("_", " ").replace("-", " ").title()


# --- safe artifact access ---------------------------------------------------------------------

def safe_artifact(run_dir: Path, rel: str) -> Path:
    """Resolve `rel` inside `run_dir`, refusing anything that escapes it.

    Raises:
        ArtifactError: absolute paths, `..` escapes, missing files and non-text types.
    """
    if not rel or Path(rel).is_absolute() or "\x00" in rel:
        raise ArtifactError(f"invalid artifact path {rel!r}")
    base = Path(run_dir).resolve()
    target = (base / rel).resolve()
    if base != target and base not in target.parents:
        raise ArtifactError(f"{rel!r} is outside the run folder")
    if not target.is_file():
        raise ArtifactError(f"{rel!r} does not exist")
    if target.suffix.lower() not in VIEWABLE_SUFFIXES:
        raise ArtifactError(f"{rel!r} is not a viewable text artifact")
    return target


def read_artifact(run_dir: Path, rel: str) -> str:
    """Text of one artifact (size-capped), via `safe_artifact`."""
    p = safe_artifact(run_dir, rel)
    if p.stat().st_size > MAX_VIEW_BYTES:
        raise ArtifactError(f"{rel!r} is too large to display ({p.stat().st_size} bytes)")
    return p.read_text("utf-8", errors="replace")


def list_artifacts(run_dir: Path) -> list[str]:
    """Every viewable artifact in a run folder (relative POSIX paths): key ones first."""
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        return []
    key = [p for p, _ in KEY_ARTIFACTS if (run_dir / p).is_file()]
    rest = sorted(str(p.relative_to(run_dir)).replace("\\", "/") for p in run_dir.rglob("*")
                  if p.is_file() and p.suffix.lower() in VIEWABLE_SUFFIXES)
    return key + [r for r in rest if r not in key]


def _json(run_dir: Path, rel: str) -> Any:
    p = Path(run_dir) / rel
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


# --- run summary ------------------------------------------------------------------------------

@dataclass
class IterationRow:
    """One optimizer iteration as the UI shows it."""

    iteration: int
    operator: str
    category: str
    what_changed: str
    pass_before: float
    pass_after: float | None
    mean_before: float | None
    mean_after: float | None
    fixed: list[str]
    regressions: list[str]
    unstable: list[str]
    accepted: bool | None
    decision: str


@dataclass
class FailedCase:
    """A case that still fails in the final iteration."""

    case_id: str
    subtype: str | None
    question: str
    answer: str
    flags: list[str]
    category: str | None = None
    evidence: list[str] = field(default_factory=list)


@dataclass
class RunSummary:
    """Everything the results pages show, read from a run folder's artifacts."""

    path: Path
    run_id: str
    agent_name: str | None = None
    brief: str | None = None
    status: str = "unknown"            # completed | partial | in progress | not started
    requirements: dict[str, Any] | None = None
    groundability: dict[str, Any] | None = None
    config: dict[str, Any] | None = None
    config_is_final: bool = False
    evals: dict[str, Any] | None = None
    baseline: dict[str, Any] | None = None
    final: dict[str, Any] | None = None
    final_iteration: int | None = None
    stop_reason: str | None = None
    decoding: dict[str, Any] | None = None
    recheck: bool = False
    iterations: list[IterationRow] = field(default_factory=list)
    failed: list[FailedCase] = field(default_factory=list)
    has_report: bool = False

    @property
    def eval_count(self) -> int | None:
        """Number of eval cases, if an eval set exists."""
        return len(self.evals["cases"]) if self.evals else None

    @property
    def tools(self) -> list[str]:
        """Tools attached to the shown config."""
        return list((self.config or {}).get("tools") or [])

    @property
    def tool_decisions(self) -> list[dict[str, Any]]:
        """One reasoned decision per registry tool."""
        return list(((self.config or {}).get("design_notes") or {}).get("tool_decisions") or [])

    @property
    def scorecard(self) -> dict[str, Any] | None:
        """The final accepted scorecard, else the baseline."""
        return self.final or self.baseline


def _pass_rate(sc: dict[str, Any] | None) -> float | None:
    if not sc or not sc.get("total"):
        return None
    return sc["passed"] / sc["total"]


def pass_rate(sc: dict[str, Any] | None) -> float | None:
    """Pass rate of a scorecard dict (None when missing or empty)."""
    return _pass_rate(sc)


def load_summary(run_dir: Path, classify: bool = True) -> RunSummary:
    """Read a run folder into a `RunSummary`. Missing artifacts simply stay None/empty."""
    run_dir = Path(run_dir)
    s = RunSummary(path=run_dir, run_id=run_dir.name)
    brief = run_dir / "brief.txt"
    s.brief = brief.read_text("utf-8").strip() if brief.is_file() else None
    s.requirements = _json(run_dir, "requirements.json")
    s.groundability = _json(run_dir, "groundability_report.json")
    final_cfg = _json(run_dir, "final_agent_config.json")
    s.config = final_cfg or _json(run_dir, "agent_config.json")
    s.config_is_final = final_cfg is not None
    if s.config:
        s.agent_name = s.config.get("name")
        s.run_id = (s.config.get("provenance") or {}).get("run_id") or s.run_id
    s.evals = _json(run_dir, "evals.json")
    its = _json(run_dir, "iterations.json")
    s.baseline = _json(run_dir, "iter_0/scorecard.json")
    if its:
        s.baseline = its.get("baseline") or s.baseline
        s.final = its.get("final")
        s.final_iteration = its.get("final_iteration")
        s.stop_reason = its.get("stop_reason")
        s.decoding = its.get("decoding")
        s.recheck = bool(its.get("recheck"))
        for e in its.get("entries", []):
            s.iterations.append(IterationRow(
                iteration=e["iteration"], operator=e.get("operator", ""),
                category=e.get("target_category", "") + (f"/{e['failure_subtype']}"
                                                         if e.get("failure_subtype") else ""),
                what_changed=e.get("what_changed", ""), pass_before=e.get("score_before", 0.0),
                pass_after=e.get("score_after"), mean_before=e.get("mean_score_before"),
                mean_after=e.get("mean_score_after"), fixed=e.get("fixed", []),
                regressions=e.get("regressions", []), unstable=e.get("unstable", []),
                accepted=e.get("accepted"), decision=e.get("decision_reason", "")))
    s.has_report = (run_dir / "final_report.md").is_file()
    report_text = (run_dir / "final_report.md").read_text("utf-8") if s.has_report else ""
    if s.has_report and "PARTIAL" not in report_text[:400]:
        s.status = "completed"
    elif s.has_report:
        s.status = "partial"
    elif (run_dir / "requirements.json").is_file():
        s.status = "in progress"
    else:
        s.status = "not started"
    s.failed = load_failed_cases(run_dir, s.final_iteration or 0, classify=classify)
    return s


def load_failed_cases(run_dir: Path, iteration: int = 0, classify: bool = True
                      ) -> list[FailedCase]:
    """Failed cases of one iteration, with the optimizer's deterministic failure category."""
    rows = _json(run_dir, f"iter_{iteration}/results.json")
    if not rows:
        return []
    out = []
    for r in rows:
        res = r.get("result", {})
        if res.get("passed"):
            continue
        out.append(FailedCase(case_id=res.get("case_id", "?"), subtype=res.get("subtype"),
                              question=res.get("question", ""), answer=res.get("answer", ""),
                              flags=list(res.get("failure_flags") or [])))
    if classify and out:
        _classify(run_dir, rows, out)
    return out


def _classify(run_dir: Path, rows: list[dict[str, Any]], failed: list[FailedCase]) -> None:
    """Attach the optimizer classifier's category (deterministic: no LLM tie-break)."""
    try:
        from forgeai.optimizer.classifier import classify_all
        from forgeai.schemas.evals import GeneratedEvalSet
        from forgeai.schemas.judge import CaseResult

        evalset = GeneratedEvalSet.model_validate_json(
            (run_dir / "evals.json").read_text("utf-8"))
        cases = {c.id: c for c in evalset.cases}
        results = [CaseResult.model_validate(r["result"]) for r in rows]
        agent_rows = {r["result"]["case_id"]: r.get("agent", {}) for r in rows}
        cfg = _json(run_dir, "final_agent_config.json") or _json(run_dir, "agent_config.json")
        min_top = ((cfg or {}).get("refusal_policy") or {}).get("min_top_score", 0.30)
        by_id = {c.case_id: c for c in classify_all(results, cases, agent_rows, min_top, None)}
        for f in failed:
            c = by_id.get(f.case_id)
            if c:
                f.category = c.category.value + (f"/{c.subtype}" if c.subtype else "")
                f.evidence = list(c.evidence)
    except Exception:  # noqa: BLE001 - categories are a nicety; the table still shows
        return


# --- capabilities (core requirements) ---------------------------------------------------------

CAPABILITIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("Intake interviewer", "clarifying questions + structured requirements",
     ("clarifying_questions.json", "requirements.json")),
    ("Groundability guard", "flags brief topics the documents cannot support",
     ("groundability_report.json",)),
    ("Agent generator", "declarative config: prompt, retrieval, tools, output contract",
     ("agent_config.json",)),
    ("Eval generator", "answerable, out-of-scope and edge cases with sources and key facts",
     ("evals.json",)),
    ("Judge", "deterministic checks + bias-defended LLM judge, per case",
     ("iter_0/scorecard.json", "iter_0/results.json")),
    ("Critic–optimizer loop", "classify failures, targeted fix, re-evaluate (max 3)",
     ("iterations.json",)),
    ("Honest reporting", "per-iteration scorecard and what still fails",
     ("final_report.md",)),
    ("Runnable agent", "generic runtime loads any generated config",
     ("final_agent_config.json",)),
]


def capability_evidence(runs: list[RunRef]) -> list[dict[str, Any]]:
    """For each core capability: which of `runs` contain its artifacts (read from disk)."""
    out = []
    for name, what, files in CAPABILITIES:
        present = [r.label for r in runs if all((r.path / f).is_file() for f in files)]
        out.append({"capability": name, "what": what, "evidence": ", ".join(files),
                    "present_in": present, "ok": bool(runs) and len(present) == len(runs)})
    return out


# --- progress of a (running) factory run -----------------------------------------------------

@dataclass
class StageState:
    """One pipeline stage's state, read from logs/events.jsonl."""

    stage: str
    label: str
    status: str = "pending"            # pending | running | done | skipped | failed
    seconds: float | None = None
    llm_calls: int | None = None
    detail: str = ""


def read_events(run_dir: Path) -> list[dict[str, Any]]:
    """All pipeline events of a run (empty when none yet). Bad lines are ignored."""
    p = Path(run_dir) / "logs" / "events.jsonl"
    if not p.is_file():
        return []
    out = []
    for line in p.read_text("utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def stage_progress(run_dir: Path) -> tuple[list[StageState], dict[str, Any] | None]:
    """Per-stage state from the latest pipeline attempt, and its `run_finished` event (if any).

    Only events after the last `run_started` count, so a resumed run shows its own progress.
    """
    events = read_events(run_dir)
    starts = [i for i, e in enumerate(events) if e.get("type") == "run_started"]
    events = events[starts[-1]:] if starts else events
    states = {k: StageState(stage=k, label=v) for k, v in STAGE_LABELS.items()}
    finished = None
    for e in events:
        st = states.get(e.get("stage", ""))
        t = e.get("type")
        if st is not None:
            if t == "stage_started":
                st.status = "running"
            elif t == "stage_finished":
                st.status, st.seconds, st.llm_calls = "done", e.get("seconds"), e.get("llm_calls")
                st.detail = _stage_detail(e)
            elif t == "stage_skipped":
                st.status, st.detail = "skipped", e.get("reason", "")
            elif t == "stage_failed":
                st.status, st.detail = "failed", str(e.get("error", ""))[:300]
        if t == "run_finished":
            finished = e
    return list(states.values()), finished


def _stage_detail(e: dict[str, Any]) -> str:
    skip = {"ts", "type", "stage", "seconds", "llm_calls"}
    parts = []
    for k, v in e.items():
        if k in skip or isinstance(v, (dict, list)):
            continue
        parts.append(f"{k}: {round(v, 3) if isinstance(v, float) else v}")
    return ", ".join(parts)


# --- starting a factory run ------------------------------------------------------------------

@dataclass
class FactorySettings:
    """The run controls the UI exposes (all optional; defaults = the CLI defaults)."""

    eval_target: int = 24
    max_iterations: int = 3
    optimize_target: float = 0.85
    max_llm_calls: int | None = None
    max_minutes: float | None = None
    skip_optimize: bool = False


_WORKERS: dict[str, threading.Thread] = {}
_LOCK = threading.Lock()


def supported_extensions() -> list[str]:
    """Document types the loaders accept (e.g. ['.csv', '.docx', ...])."""
    from forgeai.docproc.loaders import SUPPORTED_EXTENSIONS

    return sorted(SUPPORTED_EXTENSIONS)


def safe_filename(name: str) -> str:
    """Basename only, no hidden files, a supported extension; raises ValueError otherwise."""
    base = Path(str(name).replace("\\", "/")).name.strip()
    if not base or base.startswith(".") or base in {".", ".."}:
        raise ValueError(f"invalid file name {name!r}")
    if Path(base).suffix.lower() not in supported_extensions():
        raise ValueError(f"unsupported file type {base!r}; allowed: {supported_extensions()}")
    return base


def prepare_run(brief: str, files: list[tuple[str, bytes]], run_id: str | None = None,
                runs_dir: Path | None = None) -> Path:
    """Create runs/<run_id>/ with brief.txt and docs/ (validated uploads). Returns the folder.

    Raises:
        ValueError: brief too short, no documents, bad file names/types, too many/large files,
            invalid or existing run id.
    """
    from forgeai import db

    _guard("Factory execution")
    s = get_settings()
    brief = (brief or "").strip()
    if len(brief) < 20:
        raise ValueError("the brief must be at least 20 characters")
    if not files:
        raise ValueError("add at least one document")
    if len(files) > s.api_max_files:
        raise ValueError(f"at most {s.api_max_files} files")
    limit = int(s.api_max_upload_mb * 1024 * 1024)
    names = [safe_filename(n) for n, _ in files]
    if len(set(n.lower() for n in names)) != len(names):
        raise ValueError("two documents have the same file name")
    for (n, data) in files:
        if len(data) > limit:
            raise ValueError(f"{n} is larger than {s.api_max_upload_mb} MB")
        if not data:
            raise ValueError(f"{n} is empty")
    rid = run_id or db.new_run_id()
    if not RUN_ID_RE.match(rid):
        raise ValueError(f"invalid run id {rid!r}")
    root = Path(runs_dir or s.runs_dir)
    d = root / rid
    if d.exists():
        raise ValueError(f"run {rid} already exists")
    (d / "docs").mkdir(parents=True)
    (d / "brief.txt").write_text(brief + "\n", encoding="utf-8")
    for name, (_, data) in zip(names, files):
        (d / "docs" / name).write_bytes(data)
    return d


def start_factory(
    run_dir: Path,
    settings: FactorySettings | None = None,
    llm_factory: Callable[[], Any] | None = None,
    runner: Callable[..., Any] | None = None,
    db_path: Path | None = None,
) -> threading.Thread:
    """Run the EXISTING `pipeline.run_factory` for a prepared run folder in a daemon thread.

    Unattended (`--auto`) mode: clarifying questions are answered by recorded assumptions.
    Progress is read back from the run's events (`stage_progress`). A crash is written to the
    event log as `run_finished: failed`, exactly like the API worker.

    Raises:
        RuntimeError: if a run with this id is already running in this process.
    """
    from forgeai.pipeline import FactoryOptions, run_factory

    _guard("Factory execution")
    run_dir = Path(run_dir)
    rid = run_dir.name
    cfg = settings or FactorySettings()
    opts = FactoryOptions(mode="auto", eval_target=cfg.eval_target,
                          optimize_target=cfg.optimize_target,
                          max_iterations=cfg.max_iterations, max_llm_calls=cfg.max_llm_calls,
                          max_minutes=cfg.max_minutes, skip_optimize=cfg.skip_optimize)
    fn = runner or run_factory

    def work() -> None:
        try:
            llm = llm_factory() if llm_factory else None
            fn(None, run_dir / "docs", run_id=rid, options=opts, llm=llm,
               runs_dir=run_dir.parent, db_path=db_path)
        except Exception as exc:  # noqa: BLE001 - surface in the event log
            (run_dir / "logs").mkdir(exist_ok=True)
            with open(run_dir / "logs" / "events.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": time.time(), "type": "run_finished",
                                     "status": "failed",
                                     "error": f"{type(exc).__name__}: {exc}"}) + "\n")

    with _LOCK:
        w = _WORKERS.get(rid)
        if w and w.is_alive():
            raise RuntimeError(f"run {rid} is already running")
        t = threading.Thread(target=work, name=f"forgeai-ui-{rid}", daemon=True)
        _WORKERS[rid] = t
        t.start()
    return t


def is_running(run_id: str) -> bool:
    """True while this process's worker for `run_id` is alive."""
    w = _WORKERS.get(run_id)
    return bool(w and w.is_alive())


# --- chat -------------------------------------------------------------------------------------

def agent_config_path(run_dir: Path) -> Path | None:
    """The config to chat with: the optimizer's final config, else the generated one."""
    for name in ("final_agent_config.json", "agent_config.json"):
        p = Path(run_dir) / name
        if p.is_file():
            return p
    return None


def load_agent(config_path: Path, llm: Any = None, **kwargs: Any) -> Any:
    """Load the EXISTING generic runtime agent for a config (raises `AgentLoadError`)."""
    from forgeai.runtime import Agent

    _guard("Live chat")
    return Agent.from_config(config_path, llm=llm, **kwargs)


def chat_turn(agent: Any, question: str, history: list[dict[str, str]]) -> dict[str, Any]:
    """Ask the agent one question. Returns the contract fields plus a small debug view."""
    _guard("Live chat")
    resp = agent.answer(question, history=history)
    tr = resp.trace
    return {
        **resp.contract_view(),
        "refusal_kind": resp.refusal_kind,
        "citations_verified": resp.citations_verified,
        "debug": {
            "steps": list(tr.steps),
            "best_score": tr.best_score,
            "retrieved": [{"source": c.source, "section": c.section, "score": round(c.score, 3),
                           "in_context": c.in_context, "text": c.text[:600]}
                          for c in tr.retrieved],
            "tool_calls": [{"tool": t.tool, "args": t.args, "ok": t.ok,
                            "prefetched": t.prefetched, "error": t.error,
                            "output": json.dumps(t.output, default=str)[:800]}
                           for t in tr.tool_calls],
            "warnings": list(tr.warnings), "fallback": tr.fallback,
            "latency_ms": round(tr.latency_ms), "llm_calls": tr.llm_calls,
        },
    }


# --- system status ----------------------------------------------------------------------------

def system_status(timeout_s: float = 2.0) -> dict[str, Any]:
    """Provider/model configuration and whether the local Ollama model answers /api/tags.

    Never returns credential values: only whether a cloud key is configured. In the public
    showcase no model is needed, so nothing is probed (no network call).
    """
    import httpx

    s = get_settings()
    if s.showcase_mode:
        return {"mode": "showcase", "provider": s.llm_provider, "ollama_model": s.ollama_model,
                "ollama_url": None, "cloud_model": None,
                "cloud_key_configured": bool(s.cloud_api_key), "judge": s.judge_model or
                "(same as agent)", "eval_decoding": {"temperature": s.eval_temperature,
                                                     "seed": s.eval_seed},
                "ollama_reachable": None, "model_available": None, "error": None}
    out: dict[str, Any] = {
        "mode": "full", "provider": s.llm_provider, "ollama_model": s.ollama_model,
        "ollama_url": s.ollama_base_url,
        "cloud_model": s.cloud_model if s.llm_provider == "cloud" else None,
        "cloud_key_configured": bool(s.cloud_api_key),
        "judge": s.judge_model or "(same as agent)",
        "eval_decoding": {"temperature": s.eval_temperature, "seed": s.eval_seed},
        "ollama_reachable": False, "model_available": False, "error": None,
    }
    try:
        r = httpx.get(f"{s.ollama_base_url.rstrip('/')}/api/tags", timeout=timeout_s)
        r.raise_for_status()
        names = [m.get("name", "") for m in r.json().get("models", [])]
        out["ollama_reachable"] = True
        out["model_available"] = s.ollama_model in names or f"{s.ollama_model}:latest" in names
    except Exception as exc:  # noqa: BLE001 - status only
        out["error"] = f"{type(exc).__name__}"
    return out


# --- presentation data (read from committed files, never hard-coded) -------------------------

CHECKLIST = PROJECT_ROOT / "docs" / "REQUIREMENTS_CHECKLIST.md"
_CHECK_ROW = re.compile(r"^\|\s*(\d+)\s*\|[^|]*\|\s*([A-Z]+)")
_TESTS = re.compile(r"\*\*(\d+)\s+passed\*\*")


def checklist_status(path: Path | None = None) -> dict[str, Any]:
    """Core-requirement verdicts and the documented test count from docs/REQUIREMENTS_CHECKLIST.md.

    Returns `{"passed": n, "total": n, "tests_passed": n | None}`; zeros when the file is absent.
    """
    p = Path(path or CHECKLIST)
    out: dict[str, Any] = {"passed": 0, "total": 0, "tests_passed": None}
    if not p.is_file():
        return out
    for line in p.read_text("utf-8").splitlines():
        m = _CHECK_ROW.match(line)
        if m:
            out["total"] += 1
            out["passed"] += m.group(2) == "PASS"
    m = _TESTS.search(p.read_text("utf-8"))
    out["tests_passed"] = int(m.group(1)) if m else None
    return out


def suggested_questions(run_dir: Path, n: int = 4) -> list[str]:
    """Questions the selected agent is known to answer: answerable eval cases that PASSED in the
    final iteration, one per source document first (so suggestions cover the agent's scope).
    Falls back to the must-answer topics when no judged results exist."""
    run_dir = Path(run_dir)
    evals = _json(run_dir, "evals.json") or {}
    its = _json(run_dir, "iterations.json") or {}
    rows = _json(run_dir, f"iter_{its.get('final_iteration', 0) or 0}/results.json") or []
    passed = {r["result"]["case_id"] for r in rows if r.get("result", {}).get("passed")}
    cands = [c for c in evals.get("cases", []) if c.get("type") == "answerable"
             and c.get("subtype", "fact") == "fact" and c["id"] in passed
             and len(c.get("question", "")) <= 110]
    picked: list[str] = []
    seen_src: set[str] = set()
    for c in cands:                      # one per source document first
        src = (c.get("expected_sources") or ["?"])[0]
        if src not in seen_src:
            seen_src.add(src)
            picked.append(c["question"])
    for c in cands:
        if c["question"] not in picked:
            picked.append(c["question"])
    if not picked:
        topics = ((_json(run_dir, "requirements.json") or {}).get("must_answer_topics") or [])
        picked = [f"What do the documents say about {t}?" for t in topics]
    return picked[:n]


ARTIFACT_CATEGORIES = ["Final report", "Requirements", "Groundability", "Agent config",
                       "Evaluations", "Scorecards", "Iterations", "Logs", "Other"]


def artifact_category(rel: str) -> str:
    """The UI group of an artifact path (relative, POSIX)."""
    name = rel.rsplit("/", 1)[-1]
    if rel.startswith("logs/"):
        return "Logs"
    if name == "final_report.md":
        return "Final report"
    if name.startswith(("requirements.", "clarifying_questions", "brief.", "inventory.",
                        "intake_log")):
        return "Requirements"
    if name.startswith("groundability"):
        return "Groundability"
    if "agent_config" in name or name.startswith("generation_log"):
        return "Agent config"
    if name.startswith("scorecard"):
        return "Scorecards"
    if name.startswith(("evals.", "eval_generation_log", "results.", "failures.")):
        return "Evaluations"
    if name.startswith("iterations"):
        return "Iterations"
    return "Other"


def grouped_artifacts(run_dir: Path) -> dict[str, list[str]]:
    """`list_artifacts` grouped by `artifact_category`, in ARTIFACT_CATEGORIES order."""
    groups: dict[str, list[str]] = {c: [] for c in ARTIFACT_CATEGORIES}
    for rel in list_artifacts(run_dir):
        groups[artifact_category(rel)].append(rel)
    return {k: v for k, v in groups.items() if v}


# --- Step 12: run comparison, observability, checkpoints ------------------------------------

def compare_run_dirs(a: Path, b: Path) -> dict[str, Any]:
    """Side-by-side comparison of two runs for the UI.

    Always: headline metrics and config differences. Per-case fixed/regressed only when both
    runs were judged on the same eval set (same case ids and questions); otherwise
    `compatible` is False with the reason, and no per-case numbers are produced.
    """
    from forgeai.optimizer.fixes import config_diff
    from forgeai.regression import RegressionError, compare, compatibility, load_results
    from forgeai.schemas.agent_config import AgentConfig

    sa, sb = load_summary(Path(a), classify=False), load_summary(Path(b), classify=False)

    def head(s: RunSummary) -> dict[str, Any]:
        sc = s.scorecard
        return {"agent": s.agent_name, "run_id": s.run_id, "status": s.status,
                "eval_cases": s.eval_count, "passed": sc["passed"] if sc else None,
                "total": sc["total"] if sc else None, "pass_rate": pass_rate(sc),
                "mean_score": sc.get("mean_score") if sc else None,
                "iterations": len(s.iterations), "tools": s.tools}

    out: dict[str, Any] = {"a": head(sa), "b": head(sb), "config_diff": [],
                           "compatible": False, "compatibility": "", "regression": None}
    if sa.config and sb.config:
        try:
            out["config_diff"] = relevant_config_diff(
                config_diff(AgentConfig.model_validate(sa.config),
                            AgentConfig.model_validate(sb.config)),
                sa.config, sb.config)
        except Exception as exc:  # noqa: BLE001 - diff is informative only
            out["config_diff"] = [f"(configs could not be compared: {type(exc).__name__})"]
    try:
        ra, rb = load_results(Path(a), "A"), load_results(Path(b), "B")
    except RegressionError as exc:
        out["compatibility"] = f"no judged results to compare ({exc})"
        return out
    ok, why = compatibility(ra, rb)
    out["compatible"], out["compatibility"] = ok, why
    if ok:
        out["regression"] = compare(ra, rb)
    return out


_DIFF_SKIP = ("design_notes", "provenance", "description", "knowledge.collection_name",
              "system_prompt", "name", "version")


def relevant_config_diff(diff: list[str], a: dict[str, Any], b: dict[str, Any],
                         width: int = 160) -> list[str]:
    """Behaviour-relevant config differences: tools, retrieval, chunking, refusal, output and
    temperature; bookkeeping fields dropped, long values shortened, prompt changes summarised."""
    out = [d if len(d) <= width else d[: width - 1] + "…" for d in diff
           if not d.split(":", 1)[0].strip().startswith(_DIFF_SKIP)]
    pa, pb = a.get("system_prompt", ""), b.get("system_prompt", "")
    if pa != pb:
        out.insert(0, f"system_prompt: changed ({len(pa)} -> {len(pb)} characters)")
    return out


def observability_for(run_dir: Path) -> dict[str, Any] | None:
    """The run's observability summary (computed on the fly; never written from the UI)."""
    from forgeai.observability import build_observability

    if not (Path(run_dir) / "logs" / "events.jsonl").is_file():
        return None
    return build_observability(Path(run_dir))


def checkpoint_decisions(run_dir: Path) -> list[dict[str, Any]]:
    """Recorded human-checkpoint decisions (empty when the run used none)."""
    data = _json(Path(run_dir), "checkpoints.json") or {}
    return list(data.get("decisions", []))


def budget_info(run_dir: Path) -> dict[str, Any] | None:
    """budget.json of the run, if any."""
    return _json(Path(run_dir), "budget.json")


# --- public showcase: recorded (not live) agent answers ---------------------------------------

def _tool_summary(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Recorded tool calls in a readable form (tool, arguments, who called it, rows returned)."""
    out = []
    for t in calls:
        args = t.get("args") or {}
        if t.get("tool") == "csv_lookup" and args.get("key_column"):
            what = f"{args.get('key_column')} = {args.get('key_value')!r}"
        elif args.get("expression"):
            what = str(args["expression"])
        else:
            what = ", ".join(f"{k}={v}" for k, v in args.items() if k != "table")
        output = t.get("output") if isinstance(t.get("output"), dict) else {}
        out.append({"tool": t.get("tool", "?"), "call": what, "ok": bool(t.get("ok", True)),
                    "by": "runtime prefetch" if t.get("prefetched") else "model",
                    "rows": output.get("returned"), "table": output.get("table")})
    return out


def recorded_examples(run_dir: Path, n_answers: int = 4, n_refusals: int = 2
                      ) -> list[dict[str, Any]]:
    """Real answers the agent gave during the committed evaluation (final iteration).

    Answered cases that passed: one per expected source first, then cases that used a tool
    (if the agent has tools), up to `n_answers`. Then up to `n_refusals` passed out-of-scope
    cases with different refusal kinds. Everything is copied from results.json / evals.json;
    nothing is generated.
    """
    run_dir = Path(run_dir)
    its = _json(run_dir, "iterations.json") or {}
    it = its.get("final_iteration", 0) or 0
    rows = _json(run_dir, f"iter_{it}/results.json") or []
    evals = {c["id"]: c for c in (_json(run_dir, "evals.json") or {}).get("cases", [])}
    from forgeai.evals.gates import trivially_bad

    # weak generated questions (e.g. "what is not covered in the documents?") make poor
    # examples: skip what the eval generator's own quality gate would reject today
    passed = [r for r in rows if r.get("result", {}).get("passed")
              and trivially_bad(r["result"].get("question", "")) is None]
    answers = [r for r in passed if not r["result"].get("refused")
               and r["result"].get("type") in ("answerable", "edge_case")]
    picks: list[dict[str, Any]] = []
    seen_src: set[str] = set()
    for r in answers:
        if r["result"].get("type") != "answerable":
            continue
        src = ((evals.get(r["result"]["case_id"]) or {}).get("expected_sources") or ["?"])[0]
        if src not in seen_src:
            seen_src.add(src)
            picks.append(r)
    tool_rows = [r for r in answers if (r.get("agent") or {}).get("tool_calls")]
    if tool_rows and not any(r in tool_rows for r in picks):
        picks = picks[: max(0, n_answers - 1)]
    for r in tool_rows:
        if len(picks) >= n_answers:
            break
        if r not in picks:
            picks.append(r)
    for r in answers:
        if len(picks) >= n_answers:
            break
        if r not in picks:
            picks.append(r)
    picks = picks[:n_answers]
    kinds: set[str] = set()
    refusals = [r for r in passed if r["result"].get("type") == "out_of_scope"
                and r["result"].get("refused")]
    refusals.sort(key=lambda r: (r.get("agent") or {}).get("refusal_kind") is None)
    for r in refusals:
        kind = (r.get("agent") or {}).get("refusal_kind") or "model"
        if kind in kinds:
            continue
        kinds.add(kind)
        picks.append(r)
        if len(kinds) >= n_refusals:
            break
    out = []
    for r in picks:
        res, ag = r["result"], r.get("agent") or {}
        case = evals.get(res["case_id"]) or {}
        out.append({"case_id": res["case_id"], "type": res.get("type"),
                    "subtype": res.get("subtype"), "question": res.get("question", ""),
                    "answer": res.get("answer", ""), "sources": res.get("sources", []),
                    "expected_sources": case.get("expected_sources", []),
                    "refused": bool(res.get("refused")),
                    "refusal_kind": ag.get("refusal_kind"),
                    "refusal_reason": ag.get("refusal_reason"),
                    "confidence": ag.get("confidence"), "passed": bool(res.get("passed")),
                    "score": res.get("score"), "tools": _tool_summary(ag.get("tool_calls", [])),
                    "iteration": it,
                    "artifact": f"iter_{it}/results.json"})
    return out
