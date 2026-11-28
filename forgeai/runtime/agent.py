"""Generic agent runtime (core req. 8): loads ANY generated AgentConfig, no per-agent code.

Answer flow:
  1. retrieve (top_k) -> trace every chunk with its score;
  2. deterministic pre-checks: absolute must-refuse topic -> refuse; broad (policy) refuse
     topic -> refuse unless the question is about an answer topic (precedence); best score
     below `min_top_score` -> refuse, unless an attached tool can answer (tool trigger words);
  3. table prefetch: with `csv_lookup` attached, rows the question clearly names (identifiers,
     row-identifying text values) are looked up by the runtime and added as a citable
     `tool:csv_lookup` passage (`table_prefetch.py`); optional question-support check
     (`refusal_policy.min_question_coverage`, off by default);
  4. LLM call with system prompt + context; optional tool loop (max 3 tool calls, JSON protocol);
  5. parse the reply as `AgentAnswer`; invalid -> `generate_json` repair -> plain-text or safe
     refusal fallback (never crashes); a "soft refusal" (an answer that only says the documents
     lack the information) is turned into a structured refusal;
  6. citation verification: claimed sources must be in-context chunks or tools actually called.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from forgeai.config import get_settings
from forgeai.docproc.indexer import build_index, collection_info, collection_name_for, retrieve
from forgeai.docproc.loaders import load_folder
from forgeai.docproc.models import RetrievedChunk, TableData
from forgeai.generator.system_prompt import SECTION_OUTPUT
from forgeai.generator.tool_selection import (
    COMPUTE_TERMS,
    DATE_TERMS,
    WEATHER_TERMS,
    table_term_matches,
)
from forgeai.generator.validator import find_placeholders, validate_agent_config
from forgeai.intake.groundability import content_words, light_stem
from forgeai.llm.base import LLMClient, LLMError, Message, extract_json_text
from forgeai.prompts import load_prompt
from forgeai.runtime.models import AgentResponse, ToolCallTrace, Trace, TraceChunk
from forgeai.runtime.table_prefetch import plan_csv_lookups
from forgeai.schemas.agent_config import AgentAnswer, AgentConfig


def decoding_schema() -> dict:
    """`AgentAnswer` JSON schema with EVERY field required, for constrained decoding.

    Step 11 (HR demo, first live agent without tools): with the plain model schema `sources` is
    optional (it has a default), so Ollama's schema-constrained decoding let qwen2.5:3b omit it
    on every answer -> no citations at all. Validation still uses `AgentAnswer` itself.
    """
    schema = AgentAnswer.model_json_schema()
    schema["required"] = list(schema.get("properties", {}))
    return schema
from forgeai.tools.registry import (
    ToolCall,
    ToolRegistry,
    UnknownToolError,
    build_registry,
    default_registry,
)

logger = logging.getLogger(__name__)

MAX_TOOL_CALLS = 3
HISTORY_MESSAGES = 6
MIN_TABLE_TERMS = 2  # distinct question words that must match a table to bypass low-score refusal
_FOLLOW_UP = re.compile(
    r"^\s*(?:and|but|also|so|then|what about|how about)\b|\b(?:it|its|it's|that|those|these|"
    r"they|them|there|this one|the same|instead)\b", re.IGNORECASE)
_RAW_KEEP = 2000
# an answer sentence that only states the documents lack the information
_NO_INFO = re.compile(
    r"\b(?:(?:do(?:es)?|did) not|don't|doesn't|didn't|cannot|can't|unable to|no|not)\b[^.!?]{0,60}?"
    r"\b(?:contain|include|mention|provide|cover|specify|say|state|address|discuss|find|"
    r"information|details|data|available|answer)\w*", re.IGNORECASE)
_NO_INFO_SUBJECT = re.compile(
    r"\b(?:document|documents|context|contexts|passage|passages|source|sources|text|"
    r"information|details|data|records|i)\b", re.IGNORECASE)
_REDIRECT = re.compile(
    r"\b(?:contact|consult|refer to|check with|reach out|ask (?:your|the)|speak (?:to|with)|"
    r"recommend (?:contacting|checking|consulting))\b", re.IGNORECASE)
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")
# a sentence that only describes the documents ("The documents focus on supplier terms ...")
_META = re.compile(
    r"^(?:however,?\s+)?(?:the|these|those|this|my)\s+(?:provided\s+|available\s+|retrieved\s+)?"
    r"(?:documents?|contexts?|passages?|sources?|texts?|information)\s+(?:only\s+|mainly\s+|"
    r"primarily\s+|instead\s+)?(?:focus|focuses|discuss|discusses|describe|describes|cover|covers|"
    r"concern|concerns|relate|relates|deal|deals|talk|talks|are about|is about|mention|mentions)\b",
    re.IGNORECASE)
Retriever = Callable[[str, int], list[RetrievedChunk]]


class AgentLoadError(RuntimeError):
    """The config cannot be run (unknown tools, missing documents, broken prompt, ...)."""


def _stems(text: str) -> set[str]:
    return {light_stem(w) for w in content_words(text)}


def _no_info(sentence: str) -> bool:
    return bool(_NO_INFO.search(sentence) and _NO_INFO_SUBJECT.search(sentence))


def is_soft_refusal(text: str) -> bool:
    """True when EVERY sentence of an answer only says the information is missing (or redirects).

    "The documents do not contain any information about training programs." -> True;
    "The documents do not specify the colour. The warranty is 12 months." -> False (it answers).
    """
    sents = [x.strip() for x in _SENTENCES.split(text.strip()) if x.strip()]
    if not sents or not _no_info(sents[0]):
        return False
    return all(_no_info(x) or _REDIRECT.search(x) or (_META.search(x) and not re.search(r"\d", x))
               for x in sents)


def question_coverage(question: str, passages: list[str]) -> float:
    """Share of the question's (stemmed) content words that occur in the passages."""
    words = _stems(question)
    if not words:
        return 1.0
    found = {light_stem(w) for p in passages for w in content_words(p)}
    return round(len(words & found) / len(words), 3)


