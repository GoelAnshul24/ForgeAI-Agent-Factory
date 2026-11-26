"""Safe arithmetic calculator: an AST whitelist interpreter. No eval/exec, ever."""

from __future__ import annotations

import ast
import math
import operator
from typing import Any, Callable

from pydantic import Field

from forgeai.tools.base import Tool, ToolError, ToolInput

MAX_EXPR_CHARS = 300
MAX_DEPTH = 40
MAX_EXPONENT = 1000
MAX_INT_BITS = 4096  # ~1233 decimal digits
MAX_SEQ_LEN = 1000

Number = int | float

_BIN_OPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _round(x: Number, ndigits: int | None = None) -> Number:
    if ndigits is not None and (not isinstance(ndigits, int) or not -20 <= ndigits <= 20):
        raise ToolError("round() digits must be an integer between -20 and 20")
    return round(x, ndigits) if ndigits is not None else round(x)


_FUNCS: dict[str, Callable[..., Any]] = {
    "round": _round,
    "min": min,
    "max": max,
    "sum": sum,
    "abs": abs,
}


def _check_number(x: Any) -> Number:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise ToolError("only numbers are allowed")
    if isinstance(x, int) and x.bit_length() > MAX_INT_BITS:
        raise ToolError("number too large")
    if isinstance(x, float) and not math.isfinite(x):
        raise ToolError("result is not a finite number (overflow?)")
    return x


def _check_pow(base: Number, exp: Number) -> None:
    if abs(exp) > MAX_EXPONENT:
        raise ToolError(f"exponent too large (max {MAX_EXPONENT})")
    if base not in (0, 1, -1) and exp > 0:
        if math.log2(abs(base)) * exp > MAX_INT_BITS:
            raise ToolError("result would be too large")


def _eval(node: ast.AST, depth: int = 0) -> Any:
    if depth > MAX_DEPTH:
        raise ToolError("expression nested too deeply")
    d = depth + 1
    if isinstance(node, ast.Expression):
        return _eval(node.body, d)
    if isinstance(node, ast.Constant):
        return _check_number(node.value)
    if isinstance(node, ast.BinOp):
        op = _BIN_OPS.get(type(node.op))
        if op is None:
            hint = " (use ** for powers)" if isinstance(node.op, ast.BitXor) else ""
            raise ToolError(f"operator {type(node.op).__name__} is not allowed{hint}")
        left, right = _check_number(_eval(node.left, d)), _check_number(_eval(node.right, d))
        if isinstance(node.op, ast.Pow):
            _check_pow(left, right)
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ToolError("division by zero")
        if isinstance(node.op, ast.Mult) and isinstance(left, int) and isinstance(right, int):
            if left.bit_length() + right.bit_length() > MAX_INT_BITS:
                raise ToolError("result would be too large")
        try:
            result = op(left, right)
        except OverflowError as exc:
            raise ToolError("result too large") from exc
        except ZeroDivisionError as exc:  # e.g. 0 ** -1
            raise ToolError("division by zero") from exc
        if isinstance(result, complex):
            raise ToolError("result is not a real number")
        return _check_number(result)
    if isinstance(node, ast.UnaryOp):
        op1 = _UNARY_OPS.get(type(node.op))
        if op1 is None:
            raise ToolError(f"operator {type(node.op).__name__} is not allowed")
        return _check_number(op1(_check_number(_eval(node.operand, d))))
    if isinstance(node, (ast.List, ast.Tuple)):
        if len(node.elts) > MAX_SEQ_LEN:
            raise ToolError("list too long")
        return [_check_number(_eval(e, d)) for e in node.elts]
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS:
            what = f"function {node.func.id!r}" if isinstance(node.func, ast.Name) \
                else "attribute/method calls"
            raise ToolError(f"{what} not allowed; allowed functions: {', '.join(_FUNCS)}")
        if node.keywords:
            raise ToolError("keyword arguments are not allowed")
        if not node.args:
            raise ToolError(f"{node.func.id}() needs arguments")
        args = [_eval(a, d) for a in node.args]
        if node.func.id == "sum" and not (len(args) == 1 and isinstance(args[0], list)):
            args = [args]  # allow sum(1, 2, 3) as a convenience
        try:
            return _check_number(_FUNCS[node.func.id](*args))
        except ToolError:
            raise
        except (TypeError, ValueError) as exc:
            raise ToolError(f"bad arguments to {node.func.id}(): {exc}") from exc
    raise ToolError(f"{type(node).__name__} is not allowed in calculator expressions")


def evaluate(expression: str) -> Number:
    """Safely evaluate an arithmetic expression; raises `ToolError` on anything disallowed."""
    expr = expression.strip()
    if not expr:
        raise ToolError("empty expression")
    if len(expr) > MAX_EXPR_CHARS:
        raise ToolError(f"expression too long (max {MAX_EXPR_CHARS} chars)")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ToolError(f"invalid expression: {exc.msg}") from exc
    except (ValueError, RecursionError) as exc:  # e.g. null bytes, absurd nesting
        raise ToolError("invalid expression") from exc
    result = _eval(tree)
    if isinstance(result, list):
        raise ToolError("expression must produce a single number")
    if isinstance(result, float) and result.is_integer() and abs(result) < 1e15:
        return int(result)
    return result


class CalculatorInput(ToolInput):
    """Arguments for `calculator`."""

    expression: str = Field(
        min_length=1, max_length=MAX_EXPR_CHARS,
        description="Arithmetic expression, e.g. '(120 * 3) / 4' or 'round(2 ** 0.5, 3)'",
    )


class CalculatorTool(Tool):
    """Exact arithmetic so the agent does not do maths in its head."""

    name = "calculator"
    description = (
        "Evaluates an arithmetic expression exactly. Supports + - * / // % ** and parentheses, "
        "and the functions round, min, max, sum, abs."
    )
    when_to_use = (
        "The agent must compute numbers: totals, differences, percentages, unit conversions, "
        "pro-rata amounts, or any arithmetic on figures taken from the documents or the user."
    )
    when_not_to_use = (
        "The answer is a fact stated verbatim in the documents, or the assistant's domain never "
        "involves computing numbers. Not for symbolic algebra, dates or statistics."
    )
    input_model = CalculatorInput
    safe_timeout = 2.0
    example_args = {"expression": "round((1250 * 12) * 0.075, 2)"}

    def _run(self, args: CalculatorInput) -> dict[str, Any]:
        return {"expression": args.expression, "result": evaluate(args.expression)}
