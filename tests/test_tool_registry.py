"""Registry: listing, selection validation, LLM descriptions, tool-call protocol, timeouts."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from forgeai.docproc.loaders import load_csv_table
from forgeai.tools import (
    TOOL_NAMES,
    FinalAnswer,
    ToolCall,
    ToolRegistry,
    UnknownToolError,
    default_registry,
)
from forgeai.tools.base import Tool, ToolInput

CSV = Path(__file__).parent / "fixtures" / "docs" / "instruments.csv"


@pytest.fixture
def reg() -> ToolRegistry:
    return default_registry(tables=[load_csv_table(CSV, "instruments.csv")])


def test_exactly_four_tools_with_rich_metadata(reg: ToolRegistry) -> None:
    assert tuple(reg.names()) == TOOL_NAMES
    for spec in reg.list_tools():
        assert len(spec.description) > 30
        assert len(spec.when_to_use) > 30 and len(spec.when_not_to_use) > 30
        assert spec.args, f"{spec.name} has no documented arguments"
    assert reg.get("Calculator").name == "calculator"
    with pytest.raises(UnknownToolError):
        reg.get("shell")


def test_validate_selection(reg: ToolRegistry) -> None:
    assert reg.validate_selection([" Calculator", "calculator", "", "current_date"]) == [
        "calculator", "current_date"]
    assert reg.validate_selection([]) == []
    with pytest.raises(UnknownToolError) as info:
        reg.validate_selection(["calculator", "web_search", "python"])
    assert "web_search" in str(info.value) and "python" in str(info.value)


def test_describe_for_llm(reg: ToolRegistry) -> None:
    text = reg.describe_for_llm()
    for name in TOOL_NAMES:
        assert f"- {name}(" in text
    assert text.count("do NOT use when:") == 4
    assert "table 'instruments.csv' (5 rows) columns: item_id, name" in text
    assert "key_value?: string" in text
    one = reg.describe_for_llm(["calculator"])
    assert [ln for ln in one.splitlines() if ln.startswith("- ")] == [
        "- calculator(expression: string)"]


def test_tool_call_instructions(reg: ToolRegistry) -> None:
    text = reg.build_tool_call_instructions(["csv_lookup", "calculator"])
    assert '{"tool": "<tool name>", "args": {<arguments>}}' in text
    assert '{"answer": "<your final answer>"}' in text
    assert "* csv_lookup:" in text and "* calculator:" in text
    assert "* weather:" not in text and "* current_date:" not in text
    assert '"tool": "calculator", "args": {"expression":' in text
    assert reg.build_tool_call_instructions([]) == ""
    with pytest.raises(UnknownToolError):
        reg.build_tool_call_instructions(["email"])


@pytest.mark.parametrize("text, expected", [
    ('{"tool": "calculator", "args": {"expression": "2+2"}}',
     ToolCall(tool="calculator", args={"expression": "2+2"})),
    ('Sure!\n```json\n{"tool": "current_date", "args": {}}\n```',
     ToolCall(tool="current_date", args={})),
    ('{"tool": "current_date"}', ToolCall(tool="current_date")),
    ('{"answer": "It is 42."}', FinalAnswer(answer="It is 42.")),
    ("plain prose answer", None),
    ('{"tool": "calculator", "args": "2+2"}', None),
    ('{"something": 1}', None),
    ("[1, 2]", None),
])
def test_parse_tool_call(reg: ToolRegistry, text: str, expected) -> None:
    assert reg.parse_tool_call(text) == expected


def test_execute_respects_allowed_list(reg: ToolRegistry) -> None:
    call = ToolCall(tool="calculator", args={"expression": "6*7"})
    assert reg.execute(call).output["result"] == 42
    refused = reg.execute(call, allowed=["csv_lookup"])
    assert not refused.ok and "not available" in refused.error
    unknown = reg.execute(ToolCall(tool="rm_rf"))
    assert not unknown.ok and "unknown tool" in unknown.error


def test_end_to_end_csv_call(reg: ToolRegistry) -> None:
    parsed = reg.parse_tool_call(
        '{"tool": "csv_lookup", "args": {"key_column": "name", "key_value": "rain gauge"}}')
    r = reg.execute(parsed, allowed=["csv_lookup"])
    assert r.ok and r.output["rows"][0]["in_stock"] == "6"
    assert '"ok": true' in r.to_llm_text()


class _SlowInput(ToolInput):
    pass


class _SlowTool(Tool):
    name = "slow"
    description = "sleeps"
    when_to_use = "never"
    when_not_to_use = "always"
    input_model = _SlowInput
    safe_timeout = 0.2

    def _run(self, args: _SlowInput) -> str:
        time.sleep(2)
        return "done"


class _CrashTool(_SlowTool):
    name = "crash"

    def _run(self, args: _SlowInput) -> str:
        raise RuntimeError("boom")


def test_timeout_and_crash_are_contained() -> None:
    start = time.perf_counter()
    r = _SlowTool().run()
    assert not r.ok and "timed out" in r.error
    assert time.perf_counter() - start < 1.0
    c = _CrashTool().run()
    assert not c.ok and "RuntimeError: boom" in c.error


def test_duplicate_tool_names_rejected() -> None:
    with pytest.raises(ValueError):
        ToolRegistry([_SlowTool(), _SlowTool()])