def topic_hits(question: str, topics: list[str], min_coverage: float = 1.0) -> list[str]:
    """Topics whose content words occur in the question (stemmed).

    A topic matches when all its content words appear (or >= 2/3 of them for topics with
    three or more content words), or at least `min_coverage` of them if that is lower.
    """
    q = _stems(question)
    out = []
    for t in topics:
        words = list(dict.fromkeys(light_stem(w) for w in content_words(t)))
        if not words:
            continue
        cov = sum(w in q for w in words) / len(words)
        need = min(min_coverage, 2 / 3 if len(words) >= 3 else 1.0)
        if cov >= need:
            out.append(t)
    return out


def _norm_source(s: str) -> str:
    return s.strip().strip("[]\"'").replace("\\", "/").lower()


class Agent:
    """A runnable agent built from a declarative `AgentConfig`."""

    def __init__(
        self,
        config: AgentConfig,
        *,
        config_path: str | Path | None = None,
        llm: LLMClient | None = None,
        retriever: Retriever | None = None,
        client: Any = None,
        embedder: Any = None,
        strict: bool = False,
        docs_dir: str | Path | None = None,
    ) -> None:
        """Validate the config, prepare the index and instantiate only the listed tools.

        Args:
            config: the agent definition.
            config_path: file the config came from (relative `docs_dir` resolves against it).
            llm: model client (default `get_llm()`).
            retriever: inject `(query, k) -> hits` to bypass Chroma (tests).
            client / embedder: Chroma client and embedder overrides (tests).
            strict: if True, any generator-validator error is fatal; otherwise it is a warning.
            docs_dir: override `knowledge.docs_dir` (e.g. a committed config moved to another
                machine, where the recorded absolute path does not exist).

        Raises:
            AgentLoadError: if the config cannot be run.
        """
        from forgeai.llm import get_llm

        self.config = config
        self.config_path = Path(config_path) if config_path else None
        self.load_warnings: list[str] = []
        self.docs_dir = Path(docs_dir).resolve() if docs_dir else self._resolve_docs_dir()
        self.tables: list[TableData] = []
        documents = []
        if self.docs_dir is not None and self.docs_dir.is_dir():
            loaded = load_folder(self.docs_dir)
            self.tables, documents = loaded.tables, loaded.documents
        elif retriever is None or "csv_lookup" in config.tools:
            raise AgentLoadError(f"document folder not found: {config.knowledge.docs_dir!r}")
        self.documents = documents

        self._check_runnable(strict)
        try:
            self.tools: ToolRegistry = build_registry(
                config.tools, self.tables, timezone=get_settings().tool_timezone)
        except UnknownToolError as exc:
            raise AgentLoadError(str(exc)) from exc
        self.llm = llm or get_llm()
        self.collection_name: str | None = None
        if retriever is not None:
            self._retrieve: Retriever = retriever
        else:
            self._retrieve = self._prepare_index(documents, client, embedder)
        tool_text = self.tools.build_tool_call_instructions(
            config.tools, final_format=self._final_format_hint()) if config.tools else ""
        self.system_message = config.system_prompt.rstrip() + (f"\n\n{tool_text}" if tool_text else "")

    # --- loading ------------------------------------------------------------------

    @classmethod
    def from_config(cls, path: str | Path, **kwargs: Any) -> "Agent":
        """Load `agent_config.json` from `path` and build the agent."""
        p = Path(path)
        try:
            cfg = AgentConfig.model_validate_json(p.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            raise AgentLoadError(f"invalid agent config {p}: {exc}") from exc
        return cls(cfg, config_path=p, **kwargs)

    def _resolve_docs_dir(self) -> Path | None:
        raw = self.config.knowledge.docs_dir
        if not raw:
            return None
        p = Path(raw)
        if not p.is_absolute():
            candidates = ([(self.config_path.parent / p).resolve()] if self.config_path else [])
            candidates.append(p.resolve())                       # relative to the working dir
            p = next((c for c in candidates if c.is_dir()), candidates[0])
        return p

    def _check_runnable(self, strict: bool) -> None:
        cfg = self.config
        errors: list[str] = []
        if "csv_lookup" in cfg.tools and not self.tables:
            errors.append("csv_lookup is attached but the document folder has no CSV table")
        if cfg.retrieval.similarity_threshold > cfg.refusal_policy.min_top_score:
            errors.append("retrieval.similarity_threshold exceeds refusal_policy.min_top_score")
        errors += [f"system prompt has a leftover {p}" for p in find_placeholders(cfg.system_prompt)]
        if errors:
            raise AgentLoadError("config is not runnable: " + "; ".join(errors))
        report = validate_agent_config(cfg, default_registry(tables=self.tables))
        if not report.ok:
            if strict:
                raise AgentLoadError("config failed validation: " + "; ".join(report.errors))
            self.load_warnings += [f"validation: {e}" for e in report.errors]
        self.load_warnings += report.warnings

    def _prepare_index(self, documents: list, client: Any, embedder: Any) -> Retriever:
        """Reuse the config's collection if it matches the chunking; otherwise (re)build it."""
        cfg = self.config
        name = cfg.knowledge.collection_name or collection_name_for("agent", cfg.name)
        self.collection_name = name
        rebuild_reason = None
        try:
            info = collection_info(name, client=client)
            meta = info["metadata"]
            if info["count"] == 0:
                rebuild_reason = "collection is empty"
            elif meta.get("chunking") != cfg.chunking.model_dump():
                rebuild_reason = "collection was built with different chunking"
            elif cfg.knowledge.embedding_model and meta.get("embedding_model") not in (
                    None, cfg.knowledge.embedding_model):
                rebuild_reason = "collection was built with a different embedding model"
        except Exception:  # noqa: BLE001 - missing collection
            rebuild_reason = "collection not found"
        if rebuild_reason:
            if not documents:
                raise AgentLoadError(f"cannot build index ({rebuild_reason}): no usable documents")
            self.load_warnings.append(f"index rebuilt: {rebuild_reason}")
            build_index(documents, cfg.chunking, name, client=client, embedder=embedder)

        def _retriever(query: str, k: int) -> list[RetrievedChunk]:
            return retrieve(query, name, top_k=k, min_score=0.0, client=client, embedder=embedder)

        return _retriever

    def _final_format_hint(self) -> str:
        return ('the JSON answer object from "' + SECTION_OUTPUT.lstrip("# ") +
                '": {"answer": ..., "sources": [...], "confidence": ..., "refused": ..., '
                '"refusal_reason": ...}')

    def retrieve(self, query: str, k: int | None = None) -> list[RetrievedChunk]:
        """Retrieve exactly as `answer` does (best first), e.g. for eval gates.

        With `retrieval.keyword_query`, a second query made of the question's content words is
        run and hits are merged by chunk id (max score), then the best `k` are kept.
        """
        k = k or self.config.retrieval.top_k
        hits = list(self._retrieve(query, k))
        if self.config.retrieval.keyword_query:
            kw = " ".join(content_words(query))
            if kw and kw != query:
                best: dict[str, RetrievedChunk] = {h.chunk.chunk_id: h for h in hits}
                for h in self._retrieve(kw, k):
                    cur = best.get(h.chunk.chunk_id)
                    if cur is None or h.score > cur.score:
                        best[h.chunk.chunk_id] = h
                hits = list(best.values())
        return sorted(hits, key=lambda h: -h.score)[:k]

    def describe(self) -> str:
        """One-paragraph description for the chat banner."""
        c = self.config
        return (f"{c.name}: {c.description}\nTopics: {', '.join(c.answer_topics) or '(none)'}\n"
                f"Tools: {', '.join(c.tools) or 'none'} | documents: {self.docs_dir} | "
                f"index: {self.collection_name or 'injected retriever'}")

    # --- answering ------------------------------------------------------------------

    def answer(self, question: str, history: list[Message] | None = None) -> AgentResponse:
        """Answer one question following the output contract. Never raises on model output."""
        t0 = time.perf_counter()
        calls_before = len(self.llm.usage.calls)
        history = list(history or [])[-HISTORY_MESSAGES:]
        query = self._retrieval_query(question, history)
        trace = Trace(question=question, retrieval_query=query)
        try:
            resp = self._answer(question, history, query, trace)
        except LLMError as exc:
            trace.warnings.append(f"LLM unavailable: {exc}")
            resp = self._refusal(trace, "fallback", "The language model is unavailable right now.",
                                 fallback="safe_refusal")
        calls = self.llm.usage.calls[calls_before:]
        trace.llm_calls = len(calls)
        trace.prompt_tokens = sum(c.prompt_tokens for c in calls)
        trace.completion_tokens = sum(c.completion_tokens for c in calls)
        trace.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return resp

    def _retrieval_query(self, question: str, history: list[Message]) -> str:
        """Short follow-ups ("and in winter?", "what about DVDs?") get the previous user turn.

        Only questions that are short AND carry a follow-up cue are expanded, so a new,
        unrelated question is never polluted by the previous one.
        """
        prev = [m["content"] for m in history if m.get("role") == "user"]
        if prev and len(content_words(question)) < 4 and _FOLLOW_UP.search(question):
            return f"{prev[-1]} {question}"
        return question

    def _answer(self, question: str, history: list[Message], query: str,
                trace: Trace) -> AgentResponse:
        cfg, rp = self.config, self.config.refusal_policy
        hits = self.retrieve(query, cfg.retrieval.top_k)
        floor = cfg.retrieval.similarity_threshold
        context = [h for h in hits if h.score >= floor]
        trace.best_score = round(hits[0].score, 4) if hits else 0.0
        trace.retrieved = [
            TraceChunk(chunk_id=h.chunk.chunk_id, source=h.chunk.source, page=h.chunk.page,
                       section=h.chunk.section, score=round(h.score, 4), in_context=h in context,
                       text=h.chunk.text) for h in hits]
        trace.steps.append(f"retrieved {len(hits)} chunk(s), best {trace.best_score:.2f}, "
                           f"{len(context)} above floor {floor:.2f}")

        # deterministic pre-checks
        if "must_refuse_topic" in rp.conditions:
            absolute = topic_hits(question, rp.absolute_refuse_topics)
            if absolute:
                t = absolute[0]
                return self._refusal(trace, "must_refuse_topic",
                                     f"Questions about '{t}' are outside what this assistant "
                                     f"can answer ({rp.refuse_topic_reasons.get(t, 'refused')}).")
            policy = [t for t in rp.refuse_topics
                      if t.lower() not in {a.lower() for a in rp.absolute_refuse_topics}]
            pol_hits = topic_hits(question, policy)
            if pol_hits:
                carved = [a for t in pol_hits for a in rp.refuse_topic_exceptions.get(t, [])]
                ans = topic_hits(question, list(dict.fromkeys(cfg.answer_topics + carved)),
                                 min_coverage=0.5)
                if ans and rp.answer_topics_take_precedence:
                    trace.steps.append(f"precedence: answer topic '{ans[0]}' over refuse topic "
                                       f"'{pol_hits[0]}'")
                else:
                    t = pol_hits[0]
                    return self._refusal(trace, "must_refuse_topic",
                                         f"Questions about '{t}' are outside this assistant's scope.")
        tool_reason = self._tool_trigger(question)
        prefetched = self._prefetch_tables(question, trace)
        if prefetched and not tool_reason:
            tool_reason = "csv_lookup prefetch found matching rows"
        if tool_reason:
            trace.steps.append(f"tool path available: {tool_reason}")
        low = trace.best_score < rp.min_top_score
        if low and not tool_reason and (
                "low_retrieval_score" in rp.conditions or "no_context" in rp.conditions):
            return self._refusal(trace, "low_retrieval_score",
                                 f"No relevant information was found in the documents (best match "
                                 f"{trace.best_score:.2f} < {rp.min_top_score:.2f}).")

        if rp.min_question_coverage > 0 and not tool_reason:
            cov = question_coverage(question, [h.chunk.text for h in context])
            trace.question_coverage = cov
            if cov < rp.min_question_coverage:
                return self._refusal(trace, "low_question_support",
                                     f"Most of what the question asks about does not appear in "
                                     f"the retrieved documents (coverage {cov:.2f} < "
                                     f"{rp.min_question_coverage:.2f}).")

        context_text = self._format_context(context, prefetched)
        messages: list[Message] = [{"role": "system", "content": self.system_message}, *history,
                                   {"role": "user", "content": load_prompt(
                                       "runtime_user_turn", context=context_text,
                                       question=question)}]
        answer, raw = self._converse(messages, trace)
        if answer is None:
            answer = self._repair_or_fallback(raw, context_text, question, trace)
            if answer is None:
                return self._refusal(trace, "fallback", "The assistant could not produce a "
                                     "valid answer.", fallback="safe_refusal")
        return self._finalize(answer, context, trace)

    def _tool_trigger(self, question: str) -> str | None:
        """Why an attached tool might answer this question even without good retrieval."""
        tools = self.config.tools
        if "csv_lookup" in tools:
            m = table_term_matches(question, self.tables)
            words = {x.split("~", 1)[0] for x in m}
            if len(words) >= MIN_TABLE_TERMS:
                return f"csv_lookup ({', '.join(m[:2])})"
        for name, rx in (("weather", WEATHER_TERMS), ("current_date", DATE_TERMS),
                         ("calculator", COMPUTE_TERMS)):
            if name in tools and rx.search(question):
                return f"{name} ('{rx.search(question).group(0)}')"
        return None

    def _prefetch_tables(self, question: str, trace: Trace) -> list[ToolCallTrace]:
        """Run the csv_lookup calls the question clearly calls for (see `table_prefetch`)."""
        if "csv_lookup" not in self.config.tools or not self.tables:
            return []
        done: list[ToolCallTrace] = []
        for args in plan_csv_lookups(question, self.tables):
            result = self.tools.execute(ToolCall(tool="csv_lookup", args=args),
                                        allowed=self.config.tools)
            tc = ToolCallTrace(tool="csv_lookup", args=args, ok=result.ok,
                               output=result.output if result.ok else None, error=result.error,
                               latency_ms=result.latency_ms, prefetched=True)
            trace.tool_calls.append(tc)
            trace.steps.append(f"table prefetch: csv_lookup {args.get('key_column')}="
                               f"{args.get('key_value')!r} -> {'ok' if result.ok else 'error'}")
            if result.ok:
                done.append(tc)
        return done

    @staticmethod
    def _format_context(context: list[RetrievedChunk],
                        prefetched: list[ToolCallTrace] | None = None) -> str:
        parts = []
        for i, h in enumerate(context, 1):
            c = h.chunk
            loc = (f", page {c.page}" if c.page else "") + (f", section: {c.section}" if c.section else "")
            parts.append(f"[{i}] source: {c.source}{loc}\n{c.text.strip()}")
        for j, tc in enumerate(prefetched or [], 1):
            rows = json.dumps(tc.output, ensure_ascii=False, default=str)
            parts.append(f"[T{j}] source: tool:csv_lookup (exact table rows for "
                         f"{tc.args.get('key_column')} = {tc.args.get('key_value')!r}; prefer "
                         f"these values over other passages)\n{rows}")
        if not parts:
            return "(no relevant passages were retrieved)"
        return "\n\n".join(parts)

    # --- LLM conversation ----------------------------------------------------------

    def _chat(self, messages: list[Message], trace: Trace) -> str:
        schema = None if self.config.tools else decoding_schema()
        raw = self.llm.chat(messages, temperature=self.config.temperature, json_schema=schema)
        trace.raw_outputs.append(raw[:_RAW_KEEP])
        return raw

    def _converse(self, messages: list[Message], trace: Trace) -> tuple[AgentAnswer | None, str]:
        """Run the reply / tool loop. Returns `(answer or None, last raw reply)`."""
        calls = 0
        limit_sent = False
        raw = ""
        for _ in range(MAX_TOOL_CALLS + 2):
            raw = self._chat(messages, trace)
            kind, value = self._parse(raw, trace)
            if kind == "answer":
                return value, raw
            if kind == "tool" and self.config.tools and not limit_sent:
                if calls >= MAX_TOOL_CALLS:
                    trace.steps.append(f"tool-call limit ({MAX_TOOL_CALLS}) reached")
                    trace.warnings.append(f"model asked for more than {MAX_TOOL_CALLS} tool calls")
                    messages += [{"role": "assistant", "content": raw},
                                 {"role": "user", "content": load_prompt(
                                     "runtime_tool_limit", max_calls=MAX_TOOL_CALLS)}]
                    limit_sent = True
                    continue
                result = self.tools.execute(value, allowed=self.config.tools)
                calls += 1
                trace.tool_calls.append(ToolCallTrace(
                    tool=value.tool, args=value.args, ok=result.ok,
                    output=result.output if result.ok else None, error=result.error,
                    latency_ms=result.latency_ms))
                trace.steps.append(f"tool call {calls}: {value.tool} -> "
                                   f"{'ok' if result.ok else 'error'}")
                messages += [{"role": "assistant", "content": raw},
                             {"role": "user", "content": load_prompt(
                                 "runtime_tool_result", result=result.to_llm_text(),
                                 remaining=MAX_TOOL_CALLS - calls)}]
                continue
            if kind == "tool":
                trace.warnings.append("tool call ignored (no tools attached or limit reached)")
            break
        return None, raw

    def _parse(self, raw: str, trace: Trace) -> tuple[str, Any]:
        """Classify a reply as ("tool", ToolCall), ("answer", AgentAnswer) or ("invalid", None)."""
        try:
            data = json.loads(extract_json_text(raw))
        except (ValueError, TypeError):
            return "invalid", None
        if not isinstance(data, dict):
            return "invalid", None
        if "tool" in data and "answer" not in data:
            try:
                return "tool", ToolCall.model_validate(data)
            except ValidationError:
                return "invalid", None
        if "answer" not in data:
            return "invalid", None
        try:
            return "answer", AgentAnswer.model_validate(data)
        except ValidationError:
            pass
        if not isinstance(data.get("answer"), str):
            return "invalid", None
        # incomplete object (e.g. the bare {"answer": ...} tool-protocol form): fill safe defaults
        refused = bool(data.get("refused", False))
        sources = data.get("sources") if isinstance(data.get("sources"), list) else []
        conf = data.get("confidence") if data.get("confidence") in ("high", "medium", "low") else "low"
        try:
            ans = AgentAnswer(answer=data["answer"], sources=[str(s) for s in sources],
                              confidence=conf, refused=refused,
                              refusal_reason=(data.get("refusal_reason") or "declined by the model")
                              if refused else None)
        except ValidationError:
            return "invalid", None
        trace.fallback = "incomplete_object"
        trace.warnings.append("reply was an incomplete answer object; missing fields defaulted")
        return "answer", ans

    def _repair_or_fallback(self, raw: str, context_text: str, question: str,
                            trace: Trace) -> AgentAnswer | None:
        """Repair via `generate_json`; else a flagged plain-text answer; else None (refuse)."""
        trace.steps.append("reply invalid: attempting repair")
        try:
            fixed = self.llm.generate_json(
                load_prompt("runtime_repair", context=context_text, question=question,
                            reply=raw[:_RAW_KEEP]),
                AgentAnswer, system=self.config.system_prompt, temperature=0.0)
            trace.fallback = "repaired"
            trace.warnings.append("model reply was not a valid answer object; repaired")
            return fixed
        except LLMError as exc:
            trace.warnings.append(f"repair failed: {type(exc).__name__}")
        text = raw.strip()
        if len(text) >= 20 and not text.lstrip().startswith(("{", "[")) and re.search(r"[A-Za-z]{3}", text):
            trace.fallback = "plain_text"
            trace.warnings.append("returned the model's plain-text reply UNVERIFIED (no valid "
                                  "answer object, no citations)")
            words = text.split()
            limit = self.config.output_contract.max_answer_words
            return AgentAnswer(answer=" ".join(words[:limit]), sources=[], confidence="low",
                               refused=False)
        return None

    # --- final answer ----------------------------------------------------------------

    def _finalize(self, ans: AgentAnswer, context: list[RetrievedChunk],
                  trace: Trace) -> AgentResponse:
        trace.claimed_sources = list(ans.sources)
        if not ans.refused and is_soft_refusal(ans.answer):
            trace.steps.append("soft refusal detected: the answer only states that the "
                               "information is missing")
            return AgentResponse(answer=self.config.refusal_policy.refusal_message, sources=[],
                                 confidence="high", refused=True,
                                 refusal_reason=f"The documents do not cover this "
                                                f"(model said: {ans.answer[:160]})",
                                 refusal_kind="soft_refusal", trace=trace)
        if ans.refused:
            trace.steps.append("model refused")
            return AgentResponse(answer=ans.answer or self.config.refusal_policy.refusal_message,
                                 sources=[], confidence=ans.confidence, refused=True,
                                 refusal_reason=ans.refusal_reason, refusal_kind="model",
                                 trace=trace)
        known: dict[str, str] = {}
        for h in context:
            src = h.chunk.source
            known[_norm_source(src)] = src
            known[_norm_source(Path(src).name)] = src
        for tc in trace.tool_calls:
            if tc.ok:
                known[f"tool:{tc.tool}"] = f"tool:{tc.tool}"
                known[tc.tool] = f"tool:{tc.tool}"
        verified: list[str] = []
        dropped: list[str] = []
        for claimed in ans.sources:
            n = _norm_source(claimed)
            match = known.get(n) or next((v for k, v in known.items() if k and k in n), None)
            if match:
                if match not in verified:
                    verified.append(match)
            else:
                dropped.append(claimed)
        confidence = ans.confidence
        ok = True
        if dropped:
            trace.dropped_sources = dropped
            trace.warnings.append(f"dropped unverifiable source(s) {dropped}")
            confidence, ok = "low", False
        if self.config.output_contract.require_citations and not verified:
            trace.warnings.append("answer has no verifiable citation")
            confidence, ok = "low", False
        words = len(ans.answer.split())
        if words > self.config.output_contract.max_answer_words:
            trace.warnings.append(f"answer has {words} words (limit "
                                  f"{self.config.output_contract.max_answer_words})")
        trace.steps.append(f"answered with {len(verified)} verified source(s)")
        return AgentResponse(answer=ans.answer, sources=verified, confidence=confidence,
                             refused=False, refusal_reason=None, citations_verified=ok,
                             trace=trace)

    def _refusal(self, trace: Trace, kind: str, reason: str,
                 fallback: str | None = None) -> AgentResponse:
        trace.steps.append(f"refused ({kind}): {reason}")
        if fallback:
            trace.fallback = fallback  # type: ignore[assignment]
        return AgentResponse(answer=self.config.refusal_policy.refusal_message, sources=[],
                             confidence="high" if kind != "fallback" else "low", refused=True,
                             refusal_reason=reason, refusal_kind=kind,  # type: ignore[arg-type]
                             trace=trace)
