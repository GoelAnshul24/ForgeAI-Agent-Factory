"""Exercise the ForgeAI tool registry from the command line.

Examples (PowerShell):
    .venv\\Scripts\\python scripts/try_tools.py list
    .venv\\Scripts\\python scripts/try_tools.py calc "round((1250 * 12) * 0.075, 2)"
    .venv\\Scripts\\python scripts/try_tools.py csv tests/fixtures/docs/instruments.csv --key name --value "salinty probe"
    .venv\\Scripts\\python scripts/try_tools.py csv tests/fixtures/docs/instruments.csv --filter category=weather --columns name in_stock
    .venv\\Scripts\\python scripts/try_tools.py weather "Mumbai" --days 3
    .venv\\Scripts\\python scripts/try_tools.py date --tz Asia/Kolkata
    .venv\\Scripts\\python scripts/try_tools.py instructions calculator csv_lookup --csv tests/fixtures/docs/instruments.csv
    .venv\\Scripts\\python scripts/try_tools.py call "{\\"tool\\": \\"calculator\\", \\"args\\": {\\"expression\\": \\"2**10\\"}}"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.config import get_settings  # noqa: E402
from forgeai.docproc.loaders import load_csv_table  # noqa: E402
from forgeai.tools import FinalAnswer, ToolCall, ToolResult, default_registry  # noqa: E402


def _print(result: ToolResult) -> int:
    status = "OK" if result.ok else "ERROR"
    print(f"[{status}] {result.tool} ({result.latency_ms:.1f} ms)")
    print(json.dumps(result.output if result.ok else {"error": result.error},
                     indent=2, ensure_ascii=False))
    return 0 if result.ok else 1


def main() -> int:
    """Parse the sub-command and run it."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--csv", action="append", default=[], help="CSV file(s) for csv_lookup")
    p.add_argument("--tz", default=None, help="Timezone for current_date")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="Print the LLM-facing tool catalogue")
    c = sub.add_parser("calc", help="Run the calculator")
    c.add_argument("expression")
    v = sub.add_parser("csv", help="Look up rows in a CSV")
    v.add_argument("path")
    v.add_argument("--key", help="Key column")
    v.add_argument("--value", help="Value to match in the key column")
    v.add_argument("--match", choices=["exact", "contains", "fuzzy"], default="fuzzy")
    v.add_argument("--filter", action="append", default=[], metavar="COL=VALUE")
    v.add_argument("--columns", nargs="*")
    v.add_argument("--limit", type=int, default=10)
    w = sub.add_parser("weather", help="Get weather from Open-Meteo")
    w.add_argument("location")
    w.add_argument("--days", type=int, default=1)
    d = sub.add_parser("date", help="Current date/time")
    d.add_argument("--tz", dest="date_tz", default=None)
    i = sub.add_parser("instructions", help="Print tool-call instructions for chosen tools")
    i.add_argument("tools", nargs="+")
    k = sub.add_parser("call", help="Parse and execute a JSON tool call")
    k.add_argument("json_text")
    args = p.parse_args()

    csv_paths = list(args.csv) + ([args.path] if args.cmd == "csv" else [])
    tables = [load_csv_table(Path(x), Path(x).name) for x in csv_paths]
    reg = default_registry(tables=tables, timezone=args.tz or get_settings().tool_timezone)

    if args.cmd == "list":
        print(reg.describe_for_llm())
        return 0
    if args.cmd == "instructions":
        print(reg.build_tool_call_instructions(args.tools))
        return 0
    if args.cmd == "calc":
        return _print(reg.get("calculator").run(expression=args.expression))
    if args.cmd == "csv":
        filters = dict(f.split("=", 1) for f in args.filter if "=" in f)
        call: dict = {"table": Path(args.path).name, "filters": filters, "match": args.match,
                      "limit": args.limit}
        if args.key:
            call["key_column"] = args.key
        if args.value is not None:
            call["key_value"] = args.value
        if args.columns:
            call["columns"] = args.columns
        return _print(reg.get("csv_lookup").run(**call))
    if args.cmd == "weather":
        return _print(reg.get("weather").run(location=args.location, days=args.days))
    if args.cmd == "date":
        tz = args.date_tz or args.tz
        return _print(reg.get("current_date").run(**({"timezone": tz} if tz else {})))
    if args.cmd == "call":
        parsed = reg.parse_tool_call(args.json_text)
        if isinstance(parsed, FinalAnswer):
            print(f"Final answer (no tool): {parsed.answer}")
            return 0
        if not isinstance(parsed, ToolCall):
            print('Not a valid tool call. Expected {"tool": "...", "args": {...}}')
            return 1
        return _print(reg.execute(parsed))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
