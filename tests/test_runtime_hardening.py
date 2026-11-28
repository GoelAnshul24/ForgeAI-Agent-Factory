"""v2 runtime hardening: table prefetch, soft refusals, question-support check (mocked LLM)."""

from __future__ import annotations

import json
from pathlib import Path

from forgeai.docproc.models import Chunk, RetrievedChunk, TableData
from forgeai.optimizer.fixes import QUESTION_SUPPORT_MIN, FixContext, operators_for
from forgeai.runtime import Agent
from forgeai.runtime.agent import is_soft_refusal, question_coverage
from forgeai.runtime.table_prefetch import plan_csv_lookups
from forgeai.schemas.agent_config import AgentConfig
from forgeai.schemas.optimization import FailureCategory

AGENTS = Path(__file__).parent / "fixtures" / "agents"
STATION = AGENTS / "station_agent.json"
LIBRARY = AGENTS / "library_agent.json"

PARTS = TableData(source="parts.csv", columns=["part_number", "description", "supplier", "price"],
                  rows=[{"part_number": "PMP-3196", "description": "gear pump DN150",
                         "supplier": "Nordhavn", "price": "1817.02"},
                        {"part_number": "PMP-1001", "description": "water pump impeller Yanmar 6EY18",
                         "supplier": "Nordhavn", "price": "95.10"},
                        {"part_number": "PMP-1002", "description": "water pump impeller Cummins KTA19",
                         "supplier": "Nordhavn", "price": "99.00"},
                        {"part_number": "VLV-2000", "description": "ball valve DN50",
                         "supplier": "Nordhavn", "price": "40.00"},
                        {"part_number": "VLV-2001", "description": "ball valve DN80",
                         "supplier": "Nordhavn", "price": "52.00"}])


def _hits(*hits: tuple[str, float, str]):
    def retr(query: str, k: int) -> list[RetrievedChunk]:
        return [RetrievedChunk(chunk=Chunk(chunk_id=f"c{i}", text=t, source=s, file_type="md",
                                           char_start=0, char_end=len(t)), score=sc)
                for i, (s, sc, t) in enumerate(hits[:k])]
    return retr


def _reply(text: str, sources=("station_handbook.md",), refused=False, reason=None) -> str:
    return json.dumps({"answer": text, "sources": list(sources), "confidence": "high",
                       "refused": refused, "refusal_reason": reason})


# --- table prefetch planning --------------------------------------------------------

def test_identifier_in_question_is_looked_up_exactly() -> None:
    plans = plan_csv_lookups("Why can't I order part number PMP-3196?", [PARTS])
    assert plans[0] == {"table": "parts.csv", "key_column": "part_number",
                        "key_value": "PMP-3196", "match": "exact"}


def test_leading_words_of_a_row_value_are_enough() -> None:
    vals = [p["key_value"] for p in plan_csv_lookups("What's the price of the water pump?", [PARTS])]
    assert set(vals) == {"water pump impeller Yanmar 6EY18", "water pump impeller Cummins KTA19"}


def test_grouping_values_and_numeric_columns_are_not_keys() -> None:
    # 'Nordhavn' repeats on every row (a grouping); prices are numeric
    assert plan_csv_lookups("What are Nordhavn's payment terms?", [PARTS]) == []
    assert plan_csv_lookups("Which part costs 40.00?", [PARTS]) == []
    assert plan_csv_lookups("Tell me about valves in general", [PARTS]) == []
    assert plan_csv_lookups("", [PARTS]) == [] and plan_csv_lookups("PMP-3196", []) == []


# --- soft refusals & coverage --------------------------------------------------------

def test_soft_refusal_detection_only_for_answers_that_say_nothing() -> None:
    assert is_soft_refusal("The provided contexts do not contain any information about training.")
    assert is_soft_refusal("I do not have information on that. Please contact HR.")
    assert not is_soft_refusal("The documents do not specify the colour. The warranty is 12 months.")
    assert not is_soft_refusal("The travel policy does not cover first-class rail.")
    assert not is_soft_refusal("No, receipts are not required for items below 25 EUR.")
    assert not is_soft_refusal("")
    # a sentence that only describes the documents is still a non-answer ...
    assert is_soft_refusal("The legal requirements are not directly covered in the provided "
                           "documents. The documents focus on supplier terms and conditions.")
    # ... unless it carries facts
    assert not is_soft_refusal("This is not covered in the documents. The documents mention "
                               "a 12-month warranty.")


def test_question_coverage_counts_content_words_in_context() -> None:
    assert question_coverage("When is the water tested?", ["The water is tested every morning."]) == 1.0
    assert question_coverage("How do I negotiate maritime contracts?", ["Water is tested."]) == 0.0


