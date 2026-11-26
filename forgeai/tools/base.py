"""Tool abstraction shared by every registry tool.

A tool is declarative metadata (name, description, when to use / not use, input schema)
plus a `_run` implementation. `Tool.run` is the only entry point: it validates input
against the Pydantic schema, enforces a timeout, catches every exception, and caps the
output size, so a tool can never crash or flood the agent that calls it.
"""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

MAX_OUTPUT_CHARS = 6000


class ToolResult(BaseModel):
    """Structured outcome of a tool call. Exactly one of `output` / `error` is meaningful."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    ok: bool
    output: Any = None
    error: str | None = None
    latency_ms: float = 0.0

    def to_llm_text(self) -> str:
        """Compact JSON rendering to feed back to a model."""
        payload = {"tool": self.tool, "ok": self.ok}
        payload["output" if self.ok else "error"] = self.output if self.ok else self.error
        return json.dumps(payload, ensure_ascii=False, default=str)


class ToolError(Exception):
    """Raised inside `_run` for expected, user-facing failures (message is shown to the model)."""


class ToolInput(BaseModel):
    """Base class for tool input schemas: unknown arguments are rejected."""

    model_config = ConfigDict(extra="forbid")


class Tool(ABC):
    """Base class for registry tools. Subclasses set the class attributes and implement `_run`."""

    name: ClassVar[str]
    description: ClassVar[str]
    when_to_use: ClassVar[str]
    when_not_to_use: ClassVar[str]
    input_model: ClassVar[type[ToolInput]]
    safe_timeout: ClassVar[float] = 5.0
    example_args: ClassVar[dict[str, Any]] = {}

    @abstractmethod
    def _run(self, args: Any) -> Any:
        """Execute with validated `args` (an `input_model` instance); return JSON-serialisable output.

        Raise `ToolError` for expected failures with a message the model can act on.
        """

    def context_note(self) -> str:
        """Instance-specific context for the LLM (e.g. available CSV tables). Empty by default."""
        return ""

    @classmethod
    def input_schema(cls) -> dict[str, Any]:
        """JSON schema of the tool's arguments."""
        return cls.input_model.model_json_schema()

    def run(self, **kwargs: Any) -> ToolResult:
        """Validate `kwargs`, execute with a timeout, and wrap the outcome in a `ToolResult`."""
        start = time.perf_counter()

        def done(ok: bool, output: Any = None, error: str | None = None) -> ToolResult:
            ms = round((time.perf_counter() - start) * 1000, 2)
            return ToolResult(tool=self.name, ok=ok, output=output, error=error, latency_ms=ms)

        try:
            args = self.input_model.model_validate(kwargs)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or 'args'}: {e['msg']}" for e in exc.errors()
            )
            return done(False, error=f"invalid arguments: {problems}")

        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"tool-{self.name}")
        future = pool.submit(self._run, args)
        try:
            output = future.result(timeout=self.safe_timeout)
        except FutureTimeout:
            return done(False, error=f"timed out after {self.safe_timeout:g}s")
        except ToolError as exc:
            return done(False, error=str(exc))
        except Exception as exc:  # noqa: BLE001 - a tool must never crash its caller
            logger.exception("Tool %s failed", self.name)
            return done(False, error=f"internal error: {type(exc).__name__}: {exc}")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        try:
            text = json.dumps(output, ensure_ascii=False, default=str)
        except (TypeError, ValueError) as exc:
            return done(False, error=f"output not serialisable: {exc}")
        if len(text) > MAX_OUTPUT_CHARS:
            return done(False, error=f"output too large ({len(text)} chars); narrow the request")
        return done(True, output=output)


class ToolArgField(BaseModel):
    """Compact description of one argument (used in LLM-facing descriptions)."""

    name: str
    type: str
    required: bool
    description: str = ""


class ToolSpec(BaseModel):
    """Serializable metadata of a tool, for listing and for the generator prompt."""

    name: str
    description: str
    when_to_use: str
    when_not_to_use: str
    args: list[ToolArgField] = Field(default_factory=list)
    example_args: dict[str, Any] = Field(default_factory=dict)
    context: str = ""


def _type_label(prop: dict[str, Any]) -> str:
    if "enum" in prop:
        return " | ".join(json.dumps(v) for v in prop["enum"])
    if "anyOf" in prop:
        return " | ".join(_type_label(p) for p in prop["anyOf"] if p.get("type") != "null")
    t = prop.get("type", "any")
    if t == "array":
        return f"list[{_type_label(prop.get('items', {}))}]"
    if t == "object":
        return "object"
    return str(t)


def spec_for(tool: Tool) -> ToolSpec:
    """Build the `ToolSpec` of a tool instance from its class metadata and input schema."""
    schema = tool.input_schema()
    required = set(schema.get("required", []))
    args = [
        ToolArgField(name=n, type=_type_label(p), required=n in required,
                     description=p.get("description", ""))
        for n, p in schema.get("properties", {}).items()
    ]
    return ToolSpec(
        name=tool.name, description=tool.description, when_to_use=tool.when_to_use,
        when_not_to_use=tool.when_not_to_use, args=args, example_args=dict(tool.example_args),
        context=tool.context_note(),
    )
