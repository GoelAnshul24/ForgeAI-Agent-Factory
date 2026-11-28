"""Optional human-in-the-loop checkpoints (opt-in; `--auto` runs never stop here).

One abstraction, three supported decision points:

  requirements        after intake: the structured requirements, including the groundability
                      guard's must-answer / must-refuse classification
  agent_config        after generation, before eval generation: the declarative AgentConfig
  optimizer_proposal  before the optimizer evaluates a proposed config change

At each enabled checkpoint a `Reviewer` approves, edits or rejects the object. Edited objects
are JSON data validated by the same schemas/validators the pipeline uses (never code). Every
decision is appended to `runs/<id>/checkpoints.json` with provenance (who decided, when, what
changed), and the reviewed payload is kept under `checkpoints/`. A recorded decision is reused
on resume, so nobody is asked twice.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

CHECKPOINTS = ("requirements", "agent_config", "optimizer_proposal")
Action = Literal["approve", "edit", "reject"]
MAX_INVALID_EDITS = 3


class CheckpointError(RuntimeError):
    """A checkpoint could not be completed (e.g. repeated invalid edits)."""


class CheckpointDecision(BaseModel):
    """One recorded decision (provenance)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    key: str
    action: Action
    decided_by: str
    note: str = ""
    changed_fields: list[str] = Field(default_factory=list)
    payload_file: str | None = None
    original_sha256: str
    final_sha256: str
    decided_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class CheckpointRequest:
    """What a reviewer sees."""

    name: str
    key: str
    title: str
    summary: str
    payload: dict[str, Any]


@dataclass
class ReviewResult:
    """A reviewer's answer. `payload` is required for `edit`."""

    action: Action
    payload: dict[str, Any] | None = None
    note: str = ""


class Reviewer(Protocol):
    """Anything that can review a checkpoint request."""

    name: str

    def review(self, request: CheckpointRequest, problem: str | None = None) -> ReviewResult:
        """Return a decision; `problem` explains why a previous edit was invalid."""


def parse_checkpoints(spec: str | None) -> set[str]:
    """'requirements,agent_config' / 'all' / None -> set of checkpoint names (validated)."""
    if not spec:
        return set()
    names = {s.strip() for s in spec.split(",") if s.strip()}
    if "all" in names:
        return set(CHECKPOINTS)
    unknown = names - set(CHECKPOINTS)
    if unknown:
        raise ValueError(f"unknown checkpoint(s) {sorted(unknown)}; choose from {CHECKPOINTS}")
    return names


