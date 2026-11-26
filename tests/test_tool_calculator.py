"""Calculator: correctness, and rejection of injection / resource-exhaustion attempts."""

from __future__ import annotations

import time

import pytest

from forgeai.tools.base import ToolError
from forgeai.tools.calculator import CalculatorTool, evaluate


@pytest.mark.parametrize("expr, expected", [
    ("1 + 2 * 3", 7),
    ("(1 + 2) * 3", 9),
    ("10 / 4", 2.5),
    ("10 // 4", 2),
    ("10 % 4", 2),
    ("2 ** 10", 1024),
    ("-3 + +5", 2),
    ("2 ** -1", 0.5),
    ("round(2 / 3, 3)", 0.667),
    ("round(2.5)", 2),
    ("min(4, 2, 9)", 2),
    ("max([4, 2, 9])", 9),
    ("sum([1, 2, 3.5])", 6.5),
    ("sum(1, 2, 3)", 6),
    ("abs(-7)", 7),
    ("round((1250 * 12) * 0.075, 2)", 1125),
    ("1e3 + 1", 1001),
    ("0.1 + 0.2", 0.30000000000000004),
    ("  42  ", 42),
])
def test_correct_results(expr: str, expected: float) -> None:
    assert evaluate(expr) == pytest.approx(expected)


@pytest.mark.parametrize("expr", [
    "__import__('os').system('echo pwned')",
    "__import__",
    "open('secrets.txt').read()",
    "eval('1+1')",
    "exec('x=1')",
    "(1).__class__.__bases__[0].__subclasses__()",
    "().__class__",
    "[x for x in range(10)]",
    "lambda: 1",
    "x",
    "abs.__call__(1)",
    "round(1, ndigits=2)",
    "'a' * 3",
    "True + 1",
    "1 if 1 else 2",
    "1 < 2",
    "1 and 2",
    "1 & 3",
    "2 ^ 3",
    "1 << 100",
    "{1: 2}",
    "a := 3",
    "f'{1}'",
    "",
    "1 +",
    "round(1, 999)",
    "sum('abc')",
])
def test_injection_and_disallowed_syntax_rejected(expr: str) -> None:
    with pytest.raises(ToolError):
        evaluate(expr)


@pytest.mark.parametrize("expr", [
    "9 ** 9 ** 9",
    "10 ** 100000",
    "2 ** 5000",
    "(10 ** 1000) * (10 ** 1000)",
    "10.0 ** 400",
    "1e308 * 10",
    "(-8) ** 0.5",
    "1 / 0",
    "1 % 0",
    "0 ** -1",
    "(" * 200 + "1" + ")" * 200,
    "1" + "+1" * 400,
])
def test_resource_bombs_and_math_errors_rejected_quickly(expr: str) -> None:
    start = time.perf_counter()
    with pytest.raises(ToolError):
        evaluate(expr)
    assert time.perf_counter() - start < 1.0


def test_caret_hint() -> None:
    with pytest.raises(ToolError, match=r"use \*\* for powers"):
        evaluate("2 ^ 3")


def test_tool_wraps_results_and_errors() -> None:
    tool = CalculatorTool()
    ok = tool.run(expression="6 * 7")
    assert ok.ok and ok.output == {"expression": "6 * 7", "result": 42}
    bad = tool.run(expression="__import__('os')")
    assert not bad.ok and "not allowed" in bad.error
    missing = tool.run()
    assert not missing.ok and "invalid arguments" in missing.error
    extra = tool.run(expression="1", code="x")
    assert not extra.ok and "code" in extra.error
