"""Intake interviewer + groundability guard with a scripted LLM and a fake retriever."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from forgeai import db
from forgeai.docproc.models import Chunk, RetrievedChunk
from forgeai.intake.groundability import check_groundability, deterministic_verdict
from forgeai.intake.interviewer import (
    FALLBACK_ANSWER,
    IntakeError,
    ProposedQuestion,
    cap_questions,
    collect_answers,
    generate_questions,
    load_answers_file,
    run_interview,
)
from forgeai.intake.pipeline import run_intake
from forgeai.schemas.groundability import GroundabilityThresholds, most_conservative
from forgeai.schemas.requirements import GroundabilityStatus as S
from forgeai.schemas.requirements import Requirements

FIXTURES = Path(__file__).parent / "fixtures" / "docs"
BRIEF = "An assistant that answers visitor questions about the station, including staff salaries."
INVENTORY = "Folder: x\n- station_handbook.md [md]\n- visitor_guide.md [md]"


def _questions(n: int) -> str:
    return json.dumps({"questions": [
        {"question": f"Question number {i} about scope?", "purpose": "scope", "why": "w"}
        for i in range(1, n + 1)]})


def _auto(n: int) -> str:
    return json.dumps({"answers": [
        {"index": i, "answer": f"default {i}", "rationale": f"because {i}"}
        for i in range(1, n + 1)]})


_DRAFT = json.dumps({
    "scope": "Answer visitor questions about the research station.",
    "audience": "station visitors",
    "tone": "friendly and concise",
    "must_answer_topics": ["water recycling", "visitor registration", "staff salaries"],
    "must_refuse_topics": ["medical advice"],
    "assumptions": ["Visitors read English."],
})


def _ok(verdict: str = "supported", quote: str = "text about") -> str:
    """Scripted LLM check; the default quote occurs in every FakeRetriever chunk."""
    return json.dumps({"quote": quote, "example_question": "q?", "verdict": verdict,
                       "reason": "the excerpts say so"})


class FakeRetriever:
    """Returns hits with preset scores per topic (unknown topics -> weak hits)."""

    def __init__(self, scores: dict[str, list[float]]) -> None:
        self.scores = scores
        self.queries: list[str] = []

    def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
        self.queries.append(query)
        out = []
        for i, s in enumerate(self.scores.get(query, [0.12, 0.08])[:k]):
            c = Chunk(chunk_id=f"{query}-{i}", text=f"text about {query} {i}", source="doc.md",
                      file_type="md", char_start=0, char_end=10)
            out.append(RetrievedChunk(chunk=c, score=s))
        return out


GOOD = {"water recycling": [0.71, 0.52, 0.2], "visitor registration": [0.61, 0.4]}


# --- question cap ----------------------------------------------------------------

def test_question_cap_never_exceeds_five(scripted) -> None:
    llm = scripted([_questions(8)])
    kept, dropped = generate_questions(llm, BRIEF, INVENTORY)
    assert len(kept) == 5 and len(dropped) == 3
    assert kept[0].question == "Question number 1 about scope?"  # priority order kept


def test_cap_dedupes_and_normalises_purpose() -> None:
    qs = [ProposedQuestion(question="Who is the audience?", purpose="Audience"),
          ProposedQuestion(question="who is the AUDIENCE", purpose="x"),
          ProposedQuestion(question="What tone should it use?", purpose="weird-thing")]
    kept, dropped = cap_questions(qs, limit=10)  # limit is clamped to 5
    assert [q.purpose for q in kept] == ["audience", "other"] and len(dropped) == 1


def test_run_interview_caps_at_five_end_to_end(scripted) -> None:
    llm = scripted([_questions(8), _auto(5), _DRAFT])
    res = run_interview(llm, BRIEF, INVENTORY, mode="auto")
    assert len(res.qa) == 5 and len(res.requirements.clarifying_qa) == 5
    assert any("dropped" in w for w in res.warnings)


# --- answer modes -------------------------------------------------------------------

def test_auto_mode_records_assumptions_and_never_reads_stdin(scripted, monkeypatch) -> None:
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("auto mode read stdin"))
    llm = scripted([_questions(2), _auto(2), _DRAFT])
    res = run_interview(llm, BRIEF, INVENTORY, mode="auto")
    req = res.requirements
    assert [qa.source for qa in req.clarifying_qa] == ["auto", "auto"]
    assert req.clarifying_qa[0].answer == "default 1"
    assert any("Assumed answer to 'Question number 1" in a and "because 1" in a
               for a in req.assumptions)
    assert "Visitors read English." in req.assumptions
    assert req.brief == BRIEF and req.scope.startswith("Answer visitor")


def test_auto_mode_survives_total_llm_failure(scripted) -> None:
    llm = scripted(["garbage"] * 9)  # questions, defaults (none needed), writer all fail
    res = run_interview(llm, BRIEF, INVENTORY, mode="auto", inventory_topics=["water"])
    assert res.qa == []
    assert res.requirements.must_answer_topics == ["water"]
    assert any("writer failed" in w for w in res.warnings)


def test_missing_auto_defaults_fall_back(scripted) -> None:
    llm = scripted([_questions(3), json.dumps({"answers": [{"index": 2, "answer": "two"}]}),
                    _DRAFT])
    res = run_interview(llm, BRIEF, INVENTORY, mode="auto")
    assert [qa.answer for qa in res.qa] == [FALLBACK_ANSWER, "two", FALLBACK_ANSWER]


def test_answers_file_list_and_dict(tmp_path: Path) -> None:
    qs = [ProposedQuestion(question=f"Question {i}?") for i in (1, 2, 3)]
    f = tmp_path / "a.json"
    f.write_text(json.dumps(["one", "", "three"]), encoding="utf-8")
    assert load_answers_file(f, qs) == {1: "one", 3: "three"}
    f.write_text(json.dumps({"answers": {"2": "two", "Question 3?": "three", "9": "x"}}),
                 encoding="utf-8")
    assert load_answers_file(f, qs) == {2: "two", 3: "three"}
    f.write_text("not json", encoding="utf-8")
    with pytest.raises(IntakeError):
        load_answers_file(f, qs)


def test_answers_file_mode_fills_gaps_with_defaults(tmp_path: Path) -> None:
    qs = [ProposedQuestion(question="Who uses it?"), ProposedQuestion(question="What tone?")]
    f = tmp_path / "a.json"
    f.write_text(json.dumps({"1": "engineers"}), encoding="utf-8")
    calls = []
    qa = collect_answers(qs, "answers_file", lambda: calls.append(1) or {2: ("formal", "r")},
                         answers_file=f)
    assert [(x.answer, x.source) for x in qa] == [("engineers", "answers_file"), ("formal", "auto")]
    assert calls == [1]


def test_interactive_mode_uses_ask_and_defaults_for_blank() -> None:
    qs = [ProposedQuestion(question="Who uses it?"), ProposedQuestion(question="What tone?")]
    replies = iter(["field engineers", ""])
    qa = collect_answers(qs, "interactive", lambda: {1: ("x", ""), 2: ("neutral", "")},
                         ask=lambda _: next(replies))
    assert [(x.answer, x.source) for x in qa] == [("field engineers", "user"), ("neutral", "auto")]


def test_defaults_not_generated_when_all_answered() -> None:
    qs = [ProposedQuestion(question="Who uses it?")]
    qa = collect_answers(qs, "interactive", lambda: pytest.fail("defaults called"),
                         ask=lambda _: "everyone")
    assert qa[0].answer == "everyone"


def test_column_name_topics_dropped(scripted) -> None:
    draft = json.loads(_DRAFT)
    draft["must_answer_topics"] += ["unit cost eur", "In_Stock"]
    llm = scripted([_questions(0), json.dumps(draft)])
    res = run_interview(llm, BRIEF, INVENTORY, mode="auto",
                        column_names=["item_id", "unit_cost_eur", "in_stock"])
    assert "unit cost eur" not in res.requirements.must_answer_topics
    assert "In_Stock" not in res.requirements.must_answer_topics
    assert "water recycling" in res.requirements.must_answer_topics
    assert any("CSV column names" in w for w in res.warnings)


def test_empty_brief_rejected(scripted) -> None:
    with pytest.raises(IntakeError):
        run_interview(scripted([]), "   ", INVENTORY)


# --- groundability -------------------------------------------------------------------

def _req(topics: list[str]) -> Requirements:
    return Requirements(scope="Answer visitor questions.", audience="visitors", tone="concise",
                        must_answer_topics=topics, must_refuse_topics=["medical advice"])


TOPICS = ["water recycling", "visitor registration", "staff salaries"]


def test_unsupported_topic_flagged_and_moved_supported_not_flagged(scripted) -> None:
    llm = scripted([_ok(), _ok()])  # only the two retrievable topics reach the LLM
    req, rep = check_groundability(_req(TOPICS), FakeRetriever(GOOD), llm)
    assert {t.topic: t.verdict for t in rep.topics} == {
        "water recycling": S.SUPPORTED, "visitor registration": S.SUPPORTED,
        "staff salaries": S.UNSUPPORTED}
    assert req.must_answer_topics == ["water recycling", "visitor registration"]
    assert "staff salaries" in req.must_refuse_topics
    assert "Not covered by the provided documents" in req.refuse_reasons["staff salaries"]
    assert [f.topic for f in req.groundability_flags] == ["staff salaries"]
    assert req.unsupported_topics() == ["staff salaries"]
    assert rep.warnings and "staff salaries" in rep.warnings[0]
    assert len(llm.requests) == 2 and not rep.blocked


def test_llm_can_downgrade_but_never_upgrade(scripted) -> None:
    scores = {"water recycling": [0.71, 0.5], "visitor registration": [0.35]}
    llm = scripted([_ok("unsupported"), _ok("supported")])
    req, rep = check_groundability(_req(["water recycling", "visitor registration"]),
                                   FakeRetriever(scores), llm)
    v = {t.topic: t for t in rep.topics}
    assert v["water recycling"].verdict == S.UNSUPPORTED and v["water recycling"].disagreement
    assert v["visitor registration"].verdict == S.PARTIAL  # LLM said supported, retrieval partial
    assert [f.status for f in req.groundability_flags] == [S.UNSUPPORTED, S.PARTIAL]
    assert req.must_answer_topics == ["visitor registration"]


def test_llm_failure_falls_back_to_deterministic(scripted) -> None:
    llm = scripted(["nonsense"] * 3)
    _, rep = check_groundability(_req(["water recycling"]), FakeRetriever(GOOD), llm)
    assert rep.topics[0].verdict == S.SUPPORTED and "LLM check failed" in rep.topics[0].llm_reason


@pytest.mark.parametrize("policy", ["warn", "block"])
def test_warn_and_block_policies(scripted, policy: str) -> None:
    llm = scripted([_ok(), _ok()])
    req, rep = check_groundability(_req(TOPICS), FakeRetriever(GOOD), llm, policy=policy)
    assert "staff salaries" in req.must_answer_topics  # not moved
    assert req.unsupported_topics() == ["staff salaries"]  # but still flagged
    assert rep.blocked is (policy == "block")


def test_all_unsupported_leaves_empty_answers_with_warning(scripted) -> None:
    req, rep = check_groundability(_req(["staff salaries"]), FakeRetriever({}), scripted([]))
    assert req.must_answer_topics == [] and "nothing to answer" in rep.warnings[-1]


def test_lexical_coverage_and_stemming() -> None:
    from forgeai.intake.groundability import lexical_coverage, light_stem

    assert light_stem("recycling") == light_stem("recycled") == "recycl"
    assert light_stem("salaries") == light_stem("salary")
    assert light_stem("costs") == light_stem("cost")
    ev = ["Guided walks are cancelled when wind speed exceeds 60 km/h. Excursions leave at 10:00."]
    assert lexical_coverage("excursion rules", ev) == (1.0, [])  # 'rules' is a filler word
    assert lexical_coverage("excursion ticket prices", ev) == (0.333, ["ticket", "prices"])
    assert lexical_coverage("rules and policies", ev) == (1.0, [])


def test_high_similarity_but_missing_key_terms_is_unsupported(scripted) -> None:
    class SameChunk(FakeRetriever):  # every topic retrieves the same excursion chunk
        def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
            c = Chunk(chunk_id="x", text="Excursions leave at 10:00 on Tuesdays.", source="g.md",
                      file_type="md", char_start=0, char_end=10)
            return [RetrievedChunk(chunk=c, score=0.6)]

    llm = scripted([_ok(quote="Excursions leave at 10:00 on Tuesdays")])  # only 1st topic asks
    req, rep = check_groundability(_req(["excursion schedule", "excursion ticket prices"]),
                                   SameChunk({}), llm)
    v = {t.topic: t for t in rep.topics}
    # 'schedule' absent -> coverage 0.5 -> partial at best, whatever the LLM says
    assert v["excursion schedule"].verdict == S.PARTIAL
    assert v["excursion schedule"].lexical_coverage == 0.5
    assert v["excursion ticket prices"].verdict == S.UNSUPPORTED
    assert v["excursion ticket prices"].missing_terms == ["ticket", "prices"]
    assert "key topic terms absent" in v["excursion ticket prices"].llm_reason
    assert "excursion ticket prices" in req.must_refuse_topics


def test_quote_verification_downgrades_invented_support(scripted) -> None:
    from forgeai.intake.groundability import quote_in_evidence
    from forgeai.schemas.groundability import EvidenceSnippet

    snip = [EvidenceSnippet(source="d", score=0.6, text="Tank B stores recycled water daily.")]
    assert quote_in_evidence("tank b stores recycled water", snip)
    assert not quote_in_evidence("Tank C is cleaned weekly by robots.", snip)
    invented = json.dumps({"quote": "Recycled water is sold to neighbours at 2 EUR.",
                           "verdict": "supported", "reason": "x"})
    _, rep = check_groundability(_req(["water recycling"]), FakeRetriever(GOOD),
                                 scripted([invented]))
    t = rep.topics[0]
    assert t.llm_verdict == S.PARTIAL and t.verdict == S.PARTIAL
    assert "quote not found" in t.llm_reason


def test_deterministic_thresholds() -> None:
    th = GroundabilityThresholds(supported_min_score=0.45, partial_min_score=0.3,
                                 min_supporting_chunks=2)
    r = FakeRetriever({"a": [0.5, 0.31], "b": [0.5, 0.1], "c": [0.29]})
    assert deterministic_verdict(r("a", 5), th)[0] == S.SUPPORTED
    assert deterministic_verdict(r("b", 5), th)[0] == S.PARTIAL  # only one supporting chunk
    assert deterministic_verdict(r("c", 5), th)[0] == S.UNSUPPORTED
    assert deterministic_verdict([], th) == (S.UNSUPPORTED, 0.0, 0)
    assert most_conservative(S.SUPPORTED, None, S.PARTIAL) == S.PARTIAL


# --- pipeline ------------------------------------------------------------------------

def test_run_intake_writes_artifacts(scripted, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("read stdin"))
    llm = scripted([_questions(2), _auto(2), _DRAFT, _ok(), _ok()])
    out = run_intake(BRIEF, FIXTURES, mode="auto", llm=llm, retriever=FakeRetriever(GOOD),
                     summarize_docs=False, runs_dir=tmp_path / "runs",
                     db_path=tmp_path / "t.sqlite3", run_id="test-run")
    assert out.run_dir == tmp_path / "runs" / "test-run"
    for name in ("brief.txt", "inventory.json", "inventory.md", "clarifying_questions.json",
                 "requirements.json", "requirements.md", "groundability_report.json",
                 "groundability_report.md", "intake_log.json"):
        assert (out.run_dir / name).is_file(), name
    saved = Requirements.model_validate_json((out.run_dir / "requirements.json").read_text("utf-8"))
    assert "staff salaries" in saved.must_refuse_topics
    md = (out.run_dir / "requirements.md").read_text("utf-8")
    assert "GROUNDABILITY WARNINGS" in md and "staff salaries" in md
    log: dict[str, Any] = json.loads((out.run_dir / "intake_log.json").read_text("utf-8"))
    assert log["verdicts"] == {"supported": 2, "partial": 0, "unsupported": 1}
    assert "intake_questions.v1" in log["prompts"]
    conn = db.connect(tmp_path / "t.sqlite3")
    assert db.get_run(conn, "test-run")["status"] == "intake_done"


def test_run_intake_marks_failed_on_empty_folder(scripted, tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    with pytest.raises(IntakeError):
        run_intake(BRIEF, tmp_path / "docs", llm=scripted([]), retriever=FakeRetriever({}),
                   summarize_docs=False, runs_dir=tmp_path / "runs",
                   db_path=tmp_path / "t.sqlite3", run_id="empty")
    assert db.get_run(db.connect(tmp_path / "t.sqlite3"), "empty")["status"] == "failed"


# --- ferry-sample fixes: assumed refusals of covered topics, dropped requested subjects ---------

def test_assumed_refusal_of_covered_topic_is_dropped(scripted) -> None:
    covered = {"liferaft and lifejacket handling": [0.72, 0.55]}

    class Covered(FakeRetriever):
        def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
            hits = super().__call__(query, k)
            if query in covered:  # evidence text contains the topic's words
                return [RetrievedChunk(chunk=h.chunk.model_copy(update={
                    "text": "Liferaft and lifejacket handling: each lifejacket is checked."}),
                    score=h.score) for h in hits]
            return hits

    req = _req(["water recycling"]).model_copy(update={
        "must_refuse_topics": ["liferaft and lifejacket handling", "medical advice",
                               "staff salaries"],
        "refuse_reasons": {"staff salaries": "not covered"}})
    new, rep = check_groundability(req, Covered({**GOOD, **covered}), scripted([_ok()]))
    assert "liferaft and lifejacket handling" not in new.must_refuse_topics
    assert new.must_refuse_topics == ["medical advice", "staff salaries"]
    assert rep.dropped_refusals == ["liferaft and lifejacket handling"]
    assert any("Dropped the assumed refusal" in a for a in new.assumptions)


def test_explicitly_requested_refusal_is_kept_even_if_covered(scripted) -> None:
    from forgeai.schemas.requirements import ClarifyingQA

    covered = {"fire-fighting equipment": [0.8, 0.6]}

    class Covered(FakeRetriever):
        def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
            hits = super().__call__(query, k)
            return [RetrievedChunk(chunk=h.chunk.model_copy(update={
                "text": "Fire-fighting equipment is inspected monthly."}), score=h.score)
                for h in hits] if query in covered else hits

    req = _req(["water recycling"]).model_copy(update={
        "must_refuse_topics": ["fire-fighting equipment"],
        "clarifying_qa": [ClarifyingQA(question="Anything to refuse?",
                                       answer="Do not answer questions about fire-fighting "
                                              "equipment.", source="user")]})
    new, rep = check_groundability(req, Covered({**GOOD, **covered}), scripted([_ok()]))
    assert new.must_refuse_topics == ["fire-fighting equipment"] and not rep.dropped_refusals


def test_dropped_requested_subject_is_restored(scripted) -> None:
    from forgeai.intake.interviewer import in_brief, restore_requested_subjects

    brief = ("Passengers ask about routes, luggage limits and travelling with pets, and new crew "
             "ask about safety drills.")
    req = Requirements(brief=brief, scope="Answer passengers and crew.", audience="passengers and crew",
                       tone="friendly", must_answer_topics=["routes", "luggage limits", "safety drills"])
    llm = scripted([json.dumps({"subjects": ["routes", "luggage limits", "travelling with pets",
                                             "safety drills", "passengers", "ferry discounts"]})])
    new, restored, warnings = restore_requested_subjects(llm, req)
    assert restored == ["travelling with pets"]  # audience skipped, invented phrase rejected
    assert "travelling with pets" in new.must_answer_topics and warnings
    assert not in_brief("ferry discounts", brief) and in_brief("Travelling with pets", brief)
    same, none, w = restore_requested_subjects(scripted(["garbage"] * 3), req)
    assert same == req and none == [] and "skipped" in w[0]


def test_partially_covered_assumed_refusal_is_dropped_but_unrelated_policy_kept(scripted) -> None:
    texts = {"cancellation thresholds": "Cancellation thresholds: sailings are cancelled above "
                                        "force 7."}

    class R(FakeRetriever):
        def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
            hits = super().__call__(query, k)
            if query in texts:
                return [RetrievedChunk(chunk=h.chunk.model_copy(update={"text": texts[query]}),
                                       score=h.score) for h in hits]
            return hits

    req = _req(["water recycling"]).model_copy(update={
        "must_refuse_topics": ["cancellation thresholds", "medical advice"]})
    new, rep = check_groundability(req, R({**GOOD, "cancellation thresholds": [0.40, 0.33]}),
                                   scripted([_ok()]))
    assert rep.dropped_refusals == ["cancellation thresholds"]  # partial (0.40) -> dropped
    assert new.must_refuse_topics == ["medical advice"]          # unsupported -> kept


def test_two_of_three_words_counts_as_supported_coverage() -> None:
    th = GroundabilityThresholds()
    r = FakeRetriever({"liferaft lifejacket handling": [0.61]})
    hits = r("liferaft lifejacket handling", 5)
    hits = [RetrievedChunk(chunk=h.chunk.model_copy(update={"text": "Each liferaft and lifejacket "
                                                             "is inspected."}), score=h.score)
            for h in hits]
    assert deterministic_verdict(hits, th, "liferaft lifejacket handling")[0] == S.SUPPORTED