def _sha(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def changed_fields(before: dict[str, Any], after: dict[str, Any], prefix: str = "") -> list[str]:
    """Dotted paths of fields that differ (nested dicts are walked; lists compared whole)."""
    out = []
    for k in sorted(set(before) | set(after)):
        a, b = before.get(k), after.get(k)
        path = f"{prefix}{k}"
        if isinstance(a, dict) and isinstance(b, dict):
            out += changed_fields(a, b, path + ".")
        elif a != b:
            out.append(path)
    return out


class CheckpointManager:
    """Runs enabled checkpoints, validates edits and records decisions for one run."""

    def __init__(self, run_dir: Path, enabled: set[str] | None = None,
                 reviewer: Reviewer | None = None) -> None:
        """No `enabled` checkpoints (the default) means every call approves silently."""
        self.run_dir = Path(run_dir)
        self.enabled = set(enabled or ())
        unknown = self.enabled - set(CHECKPOINTS)
        if unknown:
            raise ValueError(f"unknown checkpoint(s) {sorted(unknown)}")
        if self.enabled and reviewer is None:
            raise ValueError("checkpoints are enabled but no reviewer was given")
        self.reviewer = reviewer
        self.log_path = self.run_dir / "checkpoints.json"

    def is_enabled(self, name: str) -> bool:
        """True if `name` is an enabled checkpoint."""
        return name in self.enabled

    def decisions(self) -> list[CheckpointDecision]:
        """All recorded decisions (empty when none)."""
        if not self.log_path.is_file():
            return []
        data = json.loads(self.log_path.read_text("utf-8"))
        return [CheckpointDecision.model_validate(d) for d in data.get("decisions", [])]

    def recorded(self, name: str, key: str) -> CheckpointDecision | None:
        """The decision already recorded for (name, key), if any."""
        return next((d for d in self.decisions() if d.name == name and d.key == key), None)

    def check(self, name: str, key: str, payload: dict[str, Any],
              validate: Callable[[dict[str, Any]], dict[str, Any]], title: str = "",
              summary: str = "") -> tuple[Action, dict[str, Any]]:
        """Ask the reviewer (once) and return `(action, payload to use)`.

        `validate` must return the normalised payload or raise (ValidationError/ValueError);
        an invalid edit is sent back to the reviewer with the problem, at most 3 times.
        """
        if name not in self.enabled:
            return "approve", payload
        prev = self.recorded(name, key)
        if prev is not None:
            if prev.action == "edit" and prev.payload_file:
                return "edit", json.loads((self.run_dir / prev.payload_file).read_text("utf-8"))
            return prev.action, payload
        req = CheckpointRequest(name=name, key=key, title=title or name, summary=summary,
                                payload=payload)
        problem = None
        for _ in range(MAX_INVALID_EDITS):
            res = self.reviewer.review(req, problem)  # type: ignore[union-attr]
            if res.action != "edit":
                return res.action, self._record(name, key, res, payload, payload)
            try:
                final = validate(dict(res.payload or {}))
            except (ValidationError, ValueError) as exc:
                problem = f"edit rejected by validation: {exc}"[:2000]
                continue
            try:  # compare like with like (validation fills defaults)
                original = validate(dict(payload))
            except (ValidationError, ValueError):
                original = payload
            return "edit", self._record(name, key, res, original, final)
        raise CheckpointError(f"{name}: {MAX_INVALID_EDITS} invalid edits; last problem: {problem}")

    def _record(self, name: str, key: str, res: ReviewResult, original: dict[str, Any],
                final: dict[str, Any]) -> dict[str, Any]:
        folder = self.run_dir / "checkpoints"
        folder.mkdir(parents=True, exist_ok=True)
        safe_key = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in key)
        payload_file = f"checkpoints/{name}--{safe_key}.json"
        (self.run_dir / payload_file).write_text(json.dumps(final, indent=2, default=str),
                                                 encoding="utf-8")
        dec = CheckpointDecision(
            name=name, key=key, action=res.action, note=res.note,
            decided_by=getattr(self.reviewer, "name", type(self.reviewer).__name__),
            changed_fields=changed_fields(original, final) if res.action == "edit" else [],
            payload_file=payload_file, original_sha256=_sha(original), final_sha256=_sha(final))
        all_decisions = self.decisions() + [dec]
        self.log_path.write_text(json.dumps(
            {"decisions": [d.model_dump() for d in all_decisions]}, indent=2), encoding="utf-8")
        return final


# --- reviewers --------------------------------------------------------------------------------

class FileReviewer:
    """Decisions from a JSON file (non-interactive, scriptable, testable).

    Format: `{"<name>" or "<name>:<key>": {"action": "approve|edit|reject",
    "patch": {...} (edit: shallow-merged into the payload) or "payload": {...}, "note": ""}}`.
    A checkpoint without an entry is approved, and the note says so.
    """

    name = "decisions-file"

    def __init__(self, path: Path | str | None = None,
                 decisions: dict[str, Any] | None = None) -> None:
        """Load decisions from `path` or take them directly."""
        self.decisions = decisions if decisions is not None else json.loads(
            Path(path).read_text("utf-8"))  # type: ignore[arg-type]

    def review(self, request: CheckpointRequest, problem: str | None = None) -> ReviewResult:
        """Look up `name:key`, then `name`."""
        if problem:
            raise CheckpointError(f"{request.name}: the decisions file's edit is invalid: "
                                  f"{problem}")
        d = self.decisions.get(f"{request.name}:{request.key}") or \
            self.decisions.get(request.name)
        if not d:
            return ReviewResult("approve", note="no entry in the decisions file: approved")
        action = d.get("action", "approve")
        if action == "edit":
            payload = d.get("payload") or {**request.payload, **(d.get("patch") or {})}
            return ReviewResult("edit", payload, d.get("note", ""))
        if action not in ("approve", "reject"):
            raise CheckpointError(f"invalid action {action!r} for {request.name}")
        return ReviewResult(action, None, d.get("note", ""))


