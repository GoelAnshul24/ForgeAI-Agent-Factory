"""CLI chat runner for any generated agent.

Usage (PowerShell):
    .venv\\Scripts\\python -m forgeai.runtime.chat --config runs/<run_id>/agent_config.json
    .venv\\Scripts\\python -m forgeai.runtime.chat --config <cfg> --debug
    .venv\\Scripts\\python -m forgeai.runtime.chat --config <cfg> -q "question" [-q "follow-up"]

Commands: /quit (or /exit), /reset (clear history), /help.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from typing import Callable

from forgeai.llm.base import Message
from forgeai.runtime.agent import Agent, AgentLoadError
from forgeai.runtime.models import AgentResponse

HELP = "Commands: /quit or /exit to leave, /reset to clear the conversation, /help for this text."


def format_response(resp: AgentResponse, debug: bool = False) -> str:
    """Human-readable rendering of a response (and its trace when `debug`)."""
    lines = []
    if resp.refused:
        lines.append(f"[refused: {resp.refusal_kind}] {resp.answer}")
        if resp.refusal_reason:
            lines.append(f"  reason: {resp.refusal_reason}")
    else:
        lines.append(resp.answer)
        lines.append(f"  sources: {', '.join(resp.sources) or '(none)'} | confidence: "
                     f"{resp.confidence}" + ("" if resp.citations_verified else
                                             " | citations NOT fully verified"))
    t = resp.trace
    for w in t.warnings:
        lines.append(f"  warning: {w}")
    if debug:
        lines.append(f"  --- trace: {t.latency_ms:.0f} ms, {t.llm_calls} LLM call(s), "
                     f"{t.prompt_tokens}+{t.completion_tokens} tokens, fallback={t.fallback}")
        lines.append(f"  retrieval query: {t.retrieval_query!r}")
        for c in t.retrieved:
            mark = "*" if c.in_context else " "
            loc = f" p{c.page}" if c.page else ""
            sec = f" | {c.section}" if c.section else ""
            snippet = " ".join(c.text.split())[:110]
            lines.append(f"  {mark} {c.score:.3f} {c.source}{loc}{sec}: {snippet}")
        for i, tc in enumerate(t.tool_calls, 1):
            out = json.dumps(tc.output if tc.ok else tc.error, ensure_ascii=False, default=str)
            lines.append(f"  tool {i}: {tc.tool}({json.dumps(tc.args)}) -> "
                         f"{'ok' if tc.ok else 'ERROR'} {out[:200]}")
        for s in t.steps:
            lines.append(f"  step: {s}")
    return "\n".join(lines)


def run_chat(
    agent: Agent,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
    debug: bool = False,
    questions: list[str] | None = None,
) -> list[AgentResponse]:
    """Interactive loop (or scripted `questions`). Keeps multi-turn history. Returns responses."""
    history: list[Message] = []
    responses: list[AgentResponse] = []
    queue = list(questions) if questions is not None else None
    while True:
        if queue is not None:
            if not queue:
                break
            text = queue.pop(0).strip()
            write(f"\nyou> {text}")
        else:
            try:
                text = read("\nyou> ").strip()
            except (EOFError, KeyboardInterrupt):
                write("")
                break
        if not text:
            continue
        cmd = text.lower()
        if cmd in ("/quit", "/exit"):
            break
        if cmd == "/reset":
            history.clear()
            write("(conversation reset)")
            continue
        if cmd == "/help":
            write(HELP)
            continue
        resp = agent.answer(text, history=history)
        responses.append(resp)
        write("agent> " + format_response(resp, debug))
        history += [{"role": "user", "content": text},
                    {"role": "assistant", "content": resp.answer}]
    return responses


def main(argv: list[str] | None = None) -> int:
    """Entry point for `python -m forgeai.runtime.chat`."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--config", required=True, help="Path to agent_config.json")
    p.add_argument("--debug", action="store_true", help="Show retrieved chunks, tool calls, steps")
    p.add_argument("--docs", help="Document folder (overrides the config's knowledge.docs_dir, e.g. for a config moved to another machine)")
    p.add_argument("-q", "--question", action="append",
                   help="Ask this question non-interactively (repeatable, keeps history)")
    p.add_argument("--strict", action="store_true", help="Refuse to load configs with any "
                   "validation error")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        agent = Agent.from_config(args.config, strict=args.strict, docs_dir=args.docs)
    except AgentLoadError as exc:
        print(f"Cannot load agent: {exc}")
        return 1
    print(agent.describe())
    for w in agent.load_warnings:
        print(f"load warning: {w}")
    if not args.question:
        print(HELP)
    run_chat(agent, debug=args.debug, questions=args.question)
    return 0


if __name__ == "__main__":
    sys.exit(main())
