"""Agent generator: tool veto logic, prompt assembly, validator, schema, pipeline (mocked LLM)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from forgeai.docproc.inventory import DocumentInventory, FileInventory
from forgeai.docproc.models import TableData
from forgeai.generator import (
    GenerationError,
    decide_tools,
    find_placeholders,
    generate_agent_config,
    run_generate,
    select_tools,
    validate_agent_config,
)
from forgeai.generator.heuristics import choose_chunking, choose_retrieval
from forgeai.generator.system_prompt import REQUIRED_SECTIONS, write_persona
from forgeai.generator.tool_selection import ProposedTool, ToolProposal
from forgeai.schemas.agent_config import AgentAnswer, AgentConfig, OutputContract
from forgeai.schemas.agent_config import ChunkingParams
from forgeai.schemas.groundability import (
    EvidenceSnippet,
    GroundabilityReport,
    GroundabilityThresholds,
    TopicVerdict,
)
from forgeai.schemas.requirements import ClarifyingQA, GroundabilityStatus as S, Requirements
from forgeai.tools.registry import TOOL_NAMES, default_registry

FIXTURES = Path(__file__).parent / "fixtures" / "docs"

PRICES = TableData(source="parts.csv", columns=["part_no", "description", "unit_price_usd", "stock"],
                   rows=[{"part_no": "P-1", "description": "valve", "unit_price_usd": "12.5",
                          "stock": "4"},
                         {"part_no": "P-2", "description": "seal kit", "unit_price_usd": "3",
                          "stock": "40"}])


def _req(brief: str, answer: list[str], refuse: list[str] | None = None, **kw) -> Requirements:
    return Requirements(brief=brief, scope=brief[:200], audience="employees", tone="concise",
                        must_answer_topics=answer, must_refuse_topics=refuse or [], **kw)


def _proposal(*names: str) -> ToolProposal:
    return ToolProposal(tools=[ProposedTool(name=n, reason=f"llm wants {n}") for n in names])


def _decisions(sel) -> dict[str, bool]:
    return {d.tool: d.attached for d in sel.decisions}


HR_BRIEF = ("An assistant that answers employee questions about annual leave, sick leave and "
            "parental leave policies for shore staff in Mumbai.")


# --- tool veto logic ----------------------------------------------------------------

def test_hr_docs_only_attaches_no_tools_even_if_llm_wants_them() -> None:
    req = _req(HR_BRIEF, ["annual leave", "sick leave", "parental leave"])
    sel = decide_tools(req, default_registry(), [], proposal=_proposal(
        "weather", "calculator", "current_date", "csv_lookup"))
    assert sel.tools == []
    assert all(not d.attached and d.reason.startswith("rejected because") for d in sel.decisions)
    weather = next(d for d in sel.decisions if d.tool == "weather")
    assert "place name alone is not evidence" in weather.reason
    assert "overrides the LLM proposal" in weather.reason and weather.llm_proposed
    assert "no CSV table (hard veto)" in next(d for d in sel.decisions
                                               if d.tool == "csv_lookup").reason


def test_hr_with_deadlines_gets_only_current_date() -> None:
    req = _req(HR_BRIEF + " Staff ask how many days are left before the leave request deadline.",
               ["leave request deadlines", "annual leave"])
    sel = decide_tools(req, default_registry(), [], proposal=_proposal())
    assert sel.tools == ["current_date"]
    d = next(x for x in sel.decisions if x.tool == "current_date")
    assert "'deadline'" in d.reason and "added by the validator" in d.reason


def test_csv_with_prices_gets_csv_lookup_and_calculator_without_llm() -> None:
    req = _req("Answer buyers' questions about spare part prices and availability.",
               ["spare part prices", "part availability"])
    sel = decide_tools(req, default_registry(tables=[PRICES]), [PRICES], proposal=_proposal())
    assert sel.tools == ["csv_lookup", "calculator"]
    calc = next(d for d in sel.decisions if d.tool == "calculator")
    assert "parts.csv:unit_price_usd" in calc.reason and "'prices'" in calc.reason


def test_csv_evidence_from_groundability_attaches_csv_lookup() -> None:
    req = _req("Help technicians find parts.", ["part catalogue"])
    rep = GroundabilityReport(policy="downgrade_to_refuse", thresholds=GroundabilityThresholds(),
                              topics=[TopicVerdict(
                                  topic="part catalogue", verdict=S.SUPPORTED,
                                  deterministic_verdict=S.SUPPORTED, max_score=0.6,
                                  supporting_chunks=1,
                                  evidence=[EvidenceSnippet(source="parts.csv", score=0.6,
                                                            text="part_no: P-1")])])
    sel = decide_tools(req, default_registry(tables=[PRICES]), [PRICES], report=rep)
    assert "csv_lookup" in sel.tools and "calculator" not in sel.tools


def test_csv_present_but_unused_is_rejected() -> None:
    req = _req(HR_BRIEF, ["annual leave"])
    sel = decide_tools(req, default_registry(tables=[PRICES]), [PRICES],
                       proposal=_proposal("csv_lookup"))  # LLM alone is not evidence
    assert "csv_lookup" not in sel.tools
    d = next(d for d in sel.decisions if d.tool == "csv_lookup")
    assert "no requested topic is answered from them" in d.reason
    assert "overrides the LLM proposal" in d.reason


@pytest.mark.parametrize("brief, expected", [
    ("Help field crews in Rotterdam and Hamburg find the right procedure.", False),
    ("Help field crews plan work using the weather forecast for the site.", True),
    ("Advise skippers on sea state and wind speed before departure.", True),
    ("Questions about the wind turbines and the power systems.", False),
])
def test_weather_needs_explicit_weather_terms(brief: str, expected: bool) -> None:
    sel = decide_tools(_req(brief, ["procedures"]), default_registry(), [],
                       proposal=_proposal("weather"))
    assert ("weather" in sel.tools) is expected


def test_refused_topic_words_do_not_trigger_tools() -> None:
    req = _req("Answer staff questions about the canteen menu, salary calculation and payroll "
               "deadlines.", ["canteen menu"], refuse=["salary calculation", "payroll deadlines"])
    sel = decide_tools(req, default_registry(), [], proposal=_proposal("calculator"))
    assert sel.tools == []


def test_auto_answers_are_not_evidence_but_user_answers_are() -> None:
    qa_auto = [ClarifyingQA(question="Anything else?", answer="Also compute totals.", source="auto")]
    qa_user = [ClarifyingQA(question="Anything else?", answer="Also compute totals.", source="user")]
    reg = default_registry()
    assert decide_tools(_req(HR_BRIEF, ["leave"], clarifying_qa=qa_auto), reg, []).tools == []
    assert decide_tools(_req(HR_BRIEF, ["leave"], clarifying_qa=qa_user), reg, []).tools == [
        "calculator"]


def test_unknown_tool_and_llm_failure_are_recorded(scripted) -> None:
    req = _req(HR_BRIEF, ["annual leave"])
    llm = scripted([json.dumps({"tools": [{"name": "web_search", "reason": "x"}]})])
    sel = select_tools(req, default_registry(), [], None, llm)
    assert sel.tools == [] and any("unknown tool 'web_search'" in w for w in sel.warnings)
    sel2 = select_tools(req, default_registry(), [], None, scripted(["nope"] * 3))
    assert any("proposal failed" in w for w in sel2.warnings)


def test_every_tool_gets_exactly_one_decision() -> None:
    sel = decide_tools(_req(HR_BRIEF, ["leave"]), default_registry(), [])
    assert sorted(d.tool for d in sel.decisions) == sorted(TOOL_NAMES)


# --- heuristics ------------------------------------------------------------------------

def _inv(files: list[tuple[str, str, int]], total_chunks: int) -> DocumentInventory:
    fis = [FileInventory(source=s, file_type=t, size_bytes=c, chunk_count=1, char_count=c)
           for s, t, c in files]
    by: dict[str, int] = {}
    for f in fis:
        by[f.file_type] = by.get(f.file_type, 0) + 1
    return DocumentInventory(folder="x", files=fis, skipped=[], by_type=by,
                             total_chunks=total_chunks, total_chars=sum(f.char_count for f in fis),
                             chunking=ChunkingParams())


def test_heuristics_small_markdown_and_large_pdf() -> None:
    small, why = choose_chunking(_inv([("a.md", "md", 900), ("b.md", "md", 1200)], 8))
    assert (small.strategy, small.chunk_size, small.chunk_overlap) == ("paragraph", 600, 60)
    assert "md" in why and "600" in why
    big, _ = choose_chunking(_inv([("a.pdf", "pdf", 90_000), ("b.md", "md", 2_000)], 500))
    assert (big.strategy, big.chunk_size, big.chunk_overlap) == ("sentence_window", 1000, 150)
    assert choose_retrieval(_inv([("a.md", "md", 10)], 8)).retrieval.top_k == 4
    r = choose_retrieval(_inv([("a.pdf", "pdf", 10)], 500))
    assert r.retrieval.top_k == 6 and r.retrieval.similarity_threshold <= r.min_top_score


# --- system prompt, placeholders, validator ---------------------------------------------

_PERSONA = json.dumps({"agent_name": "Leave Policy Helper",
                       "description": "Answers employee leave questions.",
                       "role": "You are a helpful assistant for employees. You explain leave "
                               "policies clearly and concisely.",
                       "topic_guidance": "Quote the exact number of days when the policy states it."})


def _no_similarity(a: list[str], b: list[str]) -> list[list[float]]:
    return [[0.0] * len(b) for _ in a]


def _generate(scripted, req: Requirements, tables=(), report=None, persona=_PERSONA,
              similarity=_no_similarity):
    inv = _inv([("leave.md", "md", 4000)], 12)
    llm = scripted([json.dumps({"tools": []}), persona, persona])
    return generate_agent_config(req, inv, default_registry(tables=list(tables)), list(tables),
                                 llm, report=report, run_id="r1", similarity=similarity)


def test_generated_config_is_complete_and_valid(scripted) -> None:
    req = _req(HR_BRIEF, ["annual leave", "sick leave"], refuse=["salary details"],
               refuse_reasons={"salary details": "Not covered by the provided documents."})
    res = _generate(scripted, req)
    cfg = res.config
    assert res.validation.ok and res.persona_source == "llm"
    for heading in REQUIRED_SECTIONS:
        assert heading in cfg.system_prompt
    assert "salary details (the documents do not cover this topic)" in cfg.system_prompt
    assert "similarity" not in cfg.system_prompt  # no guard diagnostics leak into the prompt
    assert "You have no tools" in cfg.system_prompt and cfg.tools == []
    assert find_placeholders(cfg.system_prompt) == []
    assert cfg.name == "Leave Policy Helper" and cfg.refusal_policy.min_top_score == 0.30
    again = AgentConfig.model_validate_json(cfg.model_dump_json())
    assert again == cfg


def test_persona_mentioning_refused_topic_falls_back(scripted) -> None:
    bad = json.dumps({"agent_name": "Pay Helper", "description": "Explains salary details.",
                      "role": "You are an assistant who explains salary details to employees.",
                      "topic_guidance": ""})
    req = _req(HR_BRIEF, ["annual leave"], refuse=["salary details"])
    res = _generate(scripted, req, persona=bad)
    assert res.persona_source == "fallback" and res.config.name == "Document Assistant"
    assert any("mentioned must-refuse" in w for w in res.warnings)
    assert res.validation.ok


def test_persona_prompt_never_sees_refused_phrases(scripted) -> None:
    from forgeai.generator.system_prompt import strip_phrases

    assert strip_phrases("Answer leave questions and staff salaries, plus payroll.",
                         ["staff salaries", "payroll"]) == "Answer leave questions and, plus."
    req = _req("Explain annual leave and staff salaries to employees.", ["annual leave"],
               refuse=["staff salaries"])
    llm = scripted([_PERSONA])
    write_persona(llm, req)
    assert "staff salaries" not in llm.requests[0][-1]["content"].split("must refuse:")[0]


@pytest.mark.parametrize("text, found", [
    ("Answer about {{topic}} only.", True),
    ("You serve {audience}.", True),
    ("Fill in [INSERT POLICY NAME] here.", True),
    ("TODO: write the rules", True),
    ('Reply as {\n  "answer": "x",\n  "sources": []\n}', False),
    ('Use {"tool": "calculator", "args": {}} to call it.', False),
    ("Cite like [source: <document name>].", False),
])
def test_placeholder_detection(text: str, found: bool) -> None:
    assert bool(find_placeholders(text)) is found


def test_validator_catches_inconsistencies(scripted) -> None:
    req = _req(HR_BRIEF, ["annual leave"], refuse=["salary details"])
    cfg = _generate(scripted, req).config
    reg = default_registry()

    def errors(**update) -> str:
        return " | ".join(validate_agent_config(cfg.model_copy(update=update), reg, req).errors)

    assert "unknown tool" in errors(tools=["web_search"])
    assert "do not match attached decisions" in errors(tools=["calculator"])
    assert "leftover double-brace" in errors(system_prompt=cfg.system_prompt + "\n{{topic}}")
    assert "does not name must-refuse topic" in errors(
        system_prompt=cfg.system_prompt.replace("salary details", "pay"))
    assert "exceeds refusal_policy.min_top_score" in errors(
        retrieval=cfg.retrieval.model_copy(update={"similarity_threshold": 0.9}))
    assert "lacks section '## Output format'" in errors(
        system_prompt=cfg.system_prompt.replace("## Output format", "## Format"))
    assert "misses must-refuse topic" in errors(
        refusal_policy=cfg.refusal_policy.model_copy(update={"refuse_topics": []}))


def test_csv_lookup_requires_tables(scripted) -> None:
    req = _req("Answer buyers' questions about spare part prices.", ["spare part prices"])
    cfg = _generate(scripted, req, tables=[PRICES]).config
    assert cfg.tools == ["csv_lookup", "calculator"]
    assert "- csv_lookup:" in cfg.system_prompt and "- calculator:" in cfg.system_prompt
    bad = cfg.model_copy(update={"knowledge": cfg.knowledge.model_copy(update={"csv_tables": []})})
    assert "csv_tables is empty" in " ".join(
        validate_agent_config(bad, default_registry(tables=[PRICES])).errors)


def test_generation_error_on_invalid_config(scripted, monkeypatch) -> None:
    monkeypatch.setattr("forgeai.generator.generator.assemble_system_prompt",
                        lambda *a, **k: "## Role\nYou are {{name}}, a helper for everyone here.")
    with pytest.raises(GenerationError) as info:
        _generate(scripted, _req(HR_BRIEF, ["annual leave"]))
    assert not info.value.report.ok


# --- schema ------------------------------------------------------------------------------

def test_agent_answer_contract() -> None:
    oc = OutputContract(max_answer_words=20)
    ok = oc.validate_answer({"answer": "Ten days.", "sources": ["leave.md"], "confidence": "high",
                             "refused": False, "refusal_reason": None})
    assert ok.sources == ["leave.md"]
    for bad in [
        {"answer": "x", "sources": [], "confidence": "high", "refused": False},       # no source
        {"answer": "x", "sources": ["a"], "confidence": "sure", "refused": False},    # bad level
        {"answer": "no", "sources": [], "confidence": "low", "refused": True},        # no reason
        {"answer": "x " * 30, "sources": ["a"], "confidence": "low", "refused": False},  # too long
        {"answer": "x", "sources": ["a"], "confidence": "low", "refused": False, "code": "1"},
    ]:
        with pytest.raises((ValidationError, ValueError)):
            oc.validate_answer(bad)
    refused = AgentAnswer(answer="I can't answer that.", confidence="low", refused=True,
                          refusal_reason="not in documents")
    assert oc.validate_answer(refused.model_dump()).refused


def test_agent_config_rejects_code_fields() -> None:
    with pytest.raises(ValidationError):
        AgentConfig(name="x", system_prompt="You answer from context only, always.",
                    python="import os")


# --- pipeline ---------------------------------------------------------------------------

def test_run_generate_writes_artifacts(scripted, tmp_path: Path) -> None:
    run = tmp_path / "run-gen"
    run.mkdir()
    req = _req("Answer questions about the station: water recycling, instrument stock and what "
               "instruments cost.", ["water recycling", "instrument stock and costs"],
               refuse=["staff salaries"],
               refuse_reasons={"staff salaries": "Not covered by the provided documents."})
    (run / "requirements.json").write_text(req.model_dump_json(), encoding="utf-8")
    from forgeai.docproc.inventory import build_inventory
    (run / "inventory.json").write_text(build_inventory(FIXTURES).model_dump_json(), "utf-8")
    llm = scripted([json.dumps({"tools": [{"name": "weather", "reason": "station"}]}), _PERSONA])
    out = run_generate(run, llm=llm, index=False, db_path=tmp_path / "t.sqlite3")
    cfg = AgentConfig.model_validate_json((run / "agent_config.json").read_text("utf-8"))
    assert cfg.tools == ["csv_lookup", "calculator"]  # weather vetoed, CSV + costs -> both
    assert cfg.knowledge.csv_tables == ["instruments.csv"]
    md = (run / "agent_config.md").read_text("utf-8")
    assert "Config validation: PASSED" in md and "rejected because" in md
    log = json.loads((run / "generation_log.json").read_text("utf-8"))
    assert log["ok"] and log["llm_tool_proposal"][0]["name"] == "weather"
    assert out.indexed_chunks is None


def test_run_generate_missing_inputs(tmp_path: Path, scripted) -> None:
    with pytest.raises(FileNotFoundError):
        run_generate(tmp_path, llm=scripted([]), index=False, db_path=tmp_path / "t.sqlite3")


# --- refuse/answer topic conflicts ------------------------------------------------------

from forgeai.generator.conflicts import detect_conflicts, split_refuse_topics  # noqa: E402
from forgeai.generator.system_prompt import PRECEDENCE_RULE  # noqa: E402
from forgeai.schemas.agent_config import RefusalPolicy  # noqa: E402
from forgeai.schemas.requirements import GroundabilityFlag  # noqa: E402

COSTS = "instruments in stock and their costs"


def _station_req(**kw) -> Requirements:
    """Supported 'costs' topic + broad assumed 'financial matters' + guard-moved 'staff salaries'."""
    base = dict(
        must_refuse=["financial matters", "staff salaries"],
        refuse_reasons={"staff salaries": "Not covered by the provided documents (max 0.10)."},
        groundability_flags=[GroundabilityFlag(topic="staff salaries", status=S.UNSUPPORTED)],
    )
    base.update(kw)
    return _req("Answer staff questions about water recycling and what instruments cost.",
                ["water recycling", COSTS], refuse=base.pop("must_refuse"), **base)


def _fake_similarity(pairs: dict[tuple[str, str], float]):
    def sim(a: list[str], b: list[str]) -> list[list[float]]:
        return [[pairs.get((x, y), 0.05) for y in b] for x in a]
    return sim


def test_split_refuse_topics_absolute_vs_policy() -> None:
    absolute, policy = split_refuse_topics(_station_req())
    assert absolute == ["staff salaries"] and policy == ["financial matters"]


def test_broad_refuse_topic_cannot_override_supported_answer_topic(scripted) -> None:
    sim = _fake_similarity({("financial matters", COSTS): 0.31})
    res = _generate(scripted, _station_req(), similarity=sim)
    cfg, rp = res.config, res.config.refusal_policy
    assert res.validation.ok, res.validation.errors
    assert COSTS in cfg.answer_topics                       # still answered
    assert rp.refuse_topic_exceptions == {"financial matters": [COSTS]}
    assert rp.absolute_refuse_topics == ["staff salaries"]  # still refused, no exception
    assert "staff salaries" not in rp.refuse_topic_exceptions
    prompt = cfg.system_prompt
    assert f"financial matters (outside this assistant's scope; EXCEPT questions about {COSTS}" \
        in prompt
    assert PRECEDENCE_RULE in prompt
    assert "NO exceptions" in prompt and "  - staff salaries (the documents do not cover" in prompt
    (c,) = cfg.design_notes.topic_conflicts
    assert (c.refuse_topic, c.answer_topic, c.method, c.score) == (
        "financial matters", COSTS, "semantic", 0.31)
    assert any("takes precedence" in w for w in res.warnings)


def test_precedence_rule_present_even_when_overlap_is_not_detected(scripted) -> None:
    res = _generate(scripted, _station_req())  # similarity says nothing overlaps
    rp = res.config.refusal_policy
    assert rp.refuse_topic_exceptions == {} and rp.answer_topics_take_precedence
    assert PRECEDENCE_RULE in res.config.system_prompt and res.validation.ok


def test_unsupported_topic_stays_refused_even_if_it_overlaps_an_answer_topic(scripted) -> None:
    req = _req("Help staff find colleagues and explain staff salaries.",
               ["staff contact directory"], refuse=["staff salaries"],
               refuse_reasons={"staff salaries": "Not covered by the provided documents."},
               groundability_flags=[GroundabilityFlag(topic="staff salaries",
                                                      status=S.UNSUPPORTED)])
    sim = _fake_similarity({("staff salaries", "staff contact directory"): 0.9})
    res = _generate(scripted, req, similarity=sim)
    rp = res.config.refusal_policy
    assert rp.absolute_refuse_topics == ["staff salaries"]
    assert rp.refuse_topic_exceptions == {} and res.config.design_notes.topic_conflicts == []
    assert PRECEDENCE_RULE not in res.config.system_prompt  # no policy topics -> no precedence
    assert "NO exceptions" in res.config.system_prompt and res.validation.ok


def test_shared_terms_detected_without_embeddings_and_similarity_failure_is_safe() -> None:
    def broken(a, b):
        raise RuntimeError("model unavailable")

    conflicts, warnings = detect_conflicts(["pricing disputes", "legal matters"],
                                           ["spare part prices", "valve maintenance"], broken)
    assert [(c.refuse_topic, c.answer_topic, c.method) for c in conflicts] == [
        ("pricing disputes", "spare part prices", "shared_terms")]
    assert "shared-term detection only" in warnings[0]
    assert detect_conflicts([], ["x"]) == ([], [])


def test_schema_and_validator_guard_the_precedence_rules(scripted) -> None:
    with pytest.raises(ValidationError):  # absolute topics can never be carved out
        RefusalPolicy(refuse_topics=["staff salaries"], absolute_refuse_topics=["staff salaries"],
                      refuse_topic_exceptions={"staff salaries": ["payroll help"]})
    req = _station_req()
    sim = _fake_similarity({("financial matters", COSTS): 0.31})
    cfg = _generate(scripted, req, similarity=sim).config
    reg = default_registry()

    def errors(**update) -> str:
        rp = cfg.refusal_policy.model_copy(update=update)
        return " | ".join(validate_agent_config(cfg.model_copy(update={"refusal_policy": rp}),
                                                reg, req).errors)

    assert "carves out non-answer topic" in errors(
        refuse_topic_exceptions={"financial matters": ["investment advice"]})
    assert "are not absolute refusals" in errors(absolute_refuse_topics=[])
    stripped = cfg.model_copy(update={"system_prompt": cfg.system_prompt.replace(
        PRECEDENCE_RULE, "")})
    assert "lacks the answer-topic precedence rule" in " ".join(
        validate_agent_config(stripped, reg, req).errors)


# --- weather needs live-data wording (ferry sample: "weather cancellation rules") -------------

@pytest.mark.parametrize("brief, attached", [
    ("New crew ask about safety drills, weather cancellation rules and maintenance.", False),
    ("Explain the bad-weather refund policy and storm procedures.", False),
    ("Tell staff whether today's weather allows outdoor work.", True),
    ("Give passengers the forecast for tomorrow's crossing.", True),
    ("Help field crews plan work around rain and wind speed this week.", True),
])
def test_weather_requires_live_data_wording(brief: str, attached: bool) -> None:
    sel = decide_tools(_req(brief, ["procedures"]), default_registry(), [],
                       proposal=_proposal("weather"))
    d = next(x for x in sel.decisions if x.tool == "weather")
    assert d.attached is attached
    if not attached and "weather" in brief.lower():
        assert "documented content" in d.reason