class ConsoleReviewer:
    """Interactive terminal review. Edits happen in a JSON file the user opens in an editor.

    `read`/`write` are injectable so tests never need a real terminal.
    """

    name = "console"

    def __init__(self, edit_dir: Path, read: Callable[[str], str] = input,
                 write: Callable[[str], None] = print) -> None:
        """`edit_dir` receives `<name>.edit.json` files for editing."""
        self.edit_dir = Path(edit_dir)
        self.read, self.write = read, write

    def review(self, request: CheckpointRequest, problem: str | None = None) -> ReviewResult:
        """Show the summary, then ask approve / edit / reject."""
        self.write(f"\n=== Checkpoint: {request.title} ({request.name}, {request.key}) ===")
        if problem:
            self.write(f"!! {problem}")
        self.write(request.summary)
        while True:
            ans = self.read("[a]pprove / [e]dit / [r]eject > ").strip().lower()[:1]
            if ans in ("", "a"):
                return ReviewResult("approve", note=self.read("note (optional) > ").strip())
            if ans == "r":
                return ReviewResult("reject", note=self.read("reason > ").strip())
            if ans == "e":
                self.edit_dir.mkdir(parents=True, exist_ok=True)
                path = self.edit_dir / f"{request.name}.edit.json"
                path.write_text(json.dumps(request.payload, indent=2, default=str), "utf-8")
                self.read(f"Edit {path} (JSON data only), save it, then press Enter > ")
                try:
                    payload = json.loads(path.read_text("utf-8"))
                except json.JSONDecodeError as exc:
                    self.write(f"!! not valid JSON: {exc}")
                    continue
                return ReviewResult("edit", payload, self.read("note (optional) > ").strip())


def make_reviewer(run_dir: Path, decisions_file: str | None) -> Reviewer:
    """Decisions file if given, else the console (which needs a terminal)."""
    if decisions_file:
        return FileReviewer(decisions_file)
    if not sys.stdin.isatty():
        raise ValueError("checkpoints need a terminal or --checkpoint-file decisions.json")
    return ConsoleReviewer(Path(run_dir) / "checkpoints")


# --- validators for the supported payloads ----------------------------------------------------

def validate_requirements(payload: dict[str, Any]) -> dict[str, Any]:
    """Schema-validate edited requirements."""
    from forgeai.schemas.requirements import Requirements

    return Requirements.model_validate(payload).model_dump(mode="json")


def validate_agent_config(payload: dict[str, Any], requirements: Any = None) -> dict[str, Any]:
    """Schema + generator-validator check of an edited AgentConfig (errors are fatal)."""
    from forgeai.generator.validator import validate_agent_config as _validate
    from forgeai.schemas.agent_config import AgentConfig
    from forgeai.tools.registry import default_registry

    cfg = AgentConfig.model_validate(payload)
    report = _validate(cfg, default_registry(tables={}), requirements)
    if not report.ok:
        raise ValueError("; ".join(report.errors))
    return cfg.model_dump(mode="json")


def requirements_summary(payload: dict[str, Any]) -> str:
    """Short text shown at the requirements checkpoint."""
    lines = [f"Scope: {payload.get('scope', '')}",
             f"Must answer: {', '.join(payload.get('must_answer_topics', [])) or '-'}",
             f"Must refuse: {', '.join(payload.get('must_refuse_topics', [])) or '-'}"]
    for f in payload.get("groundability_flags", []) or []:
        lines.append(f"  guard: {f.get('topic')} -> {f.get('status')}")
    return "\n".join(lines)


def agent_config_summary(payload: dict[str, Any]) -> str:
    """Short text shown at the agent-config checkpoint."""
    r, c = payload.get("retrieval", {}), payload.get("chunking", {})
    return "\n".join([
        f"Agent: {payload.get('name')} (version {payload.get('version')})",
        f"Tools: {', '.join(payload.get('tools', [])) or 'none'}",
        f"Chunking: {c.get('strategy')} {c.get('chunk_size')}/{c.get('chunk_overlap')}; "
        f"retrieval top_k {r.get('top_k')}, floor {r.get('similarity_threshold')}",
        f"Refusal: min top score {payload.get('refusal_policy', {}).get('min_top_score')}"])
