"""Tool registry: the closed set of tools the factory may attach to a generated agent.

The generator (Step 5) reads `describe_for_llm()` to decide which tools a brief needs and
must pass its choice through `validate_selection()`. The runtime uses
`build_tool_call_instructions()` + `parse_tool_call()` + `execute()` to let a small model
call tools with a simple, strict JSON protocol.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from forgeai.docproc.models import TableData
from forgeai.llm.base import extract_json_text
from forgeai.tools.base import Tool, ToolResult, ToolSpec, spec_for
from forgeai.tools.calculator import CalculatorTool
from forgeai.tools.csv_lookup import CsvLookupTool
from forgeai.tools.current_date import CurrentDateTool
from forgeai.tools.weather import WeatherTool

TOOL_NAMES: tuple[str, ...] = ("csv_lookup", "calculator", "weather", "current_date")


class UnknownToolError(ValueError):
    """Raised when a selection or call names a tool that is not in the registry."""


class ToolCall(BaseModel):
    """A model's request to call a tool: `{"tool": "<name>", "args": {...}}`."""

    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=1)
    args: dict[str, Any] = Field(default_factory=dict)


class FinalAnswer(BaseModel):
    """A model's final reply in the tool protocol: `{"answer": "..."}`."""

    model_config = ConfigDict(extra="forbid")

    answer: str


class ToolRegistry:
    """Holds tool instances by name."""

    def __init__(self, tools: list[Tool]) -> None:
        """Register `tools`; names must be unique."""
        self._tools: dict[str, Tool] = {}
        for t in tools:
            if t.name in self._tools:
                raise ValueError(f"duplicate tool name {t.name!r}")
            self._tools[t.name] = t

    def names(self) -> list[str]:
        """Registered tool names in registration order."""
        return list(self._tools)

    def list_tools(self) -> list[ToolSpec]:
        """Metadata for every registered tool."""
        return [spec_for(t) for t in self._tools.values()]

    def get(self, name: str) -> Tool:
        """Return the tool called `name` (case-insensitive). Raises `UnknownToolError`."""
        key = name.strip().lower()
        if key not in self._tools:
            raise UnknownToolError(f"unknown tool {name!r}; available: {self.names()}")
        return self._tools[key]

    def validate_selection(self, names: list[str]) -> list[str]:
        """Normalise a tool selection (strip, lowercase, de-duplicate, keep order).

        Raises:
            UnknownToolError: listing every unknown name, so the generator can retry.
        """
        clean: list[str] = []
        unknown: list[str] = []
        for n in names:
            key = str(n).strip().lower()
            if not key:
                continue
            if key not in self._tools:
                unknown.append(str(n))
            elif key not in clean:
                clean.append(key)
        if unknown:
            raise UnknownToolError(f"unknown tool(s) {unknown}; choose only from {self.names()}")
        return clean

    def describe_for_llm(self, names: list[str] | None = None) -> str:
        """Compact plain-text catalogue of tools for selection prompts."""
        specs = [spec_for(self.get(n)) for n in names] if names else self.list_tools()
        blocks = []
        for s in specs:
            args = ", ".join(f"{a.name}{'' if a.required else '?'}: {a.type}" for a in s.args)
            block = (f"- {s.name}({args})\n"
                     f"    what: {s.description}\n"
                     f"    use when: {s.when_to_use}\n"
                     f"    do NOT use when: {s.when_not_to_use}")
            if s.context:
                block += "\n    context: " + s.context.replace("\n", "\n             ")
            blocks.append(block)
        return "\n".join(blocks)

    def build_tool_call_instructions(
        self, names: list[str], final_format: str = '{"answer": "<your final answer>"}'
    ) -> str:
        """Instructions teaching a model the JSON tool-call protocol for the given tools.

        Returns an empty string when `names` is empty (an agent without tools never sees
        the protocol). `final_format` describes the final reply (the runtime passes the
        agent's full answer-object shape).
        """
        selected = self.validate_selection(names)
        if not selected:
            return ""
        lines = [
            "You can call tools. To call a tool, reply with ONLY this JSON object and nothing else:",
            '{"tool": "<tool name>", "args": {<arguments>}}',
            "You will then receive the tool result and may call another tool or answer.",
            "When you are ready to answer the user, reply with ONLY:",
            final_format,
            "Rules: call one tool at a time; use only the tools listed below; use the exact "
            "argument names shown; never invent tool results; if a tool returns ok=false, fix the "
            "arguments or answer without it.",
            "",
            "Available tools:",
        ]
        for name in selected:
            spec = spec_for(self._tools[name])
            lines.append(f"* {spec.name}: {spec.description}")
            for a in spec.args:
                req = "required" if a.required else "optional"
                desc = f" - {a.description}" if a.description else ""
                lines.append(f"    - {a.name} ({a.type}, {req}){desc}")
            if spec.context:
                lines.append("    context: " + spec.context.replace("\n", "\n             "))
            example = {"tool": spec.name, "args": spec.example_args}
            lines.append(f"    example: {json.dumps(example, ensure_ascii=False)}")
        return "\n".join(lines)

    def parse_tool_call(self, text: str) -> ToolCall | FinalAnswer | None:
        """Parse model output into a `ToolCall` or `FinalAnswer`; None if neither is present."""
        candidate = extract_json_text(text)
        try:
            data = json.loads(candidate)
        except (ValueError, TypeError):
            return None
        if not isinstance(data, dict):
            return None
        try:
            if "tool" in data:
                return ToolCall.model_validate(data)
            if "answer" in data:
                return FinalAnswer.model_validate(data)
        except ValidationError:
            return None
        return None

    def execute(self, call: ToolCall, allowed: list[str] | None = None) -> ToolResult:
        """Run a parsed call. Tools outside `allowed` (if given) are refused, not executed."""
        name = call.tool.strip().lower()
        if allowed is not None and name not in {a.lower() for a in allowed}:
            return ToolResult(tool=call.tool, ok=False,
                              error=f"tool {call.tool!r} is not available to this agent")
        try:
            tool = self.get(name)
        except UnknownToolError as exc:
            return ToolResult(tool=call.tool, ok=False, error=str(exc))
        return tool.run(**call.args)