# --- runtime behaviour ----------------------------------------------------------------

def test_runtime_prefetches_rows_and_cites_the_tool(scripted) -> None:
    reply = _reply("The water salinity probe costs 410 EUR and 1 is in stock.",
                   sources=("tool:csv_lookup",))
    agent = Agent.from_config(STATION, llm=scripted([reply]),
                              retriever=_hits(("station_handbook.md", 0.2, "Water recycling ...")))
    r = agent.answer("How much does the water salinity probe cost?")
    pre = [t for t in r.trace.tool_calls if t.prefetched]
    assert pre and pre[0].ok and pre[0].args["key_value"] == "Water salinity probe"
    prompt = agent.llm.requests[0][-1]["content"]
    assert "[T1] source: tool:csv_lookup" in prompt and "410" in prompt
    # low retrieval (0.2 < min_top_score) did NOT refuse: the prefetched rows answer it
    assert not r.refused and r.sources == ["tool:csv_lookup"] and r.citations_verified


def test_no_prefetch_without_csv_lookup_attached(scripted) -> None:
    agent = Agent.from_config(LIBRARY, llm=scripted([_reply("Books: 21 days.", ("loans.md",))]),
                              retriever=_hits(("loans.md", 0.6, "Books may be borrowed for 21 days.")))
    r = agent.answer("How long can I borrow books?")
    assert r.trace.tool_calls == [] and not r.refused


def test_soft_refusal_becomes_a_structured_refusal(scripted) -> None:
    reply = _reply("The provided documents do not contain any information about that.")
    agent = Agent.from_config(STATION, llm=scripted([reply]),
                              retriever=_hits(("station_handbook.md", 0.6, "Quiet hours ...")))
    r = agent.answer("What is the canteen menu on Fridays?")
    assert r.refused and r.refusal_kind == "soft_refusal" and r.sources == []
    assert "do not contain" in r.refusal_reason


def test_question_support_check_is_off_by_default_and_refuses_when_on(scripted) -> None:
    ctx = ("station_handbook.md", 0.6, "Quiet hours run from 22:00 to 06:00.")
    q = "How do I negotiate maritime supplier contracts?"
    off = Agent.from_config(STATION, llm=scripted([_reply("Quiet hours ...")]), retriever=_hits(ctx))
    assert not off.answer(q).refused                      # default 0.0: unchanged behaviour
    cfg = AgentConfig.model_validate_json(STATION.read_text("utf-8"))
    cfg = cfg.model_copy(update={"refusal_policy": cfg.refusal_policy.model_copy(
        update={"min_question_coverage": 0.34})})
    on = Agent(cfg, config_path=STATION, llm=scripted([]), retriever=_hits(ctx))
    r = on.answer(q)
    assert r.refused and r.refusal_kind == "low_question_support"
    assert r.trace.question_coverage == 0.0 and on.llm.requests == []


def test_question_support_operator_is_tried_first_for_missed_refusals() -> None:
    ops = operators_for(FailureCategory.WRONG_REFUSAL, "missed_refusal")
    assert [o.name for o in ops][:2] == ["question_support", "strict_refusal"]
    cfg = AgentConfig.model_validate_json(STATION.read_text("utf-8"))
    patched, why = ops[0].apply(cfg, FixContext.__new__(FixContext))
    assert patched.refusal_policy.min_question_coverage == QUESTION_SUPPORT_MIN and "question" in why
    assert ops[0].apply(patched, FixContext.__new__(FixContext)) is None   # idempotent


def test_one_shared_word_does_not_count_as_subject_coverage() -> None:
    from forgeai.intake.interviewer import uncovered_subjects
    from forgeai.schemas.requirements import Requirements

    req = Requirements(scope="HR policy questions", audience="shore staff", tone="friendly",
                       must_answer_topics=["annual leave", "sick pay", "harassment reporting"],
                       must_refuse_topics=["medical advice"])
    got = uncovered_subjects(["annual salary review timetable", "sick pay",
                              "harassment reporting procedure", "shore staff"], req)
    assert got == ["annual salary review timetable"]


def test_portable_path_strips_machine_prefix(tmp_path, monkeypatch) -> None:
    from forgeai.paths import portable_path

    (tmp_path / "demos" / "hr").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    assert portable_path(tmp_path / "demos" / "hr") == "demos/hr"
    assert portable_path("demos/hr") == "demos/hr"
    outside = tmp_path.parent / "elsewhere"
    assert portable_path(outside) == str(outside)            # outside the cwd: unchanged
