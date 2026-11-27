"""Generic runtime: refusals, citations, tool loop, malformed output, two configs (mocked LLM)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from forgeai.docproc.models import Chunk, RetrievedChunk
from forgeai.llm.base import LLMError
from forgeai.runtime import MAX_TOOL_CALLS, Agent, AgentLoadError, topic_hits
from forgeai.runtime.chat import format_response, run_chat
from forgeai.schemas.agent_config import AgentConfig

AGENTS = Path(__file__).parent / "fixtures" / "agents"
STATION = AGENTS / "station_agent.json"
LIBRARY = AGENTS / "library_agent.json"


class Hits:
    """Fake retriever: fixed (source, score, text) hits; records queries."""

    def __init__(self, *hits: tuple[str, float, str]) -> None:
        self.hits = hits
        self.queries: list[str] = []

    def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
        self.queries.append(query)
        return [RetrievedChunk(chunk=Chunk(chunk_id=f"c{i}", text=t, source=s, file_type="md",
                                           char_start=0, char_end=len(t), section="S"), score=sc)
                for i, (s, sc, t) in enumerate(self.hits[:k])]


LOANS = ("loans.md", 0.62, "Books may be borrowed for 21 days. DVDs for 7 days.")
FEES = ("loans.md", 0.48, "Overdue items are charged 0.20 per day, up to 6.00 per item.")
STOCK = ("instruments.csv", 0.52, "name: Water salinity probe; unit_cost_eur: 410; in_stock: 1")


def _answer(text: str = "Books can be borrowed for 21 days.", sources=("loans.md",),
            confidence: str = "high", refused: bool = False, reason=None) -> str:
    return json.dumps({"answer": text, "sources": list(sources), "confidence": confidence,
                       "refused": refused, "refusal_reason": reason})


def _agent(scripted, path: Path, replies: list[Any], *hits) -> Agent:
    return Agent.from_config(path, llm=scripted(replies), retriever=Hits(*hits))


# --- refusals ------------------------------------------------------------------------

def test_low_score_refuses_without_calling_the_llm(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [], ("membership.md", 0.12, "Opening hours ..."))
    r = agent.answer("What is the capital of Peru?")
    assert r.refused and r.refusal_kind == "low_retrieval_score"
    assert "0.12 < 0.30" in r.refusal_reason and r.answer.startswith("Sorry")
    assert agent.llm.requests == [] and r.trace.llm_calls == 0
    assert r.trace.retrieved[0].score == 0.12 and not r.trace.retrieved[0].in_context


def test_absolute_refuse_topic_is_refused_even_with_good_retrieval(scripted) -> None:
    agent = _agent(scripted, STATION, [], ("station_handbook.md", 0.7, "Staff ..."))
    r = agent.answer("What are the staff salaries this year?")
    assert r.refused and r.refusal_kind == "must_refuse_topic" and "staff salaries" in r.refusal_reason
    assert agent.llm.requests == []


def test_policy_refuse_topic_yields_to_answer_topic(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [_answer("Overdue items cost 0.20 per day.")], FEES)
    r = agent.answer("Is there legal advice on overdue fees I should know?")
    assert not r.refused and any("precedence" in s for s in r.trace.steps)
    plain = _agent(scripted, LIBRARY, [], FEES).answer("Can you give me legal advice?")
    assert plain.refused and plain.refusal_kind == "must_refuse_topic"


def test_model_refusal_is_passed_through(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [_answer("Sorry.", (), "low", True, "not in context")], LOANS)
    r = agent.answer("Can I borrow a boat?")
    assert r.refused and r.refusal_kind == "model" and r.refusal_reason == "not in context"


# --- citations -----------------------------------------------------------------------

def test_valid_citations_are_kept_and_normalised(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [_answer(sources=["[Loans.md]"])], LOANS)
    r = agent.answer("How long can I borrow a book?")
    assert r.sources == ["loans.md"] and r.citations_verified and r.confidence == "high"
    assert "Books can be borrowed" in r.answer


def test_unverifiable_citation_is_dropped_and_confidence_lowered(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [_answer(sources=["loans.md", "policy_2019.pdf"])], LOANS)
    r = agent.answer("How long can I borrow a book?")
    assert r.sources == ["loans.md"] and r.trace.dropped_sources == ["policy_2019.pdf"]
    assert r.confidence == "low" and not r.citations_verified
    assert r.trace.claimed_sources == ["loans.md", "policy_2019.pdf"]


def test_answer_without_any_verifiable_source_is_low_confidence(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [_answer(sources=["made_up.md"])], LOANS)
    r = agent.answer("How long can I borrow a book?")
    assert r.sources == [] and r.confidence == "low" and not r.citations_verified
    assert "no verifiable citation" in " ".join(r.trace.warnings)


def test_retrieved_but_out_of_context_chunk_cannot_be_cited(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [_answer(sources=["membership.md"])], LOANS,
                   ("membership.md", 0.10, "Membership is free."))  # below the 0.25 floor
    r = agent.answer("How long can I borrow a book?")
    assert r.sources == [] and r.trace.dropped_sources == ["membership.md"]


# --- tool loop -------------------------------------------------------------------------

def _calc(expr: str = "410*2") -> str:
    return json.dumps({"tool": "calculator", "args": {"expression": expr}})


def test_tool_loop_executes_tools_and_cites_them(scripted) -> None:
    final = _answer("Two probes cost 820 EUR.", ["instruments.csv", "tool:calculator"])
    agent = _agent(scripted, STATION, [_calc(), final], STOCK)
    r = agent.answer("How much do two salinity probes cost in total?")
    assert [(t.tool, t.ok, t.output["result"]) for t in r.trace.tool_calls] == [
        ("calculator", True, 820)]
    assert r.sources == ["instruments.csv", "tool:calculator"] and r.citations_verified
    assert "Tool result" in agent.llm.requests[1][-1]["content"]


def test_tool_loop_is_capped_at_three_calls(scripted) -> None:
    final = _answer("Done.", ["instruments.csv"])
    agent = _agent(scripted, STATION, [_calc()] * 5 + [final], STOCK)
    r = agent.answer("How much do two salinity probes cost in total?")
    assert len(r.trace.tool_calls) == MAX_TOOL_CALLS == 3
    assert any("limit (3) reached" in s for s in r.trace.steps)
    assert "maximum number of tool calls" in agent.llm.requests[4][-1]["content"]
    # after the limit message the model asked for a 5th tool -> ignored, then repaired
    assert not r.refused and r.answer == "Done."


def test_unattached_tool_is_refused_by_the_runtime(scripted) -> None:
    final = _answer("21 days.", ["loans.md"])
    agent = _agent(scripted, LIBRARY, [_calc("21+7"), final], LOANS)
    r = agent.answer("How many days is 21 plus 7 days of loan?")
    (tc,) = r.trace.tool_calls
    assert tc.tool == "calculator" and not tc.ok and "not available" in tc.error
    assert agent.tools.names() == ["current_date"]


def test_tool_trigger_bypasses_low_score_refusal(scripted) -> None:
    final = _answer("One probe is in stock.", ["tool:csv_lookup"])
    lookup = json.dumps({"tool": "csv_lookup", "args": {"key_column": "name",
                                                         "key_value": "salinity probe"}})
    agent = _agent(scripted, STATION, [lookup, final], ("instruments.csv", 0.2, "Table ..."))
    r = agent.answer("Is the salinity probe in stock?")
    assert not r.refused and r.trace.tool_calls[0].ok
    assert r.trace.tool_calls[0].output["rows"][0]["in_stock"] == "1"
    assert any("tool path available: csv_lookup" in s for s in r.trace.steps)


# --- malformed output ------------------------------------------------------------------

def test_malformed_json_is_repaired(scripted) -> None:
    agent = _agent(scripted, LIBRARY, ["{answer: 21 days, sources: loans.md", _answer()], LOANS)
    r = agent.answer("How long can I borrow a book?")
    assert r.trace.fallback == "repaired" and not r.refused and r.sources == ["loans.md"]


def test_unrepairable_prose_becomes_flagged_plain_text(scripted) -> None:
    prose = "You can usually borrow books for twenty one days at this library."
    agent = _agent(scripted, LIBRARY, [prose, "x", "y", "z"], LOANS)
    r = agent.answer("How long can I borrow a book?")
    assert r.trace.fallback == "plain_text" and r.answer == prose
    assert r.confidence == "low" and not r.citations_verified and r.sources == []
    assert any("UNVERIFIED" in w for w in r.trace.warnings)


def test_unrepairable_garbage_becomes_safe_refusal(scripted) -> None:
    agent = _agent(scripted, LIBRARY, ["{", "x", "y", "z"], LOANS)
    r = agent.answer("How long can I borrow a book?")
    assert r.refused and r.refusal_kind == "fallback" and r.trace.fallback == "safe_refusal"


def test_incomplete_answer_object_is_accepted_with_defaults(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [json.dumps({"answer": "21 days."})], LOANS)
    r = agent.answer("How long can I borrow a book?")
    assert r.answer == "21 days." and r.trace.fallback == "incomplete_object"
    assert r.confidence == "low" and not r.citations_verified


def test_llm_failure_never_crashes(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [LLMError("connection refused")], LOANS)
    r = agent.answer("How long can I borrow a book?")
    assert r.refused and r.refusal_kind == "fallback" and "unavailable" in r.trace.warnings[0]


def test_trace_records_tokens_latency_and_raw_output(scripted) -> None:
    agent = _agent(scripted, LIBRARY, [_answer()], LOANS)
    r = agent.answer("How long can I borrow a book?")
    t = r.trace
    assert t.llm_calls == 1 and t.prompt_tokens == 10 and t.completion_tokens == 5
    assert t.latency_ms > 0 and t.raw_outputs and t.retrieved[0].in_context


# --- loading ---------------------------------------------------------------------------

def _write_cfg(tmp_path: Path, **update) -> Path:
    cfg = AgentConfig.model_validate_json(LIBRARY.read_text("utf-8"))
    data = cfg.model_dump(mode="json")
    data["knowledge"]["docs_dir"] = str((AGENTS / "../docs_library").resolve())
    for k, v in update.items():
        data[k] = v
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_load_errors(scripted, tmp_path: Path) -> None:
    with pytest.raises(AgentLoadError, match="unknown tool"):
        Agent.from_config(_write_cfg(tmp_path, tools=["web_search"]), llm=scripted([]),
                          retriever=Hits(LOANS))
    with pytest.raises(AgentLoadError, match="no CSV table"):
        Agent.from_config(_write_cfg(tmp_path, tools=["csv_lookup"]), llm=scripted([]),
                          retriever=Hits(LOANS))
    p = _write_cfg(tmp_path)
    data = json.loads(p.read_text("utf-8"))
    data["knowledge"]["docs_dir"] = str(tmp_path / "missing")
    p.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(AgentLoadError, match="document folder not found"):
        Agent.from_config(p, llm=scripted([]))
    (tmp_path / "bad.json").write_text("{}", encoding="utf-8")
    with pytest.raises(AgentLoadError, match="invalid agent config"):
        Agent.from_config(tmp_path / "bad.json", llm=scripted([]))


def test_strict_mode_rejects_validator_errors(scripted, tmp_path: Path) -> None:
    p = _write_cfg(tmp_path, system_prompt="You answer from the documents only. " * 3)
    agent = Agent.from_config(p, llm=scripted([]), retriever=Hits(LOANS))  # lenient: warnings
    assert any("lacks section" in w for w in agent.load_warnings)
    with pytest.raises(AgentLoadError, match="failed validation"):
        Agent.from_config(p, llm=scripted([]), retriever=Hits(LOANS), strict=True)


def test_hand_made_fixtures_are_valid_configs() -> None:
    for p in (STATION, LIBRARY):
        cfg = AgentConfig.model_validate_json(p.read_text("utf-8"))
        assert cfg.knowledge.docs_dir.startswith("../")


# --- two different configs, same runtime, real index --------------------------------------

@pytest.fixture(scope="module")
def real_index() -> dict[str, Any]:
    from forgeai.docproc.indexer import get_client, get_embedder

    emb = get_embedder()
    try:
        emb.embed(["warm-up"])
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"embedding model unavailable: {exc}")
    return {"client": get_client(ephemeral=True), "embedder": emb}


def test_two_configs_load_with_the_same_runtime(scripted, real_index) -> None:
    station = Agent.from_config(STATION, llm=scripted([]), **real_index)
    library = Agent.from_config(LIBRARY, llm=scripted([_answer()]), **real_index)
    assert station.tools.names() == ["csv_lookup", "calculator"]
    assert library.tools.names() == ["current_date"]
    assert station.collection_name != library.collection_name
    assert any("index rebuilt" in w for w in station.load_warnings)
    r = library.answer("How long can I borrow a book?")
    assert not r.refused and r.sources == ["loans.md"]
    assert r.trace.retrieved[0].source == "loans.md" and r.trace.best_score > 0.3
    s = station.answer("How is grey water recycled?")  # no LLM reply scripted -> safe refusal
    assert s.trace.retrieved[0].source == "station_handbook.md"
    again = Agent.from_config(LIBRARY, llm=scripted([]), **real_index)
    assert not any("index rebuilt" in w for w in again.load_warnings)  # index reused


def test_index_rebuilt_when_chunking_changes(scripted, real_index, tmp_path: Path) -> None:
    data = json.loads(LIBRARY.read_text("utf-8"))
    data["knowledge"]["docs_dir"] = str((AGENTS / "../docs_library").resolve())
    data["knowledge"]["collection_name"] = f"tmp_{uuid.uuid4().hex[:8]}"
    p = tmp_path / "c.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    Agent.from_config(p, llm=scripted([]), **real_index)
    data["chunking"]["chunk_size"] = 300
    data["chunking"]["chunk_overlap"] = 30
    p.write_text(json.dumps(data), encoding="utf-8")
    a = Agent.from_config(p, llm=scripted([]), **real_index)
    assert any("different chunking" in w for w in a.load_warnings)


# --- chat runner and helpers --------------------------------------------------------------

def test_run_chat_keeps_history_and_handles_commands(scripted) -> None:
    hits = Hits(LOANS)
    agent = Agent.from_config(LIBRARY, llm=scripted([_answer(), _answer("DVDs: 7 days.")]),
                              retriever=hits)
    out: list[str] = []
    responses = run_chat(agent, write=out.append, debug=True,
                         questions=["How long can I borrow a book?", "and dvds?", "/reset",
                                    "/help", "/quit", "never asked"])
    assert len(responses) == 2
    assert hits.queries[1] == "How long can I borrow a book? and dvds?"  # follow-up expanded
    second = agent.llm.requests[1]
    assert [m["role"] for m in second[1:3]] == ["user", "assistant"]  # history sent
    text = "\n".join(out)
    assert "(conversation reset)" in text and "never asked" not in text
    assert "step: retrieved" in text and "sources: loans.md" in text


def test_format_response_for_refusal(scripted) -> None:
    r = _agent(scripted, LIBRARY, [], ("x.md", 0.05, "x")).answer("Unrelated?")
    assert format_response(r).startswith("[refused: low_retrieval_score]")


@pytest.mark.parametrize("question, topics, expected", [
    ("What are the staff salaries?", ["staff salaries"], ["staff salaries"]),
    ("What is the salary of staff?", ["staff salaries"], ["staff salaries"]),
    ("How do I contact staff?", ["staff salaries"], []),
    ("Any financial help?", ["financial matters"], ["financial matters"]),
])
def test_topic_hits(question: str, topics: list[str], expected: list[str]) -> None:
    assert topic_hits(question, topics) == expected


def test_only_cued_short_questions_are_expanded_with_history(scripted) -> None:
    hits = Hits(LOANS)
    agent = Agent.from_config(LIBRARY, llm=scripted([_answer()] * 3), retriever=hits)
    hist = [{"role": "user", "content": "How long can I borrow a book?"},
            {"role": "assistant", "content": "21 days."}]
    agent.answer("What about DVDs?", history=hist)
    agent.answer("When do you open?", history=hist)  # short but a new question
    assert hits.queries == ["How long can I borrow a book? What about DVDs?", "When do you open?"]


def test_single_table_word_does_not_bypass_low_score_refusal(scripted) -> None:
    agent = _agent(scripted, STATION, [], ("instruments.csv", 0.2, "Table ..."))
    r = agent.answer("What is the water temperature in Lisbon?")  # 'water' matches a value only
    assert r.refused and r.refusal_kind == "low_retrieval_score"


def test_decoding_schema_requires_every_answer_field() -> None:
    """Constrained decoding must not let the model skip `sources` (Step 11 HR demo bug)."""
    from forgeai.runtime.agent import decoding_schema

    s = decoding_schema()
    assert set(s["required"]) == {"answer", "sources", "confidence", "refused", "refusal_reason"}


def test_docs_dir_override_and_cwd_fallback(tmp_path, monkeypatch) -> None:
    """A committed config whose recorded docs_dir does not exist can be pointed at its docs."""
    import json as _json

    from forgeai.runtime.agent import Agent
    from forgeai.schemas.agent_config import AgentConfig

    src = Path(__file__).parent / "fixtures" / "agents" / "library_agent.json"
    cfg = _json.loads(src.read_text("utf-8"))
    docs = (src.parent / cfg["knowledge"]["docs_dir"]).resolve()
    cfg["knowledge"]["docs_dir"] = "Z:/moved/away/docs"
    moved = tmp_path / "agent.json"
    moved.write_text(_json.dumps(cfg), "utf-8")
    hits = lambda q, k: []   # noqa: E731 - no index needed
    a = Agent.from_config(moved, llm=object(), retriever=hits, docs_dir=docs)
    assert a.docs_dir == docs
    cfg["knowledge"]["docs_dir"] = docs.name                 # relative to the working directory
    moved.write_text(_json.dumps(cfg), "utf-8")
    monkeypatch.chdir(docs.parent)
    assert Agent(AgentConfig.model_validate(cfg), config_path=moved, llm=object(),
                 retriever=hits).docs_dir == docs