def build_registry(
    names: list[str],
    tables: list[TableData] | None = None,
    timezone: str = "UTC",
    csv_key_columns: dict[str, str] | None = None,
) -> ToolRegistry:
    """A registry containing ONLY the named tools (what a generated agent is allowed to use).

    Raises:
        UnknownToolError: if a name is not one of `TOOL_NAMES`.
    """
    factories = {
        "csv_lookup": lambda: CsvLookupTool(tables, key_columns=csv_key_columns),
        "calculator": CalculatorTool,
        "weather": WeatherTool,
        "current_date": lambda: CurrentDateTool(default_timezone=timezone),
    }
    unknown = [n for n in names if n not in factories]
    if unknown:
        raise UnknownToolError(f"unknown tool(s) {unknown}; available: {list(TOOL_NAMES)}")
    return ToolRegistry([factories[n]() for n in dict.fromkeys(names)])


def default_registry(
    tables: list[TableData] | None = None,
    timezone: str = "UTC",
    csv_key_columns: dict[str, str] | None = None,
) -> ToolRegistry:
    """The standard four-tool registry.

    Args:
        tables: CSV tables available to `csv_lookup` (usually `LoadResult.tables`).
        timezone: default IANA timezone for `current_date`.
        csv_key_columns: optional default key column per table (from the agent config).
    """
    return ToolRegistry([
        CsvLookupTool(tables, key_columns=csv_key_columns),
        CalculatorTool(),
        WeatherTool(),
        CurrentDateTool(default_timezone=timezone),
    ])
