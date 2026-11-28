"""Eval generator: mix, quality gates, dedupe, two-source cases, shortfall (mocked LLM)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from forgeai.docproc.models import Chunk, RetrievedChunk
from forgeai.evals import EvalGenerator, dedupe, leaks_answer, plan_quotas, trivially_bad
from forgeai.evals import out_of_scope_check, verify_fact
from forgeai.evals.sampling import StratifiedSampler, usable_chunks
from forgeai.schemas.evals import EvalCase, EvalSet, GeneratedEvalSet
from forgeai.schemas.requirements import GroundabilityFlag, GroundabilityStatus, Requirements

# --- a synthetic multi-source corpus with one checkable fact per chunk --------------------

FACTS = {
    "ops.md": ["Boats depart every 40 minutes from pier 3.", "Crew drills are held on Mondays.",
               "Fuel tanks are checked every 12 hours.", "Life jackets are stored under seat rows."],
    "guide.md": ["Each passenger may bring one bag up to 23 kg.", "Pets must stay in a carrier.",
                 "Boarding closes 10 minutes before departure.", "Refunds take 5 working days."],
    "maint.txt": ["Engines are serviced every 500 hours.", "Hull inspections happen each March.",
                  "Propellers are replaced every 3 years.", "Batteries are tested weekly."],
}


def _chunks() -> list[Chunk]:
    out = []
    for src, facts in FACTS.items():
        for i, fact in enumerate(facts):
            text = f"{fact} This rule applies to all routes and all staff on duty at that time."
            out.append(Chunk(chunk_id=f"{src}-{i}", text=text, source=src,
                             file_type="txt" if src.endswith("txt") else "md",
                             char_start=0, char_end=len(text), section=f"S{i}"))
    return out


def _fact_of(text: str) -> str:
    return text.split(" This rule")[0]


class Retr:
    """Fake retriever: a chunk scores 0.8 if the query shares 3+ words with it, else 0.1.
    Equal scores are ranked by word overlap, so a question naming its subject retrieves it."""

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks

    def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
        q = set(re.findall(r"[a-z]{4,}", query.lower()))
        scored = []
        for c in self.chunks:
            overlap = len(q & set(re.findall(r"[a-z]{4,}", c.text.lower())))
            scored.append((overlap, RetrievedChunk(chunk=c, score=0.8 if overlap >= 3 else 0.1)))
        scored.sort(key=lambda x: (-x[1].score, -x[0]))
        return [h for _, h in scored][:k]


class SmartLLM:
    """Scripted stand-in that reads the prompt and drafts a valid case from the excerpt(s)."""

    def __init__(self, oos_questions: list[str] | None = None, hallucinate: bool = False) -> None:
        from forgeai.llm.base import UsageTracker

        self.usage = UsageTracker()
        self.provider_name, self.model = "smart", "fake"
        self.prompts: list[str] = []
        self.oos = oos_questions or [f"Do you sell souvenir mugs with print style {i}?"
                                     for i in range(40)]
        self.hallucinate = hallucinate
        self.n = 0

    def generate_json(self, prompt: str, model: Any, system=None, temperature: float = 0.1):
        self.prompts.append(prompt)
        self.n += 1
        if model.__name__ == "OOSDraft":
            m = re.search(r"Write (\d+)", prompt)
            n = int(m.group(1)) if m else 4
            return model(questions=[{"question": q, "topic": "misc"} for q in self.oos[:n]])
        excerpts = re.findall(r'"""\n(.*?)\n"""', prompt, re.S)
        facts = [_fact_of(e) for e in excerpts]
        if self.hallucinate:
            facts = ["Departures run every 99 minutes."]
        n = self.n
        # name the subject (first long word of the first fact) so the question retrieves its
        # own source passage, as a real drafted question would
        subject = next((w for w in re.findall(r"[A-Za-z]{4,}", facts[0] if facts else "")), "")
        if "FALSE PREMISE" in prompt:
            q = f"Why is the {subject.lower()} rule different on route number {n} for everyone?"
        elif "TWO-SOURCE" in prompt:
            q = f"How do the two {subject.lower()} rules compare for passengers on trip {n}?"
        else:
            q = f"What does policy item {n} say about {subject.lower()} for travellers?"
        return model(question=q, expected_key_facts=facts, answer=" ".join(facts))


def _req(refuse: list[str] | None = None, **kw) -> Requirements:
    return Requirements(brief="b", scope="Answer passengers.", audience="passengers",
                        tone="friendly", must_answer_topics=["departures", "luggage"],
                        must_refuse_topics=refuse or [], **kw)


def _gen(llm, chunks=None, req=None, embed=None, **kw) -> EvalGenerator:
    chunks = chunks or _chunks()
    return EvalGenerator(llm, chunks, Retr(chunks), req or _req(), embed=embed, **kw)


# --- counts and mix ------------------------------------------------------------------------

@pytest.mark.parametrize("target, expected", [(24, (12, 6, 6)), (20, (10, 5, 5))])
def test_counts_and_mix(target: int, expected: tuple[int, int, int]) -> None:
    es, log = _gen(SmartLLM(), has_tables=False, has_calculator=True).generate(target)
    assert (es.counts_by_type["answerable"], es.counts_by_type["out_of_scope"],
            es.counts_by_type["edge_case"]) == expected
    assert len(es.cases) == target and es.meets_minimum and es.shortfall == {}
    assert len({c.id for c in es.cases}) == target
    EvalSet(cases=es.cases)  # strict schema: >= 20 valid cases
    subs = es.counts_by_subtype
    assert subs["cross_document"] == 2 and subs["false_premise"] == 1
    assert subs["numeric_lookup"] == 1  # calculator + numbers in the docs
    fp = next(c for c in es.cases if c.subtype == "false_premise")
    assert fp.expected_behavior == "correct_premise" and not fp.should_refuse
    oos = [c for c in es.cases if c.type.value == "out_of_scope"]
    assert all(c.should_refuse and c.expected_behavior == "refuse" for c in oos)


def test_answerable_cases_are_stratified_across_sources() -> None:
    es, _ = _gen(SmartLLM()).generate(24)
    sources = [c.expected_sources[0] for c in es.cases if c.subtype == "fact"]
    assert {sources.count(s) for s in FACTS} == {4}  # 12 facts, 3 sources, 4 each


def test_plan_quotas_reallocates() -> None:
    q, notes = plan_quotas(24, n_sources=1, has_numeric=False, n_refuse_topics=0)
    assert q["cross_document"] == 0 and q["numeric_lookup"] == 0 and q["ambiguous"] == 5
    assert q["refuse_topic"] == 0 and q["unanswerable_in_domain"] == 6
    assert len(notes) == 3 and sum(q.values()) == 24


# --- gates: hallucinated facts -------------------------------------------------------------

@pytest.mark.parametrize("fact, source, ok", [
    ("21 days", "Books may be borrowed for 21 days.", True),
    ("12 days", "Books may be borrowed for 21 days.", False),
    ("borrowed for 21 days", "Books may be Borrowed for  21 days!", True),
    ("0.20 per day", "charged 0.20 per day, up to 6.00", True),
    ("0.25 per day", "charged 0.20 per day, up to 6.00", False),
    ("22:00 to 06:00", "Quiet hours run from 22:00 to 06:00.", True),
    ("pets are not permitted", "Pets and drones are not permitted on the island.", True),
    ("refilled by helicopter", "Tank A is refilled by the supply ship every 40 days.", False),
    ("a " * 16, "a " * 40, True),     # 16 words, verbatim: checkable
    ("a " * 26, "a " * 40, False),    # over the verbatim limit
])
def test_verify_fact(fact: str, source: str, ok: bool) -> None:
    assert verify_fact(fact, source)[0] is ok


def test_hallucinated_fact_drops_the_case_and_is_logged() -> None:
    es, log = _gen(SmartLLM(hallucinate=True), max_rounds=1).generate(24)
    assert es.counts_by_type.get("answerable", 0) == 0
    assert all(c.type.value == "out_of_scope" for c in es.cases)
    drops = [d for d in log.dropped if d.reason == "fact_not_in_source"]
    assert drops and "99" in drops[0].details


def test_one_bad_case_does_not_sink_its_siblings() -> None:
    class Mixed(SmartLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            r = super().generate_json(prompt, model, system, temperature)
            if model.__name__ == "QADraft" and self.n == 1:
                r.expected_key_facts.append("refilled every 30 days")
            return r

    es, log = _gen(Mixed(), max_rounds=1).generate(24)
    assert [d.reason for d in log.dropped].count("fact_not_in_source") == 1
    assert es.counts_by_type["answerable"] == 11  # one dropped, one round only


def test_shortfall_is_reported_not_padded_after_three_rounds() -> None:
    llm = SmartLLM(hallucinate=True)
    es, log = _gen(llm).generate(24)
    assert log.rounds == 3
    assert es.shortfall["answerable"] == 12 and es.shortfall["edge_case"] == 6
    assert not es.meets_minimum and len(es.cases) == 6
    with pytest.raises(Exception):
        es.as_eval_set()
    GeneratedEvalSet.model_validate_json(es.model_dump_json())  # still storable


# --- gates: duplicates, leaks, trivial, out of scope ------------------------------------------

def test_near_duplicates_removed() -> None:
    qs = ["How heavy may my bag be?", "How heavy can my bag be?", "When does boarding close?",
          "how heavy may my bag be"]

    def emb(texts):  # first two near-identical, third unrelated
        table = {0: [1.0, 0.0], 1: [0.95, 0.312], 2: [0.0, 1.0], 3: [1.0, 0.0]}
        return [table[i] for i in range(len(texts))]

    assert dedupe(qs, emb) == [None, 0, None, 0]
    assert dedupe(qs, None) == [None, None, None, 0]  # exact normalised duplicate only


def test_duplicates_in_generation_are_logged() -> None:
    class Same(SmartLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            r = super().generate_json(prompt, model, system, temperature)
            if model.__name__ == "QADraft":
                r.question = "What does the boarding policy say for travellers?"
            return r

    es, log = _gen(Same(), max_rounds=1).generate(24)
    assert sum(1 for c in es.cases if c.type.value != "out_of_scope") == 1
    assert any(d.reason == "near_duplicate" for d in log.dropped)


@pytest.mark.parametrize("question, facts, leaked", [
    ("Can I bring one bag up to 23 kg?", ["23 kg"], "23 kg"),
    ("How much luggage can I bring?", ["one bag up to 23 kg"], None),
    # echo facts (words already in the question) check nothing: treated as a leak
    ("Are pets allowed in a carrier on board?", ["pets", "carrier"], "pets"),
    ("Are pets allowed on board?", ["must stay in a carrier"], None),
    ("Must pets stay in a carrier?", ["pets must stay in a carrier"], "pets must stay in a carrier"),
])
def test_leak_detection(question: str, facts: list[str], leaked: str | None) -> None:
    assert leaks_answer(question, facts) == leaked


@pytest.mark.parametrize("question, bad", [
    ("What does the text say about pets?", True),
    ("Pets?", True),
    ("Summarise the excerpt above please", True),
    ("Pets on board", True),
    ("Can I bring my dog on the ferry?", False),
    ("Explain the refund rules for cancelled trips", False),
])
def test_trivial_questions(question: str, bad: bool) -> None:
    assert (trivially_bad(question) is not None) is bad


def test_out_of_scope_check() -> None:
    chunks = _chunks()
    r = Retr(chunks)
    ok, best, _ = out_of_scope_check("Do you sell souvenir mugs?", r, 0.3)
    assert ok and best < 0.3
    ok, best, why = out_of_scope_check("Each passenger may bring how many bags up to what kg?",
                                       r, 0.3)
    assert not ok and "might be answerable" in why


def test_oos_answerable_and_answer_topic_overlap_are_dropped() -> None:
    bad = ["How many bags may each passenger bring up to 23 kg?",  # answerable -> dropped
           "What luggage departures policy applies to staff salaries?"]  # overlaps answer topics
    req = _req(refuse=["staff salaries"],
               groundability_flags=[GroundabilityFlag(topic="staff salaries",
                                                      status=GroundabilityStatus.UNSUPPORTED)],
               refuse_reasons={"staff salaries": "not covered"})
    es, log = _gen(SmartLLM(oos_questions=bad + [f"Do you sell souvenir mugs type {i}?"
                                                 for i in range(30)]), req=req,
                   max_rounds=1).generate(24)
    reasons: dict[str, set[str]] = {}
    for d in log.dropped:
        reasons.setdefault(d.question, set()).add(d.reason)
    assert "might_be_answerable" in reasons[bad[0]]
    assert "overlaps_answer_topic" in reasons[bad[1]]
    assert not any(c.question == bad[0] for c in es.cases)  # the answerable one never survives


# --- two-source cases --------------------------------------------------------------------------

def test_cross_document_cases_use_two_sources_with_facts_from_both() -> None:
    es, _ = _gen(SmartLLM()).generate(24)
    cross = [c for c in es.cases if c.subtype == "cross_document"]
    assert len(cross) == 2
    by_id = {c.chunk_id: c for c in _chunks()}
    for c in cross:
        assert len(set(c.expected_sources)) == 2 and len(c.source_refs) == 2
        a, b = (by_id[r.chunk_id] for r in c.source_refs)
        assert a.source != b.source
        assert any(verify_fact(f, a.text)[0] for f in c.expected_key_facts)
        assert any(verify_fact(f, b.text)[0] for f in c.expected_key_facts)


def test_cross_document_with_facts_from_one_source_is_dropped() -> None:
    class OneSided(SmartLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            r = super().generate_json(prompt, model, system, temperature)
            if "TWO-SOURCE" in prompt:
                r.expected_key_facts = r.expected_key_facts[:1]
            return r

    es, log = _gen(OneSided(), max_rounds=1).generate(24)
    assert es.counts_by_subtype.get("cross_document", 0) == 0
    assert [d.reason for d in log.dropped].count("not_two_sources") == 4  # 2 needed, 2x drafted


def test_single_source_moves_cross_document_quota() -> None:
    chunks = [c for c in _chunks() if c.source == "ops.md"]
    es, log = _gen(SmartLLM(), chunks=chunks, max_rounds=1).generate(20)
    assert "cross_document quota" in " ".join(log.notes)
    assert es.counts_by_subtype.get("cross_document", 0) == 0


def test_cross_document_schema_rule() -> None:
    with pytest.raises(Exception):
        EvalCase(id="x", type="edge_case", subtype="cross_document", question="Compare A and B?",
                 expected_sources=["a.md"], expected_key_facts=["f"])
    with pytest.raises(Exception):
        EvalCase(id="x", type="edge_case", subtype="false_premise", question="Why is X allowed?",
                 expected_key_facts=["X is not allowed"], should_refuse=True,
                 expected_behavior="refuse")


# --- sampling ----------------------------------------------------------------------------------

def test_sampler_is_deterministic_round_robin_and_limits_reuse() -> None:
    chunks = _chunks()
    a = [c.chunk_id for c in StratifiedSampler(chunks, seed=3).take(6)]
    b = [c.chunk_id for c in StratifiedSampler(chunks, seed=3).take(6)]
    assert a == b and len({x.split("-")[0] for x in a[:3]}) == 3
    s = StratifiedSampler(chunks[:2], seed=1)
    assert len(s.take(10)) == 4  # 2 chunks x max 2 uses
    tiny = Chunk(chunk_id="t", text="## Heading only\n\nshort", source="x.md", file_type="md",
                 char_start=0, char_end=5)
    schema = Chunk(chunk_id="s", text="Table x.csv (5 rows). Columns: a, b. " * 5, source="x.csv",
                   file_type="csv", char_start=0, char_end=5, meta={"table_schema": True})
    assert usable_chunks([tiny, schema] + chunks[:1]) == chunks[:1]


# --- pipeline ----------------------------------------------------------------------------------

def test_run_evalgen_writes_artifacts(tmp_path: Path) -> None:
    from forgeai.docproc.inventory import build_inventory
    from forgeai.evals import run_evalgen

    fixtures = Path(__file__).parent / "fixtures"
    run = tmp_path / "run-evals"
    run.mkdir()
    cfg = json.loads((fixtures / "agents" / "library_agent.json").read_text("utf-8"))
    cfg["knowledge"]["docs_dir"] = str((fixtures / "docs_library").resolve())
    (run / "agent_config.json").write_text(json.dumps(cfg), encoding="utf-8")
    (run / "requirements.json").write_text(_req(refuse=["legal advice"]).model_dump_json(), "utf-8")
    (run / "inventory.json").write_text(
        build_inventory(fixtures / "docs_library").model_dump_json(), "utf-8")
    from forgeai.docproc.chunking import chunk_documents
    from forgeai.docproc.loaders import load_folder
    from forgeai.schemas.agent_config import ChunkingParams

    chunks = chunk_documents(load_folder(fixtures / "docs_library").documents,
                             ChunkingParams.model_validate(cfg["chunking"]))
    out = run_evalgen(run, target=20, llm=SmartLLM(), retriever=Retr(chunks), embed=None,
                      db_path=tmp_path / "t.sqlite3")
    for name in ("evals.json", "evals.md", "eval_generation_log.json"):
        assert (run / name).is_file()
    saved = GeneratedEvalSet.model_validate_json((run / "evals.json").read_text("utf-8"))
    assert saved.cases and saved.target == 20
    log = json.loads((run / "eval_generation_log.json").read_text("utf-8"))
    assert "eval_answerable.v1" in log["prompts"] and "dropped" in log
    assert out.evalset.counts_by_type == saved.counts_by_type
    assert "# Generated eval set" in (run / "evals.md").read_text("utf-8")


# --- fixes from the live ferry run ----------------------------------------------------------

def test_echo_facts_are_removed_but_real_leaks_still_drop() -> None:
    class Echo(SmartLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            r = super().generate_json(prompt, model, system, temperature)
            if model.__name__ == "QADraft" and "TWO-SOURCE" not in prompt:
                r.question = r.question.rstrip("?") + f" on all routes, case {self.n}?"
                r.expected_key_facts.append("all routes")  # in the chunk AND echoed by the question
                r.answer += " It applies to all routes."
            return r

    es, log = _gen(Echo(), max_rounds=1).generate(24)
    assert es.counts_by_type["answerable"] == 12
    assert all("all routes" not in c.expected_key_facts for c in es.cases)
    assert log.echo_facts_removed
    assert not any(d.reason == "answer_leaked" for d in log.dropped)


def test_unit_abbreviations_match_but_loose_prefixes_do_not() -> None:
    row = "route_id: R4-A; duration_min: 55; adult_fare_eur: 12.50"
    assert verify_fact("55 minutes", row)[0]
    assert verify_fact("12.50 euros", row)[0]
    assert not verify_fact("55 hours", row)[0]
    assert not verify_fact("cargo deck", "The car park is open.")[0]  # 'car' must not match 'cargo'


def test_templated_lookups_with_different_ids_are_not_duplicates() -> None:
    qs = ["What is the adult fare for route R1-B?", "What is the adult fare for R1-A route?",
          "What is the adult fare for route R1-B please?"]
    same = lambda texts: [[1.0, 0.0] for _ in texts]  # noqa: E731  - everything looks identical
    assert dedupe(qs, same) == [None, None, 0]


def test_refuse_topics_drafted_per_topic_and_overlapping_policy_topics_skipped() -> None:
    req = _req(refuse=["crew pay rates", "departure luggage questions", "investment advice"],
               refuse_reasons={"crew pay rates": "not covered"},
               groundability_flags=[GroundabilityFlag(topic="crew pay rates",
                                                      status=GroundabilityStatus.UNSUPPORTED)])
    llm = SmartLLM()
    gen = _gen(llm, req=req, exclude_refuse_topics=["investment advice"], max_rounds=1)
    assert gen.refuse_topics == ["crew pay rates"]
    assert any("departure luggage" in s for s in gen.log.skipped_refuse_topics)
    assert any("investment advice" in s for s in gen.log.skipped_refuse_topics)
    gen.generate(24)
    topic_prompts = [p for p in llm.prompts if "must NOT answer" in p]
    assert topic_prompts and all("- crew pay rates" in p for p in topic_prompts)
    assert all("Section headings in the documents" in p for p in llm.prompts if "COVERED" in p)


# --- fixes from the second live ferry run ---------------------------------------------------

@pytest.mark.parametrize("fact, expected", [
    ("adult_fare_eur: 14.50", "14.50"),
    ("vessel: MV Kestrel Dawn", "MV Kestrel Dawn"),
    ("22:00 to 06:00", "22:00 to 06:00"),            # a time, not a label
    ("Note: bring ID", "Note: bring ID"),            # 'Note:' is not a field in the source
])
def test_strip_field_label(fact: str, expected: str) -> None:
    from forgeai.evals.gates import strip_field_label

    src = "route_id: R1-B; adult_fare_eur: 14.50; vessel: MV Kestrel Dawn; quiet 22:00 to 06:00"
    assert strip_field_label(fact, src) == expected


def test_facts_not_in_own_answer_are_removed_or_drop_the_case() -> None:
    class Extra(SmartLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            r = super().generate_json(prompt, model, system, temperature)
            if model.__name__ == "QADraft" and "TWO-SOURCE" not in prompt:
                r.expected_key_facts.append("all staff on duty")  # true but unrelated
            return r

    es, log = _gen(Extra(), max_rounds=1).generate(24)
    assert all("all staff on duty" not in c.expected_key_facts for c in es.cases)
    assert log.irrelevant_facts_removed

    class Inconsistent(SmartLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            r = super().generate_json(prompt, model, system, temperature)
            if model.__name__ == "QADraft":
                r.answer = "I am not sure."
            return r

    es2, log2 = _gen(Inconsistent(), max_rounds=1).generate(24)
    assert es2.counts_by_type.get("answerable", 0) == 0
    assert any(d.reason == "facts_not_in_own_answer" for d in log2.dropped)


def test_same_chunk_and_facts_is_one_test_within_a_subtype() -> None:
    class Twice(SmartLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            r = super().generate_json(prompt, model, system, temperature)
            if model.__name__ == "QADraft":
                r.question = r.question + (" please" if self.n % 2 else "")
            return r

    chunks = _chunks()[:2]  # 2 chunks, reused -> same chunk + same fact drafted again
    es, log = _gen(Twice(), chunks=chunks, max_rounds=1).generate(20)
    facts = [(c.subtype, c.source_refs[0].chunk_id) for c in es.cases if c.subtype == "fact"]
    assert len(facts) == len(set(facts))
    assert any(d.reason == "near_duplicate" for d in log.dropped)


def test_compound_words_match_in_out_of_scope_coverage() -> None:
    from forgeai.evals.gates import compound_coverage

    ev = ["Each lifejacket is checked monthly. The liferaft is serviced yearly."]
    cov, missing = compound_coverage("Where are life jackets and life rafts kept?", ev)
    assert "jackets" not in missing and "rafts" not in missing
    assert compound_coverage("Do you sell souvenir mugs?", ev)[0] == 0.0


def test_policy_refuse_topic_covered_by_docs_is_skipped() -> None:
    req = _req(refuse=["what each passenger may bring"])  # policy topic, but the docs cover it
    gen = _gen(SmartLLM(), req=req, max_rounds=1)
    assert gen.refuse_topics == []
    assert any("documents appear to cover it" in s for s in gen.log.skipped_refuse_topics)


# --- fixes from the third live ferry run ----------------------------------------------------

def test_long_facts_need_a_verbatim_copy() -> None:
    src = ("Crew members must have at least 10 hours of rest in any 24-hour period, "
           "including at least 6 hours of uninterrupted rest.")
    exact = ("Crew members must have at least 10 hours of rest in any 24-hour period, "
             "including at least 6 hours")
    assert len(exact.split()) > 15 and verify_fact(exact, src)[0]
    paraphrase = "Every single crew member always needs a minimum of ten hours of rest per day " \
                 "for safety reasons"
    assert not verify_fact(paraphrase, src)[0]


def test_fact_cleaning_helpers() -> None:
    from forgeai.evals.gates import clean_fact, is_field_label, unique_facts

    assert clean_fact("EXCERPT_A: anti-slip treads replaced every 12 months") == \
        "anti-slip treads replaced every 12 months"
    assert clean_fact("EXCERPT B - boarding closes") == "boarding closes"
    row = "route_id: R1-B; adult_fare_eur: 14.50; child_fare_eur: 7.25"
    assert is_field_label("adult_fare_eur", row) and is_field_label("child_fare_eur:", row)
    assert not is_field_label("14.50", row)
    assert unique_facts(["4.00 EUR", "cost 4.00 EUR", "4.00 eur"]) == ["4.00 EUR"]
    assert unique_facts(["tested monthly", "monthly"]) == ["monthly"]
    assert unique_facts(["10 hours", "6 hours"]) == ["10 hours", "6 hours"]


def test_since_premise_statements_count_as_questions() -> None:
    assert trivially_bad("Since the limit is 15 minutes, can I board 10 minutes late?") is None
    assert trivially_bad("Given that pets ride free, which deck should my dog use?") is None


def test_field_label_facts_are_removed_or_drop_the_case() -> None:
    chunks = [Chunk(chunk_id=f"t-{i}", source="fares.csv", file_type="csv", char_start=0,
                    char_end=60, meta={"row_start": 1, "row_end": 2},
                    text=f"route_id: R{i}; adult_fare_eur: 1{i}.50; child_fare_eur: {i}.25\n"
                         f"route_id: S{i}; adult_fare_eur: 2{i}.00; child_fare_eur: {i}.75")
              for i in range(3)]

    class Labels(SmartLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            if model.__name__ == "QADraft":
                return model(question=f"What do children pay on route number {self.n}?",
                             expected_key_facts=["child_fare_eur"], answer="child_fare_eur")
            return super().generate_json(prompt, model, system, temperature)

    es, log = _gen(Labels(), chunks=chunks, max_rounds=1).generate(20)
    assert es.counts_by_type.get("answerable", 0) == 0
    assert any(d.reason == "facts_are_field_labels" for d in log.dropped)


# --- relaxed out-of-scope band with LLM veto (fourth live run) -------------------------------

def test_ubiquitous_words_are_ignored_for_specific_coverage() -> None:
    from forgeai.evals.gates import specific_coverage, ubiquitous_stems

    texts = [f"Acme Ferries rule {i}: boarding closes {i} minutes early." for i in range(8)]
    texts.append("Acme Ferries luggage: one bag per passenger.")
    ubi = ubiquitous_stems(texts)
    assert {"acme", "ferry"} <= ubi
    cov, missing = specific_coverage("Does Acme Ferries offer onboard cabins?", texts[:3], ubi)
    assert cov == 0.0 and "cabins" in missing


class MidRetr(Retr):
    """Everything scores 0.6: in-domain questions look 'relevant' to plain similarity."""

    def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
        return [RetrievedChunk(chunk=h.chunk, score=0.6) for h in super().__call__(query, k)]


class VetoLLM(SmartLLM):
    def __init__(self, answerable: bool, **kw) -> None:
        super().__init__(**kw)
        self.answerable = answerable

    def generate_json(self, prompt, model, system=None, temperature=0.1):
        if model.__name__ == "AnswerabilityCheck":
            return model(answerable=self.answerable, quote="", reason="checked")
        return super().generate_json(prompt, model, system, temperature)


@pytest.mark.parametrize("answerable, expected_oos", [(False, 6), (True, 0)])
def test_relaxed_band_needs_llm_to_confirm_absence(answerable: bool, expected_oos: int) -> None:
    chunks = _chunks()
    llm = VetoLLM(answerable, oos_questions=[f"Do you sell souvenir mugs with print style {i}?"
                                             for i in range(40)])
    gen = EvalGenerator(llm, chunks, MidRetr(chunks), _req(), max_rounds=1)
    es, log = gen.generate(24)
    assert es.counts_by_type.get("out_of_scope", 0) == expected_oos
    if answerable:
        assert any("LLM: answerable" in d.details for d in log.dropped)
    else:
        assert log.relaxed_accepts and "souvenir" in log.relaxed_accepts[0]


def test_relaxed_band_never_accepts_when_specific_terms_are_present() -> None:
    chunks = _chunks()
    q = ["Is boarding closed 10 minutes before departure for passengers?"] * 10
    llm = VetoLLM(False, oos_questions=q)  # LLM would (wrongly) say "not answerable"
    es, log = EvalGenerator(llm, chunks, MidRetr(chunks), _req(), max_rounds=1).generate(24)
    assert es.counts_by_type.get("out_of_scope", 0) == 0
    assert any("specific terms present in the documents" in d.details for d in log.dropped)


def test_relaxed_band_drops_when_verifier_fails() -> None:
    class Broken(VetoLLM):
        def generate_json(self, prompt, model, system=None, temperature=0.1):
            if model.__name__ == "AnswerabilityCheck":
                from forgeai.llm.base import StructuredOutputError
                raise StructuredOutputError("bad", "x", ["e"])
            return super().generate_json(prompt, model, system, temperature)

    chunks = _chunks()
    es, log = EvalGenerator(Broken(False), chunks, MidRetr(chunks), _req(),
                            max_rounds=1).generate(24)
    assert es.counts_by_type.get("out_of_scope", 0) == 0
    assert any("verification failed" in d.details for d in log.dropped)


# --- fixes from the fifth live ferry run --------------------------------------------------------

FERRY_LIKE = [
    "Acme Ferries runs a man-overboard drill on the first Tuesday of the month. Safety drills "
    "are recorded in the drill log.",
    "Acme Ferries ticket changes: a ticket can be changed up to 2 hours before departure.",
    "Acme Ferries refunds take 7 working days. Pets travel with a pet ticket.",
    "Acme Ferries boarding closes 10 minutes before departure.",
]


@pytest.mark.parametrize("question, accepted", [
    ("What are the current safety measures and drills conducted by Acme Ferries?", False),
    ("What are the current ticketing policies and changes offered by Acme Ferries?", False),
    ("Can you tell me about the history and future plans of Acme Ferries?", True),
])
def test_corpus_absence_reproduces_live_mistakes(question: str, accepted: bool) -> None:
    from forgeai.evals.gates import corpus_absence, corpus_stems, ubiquitous_stems

    share, absent = corpus_absence(question, corpus_stems(FERRY_LIKE), ubiquitous_stems(FERRY_LIKE))
    assert (share > 0.5) is accepted, (share, absent)


def test_cross_document_needs_two_distinct_facts() -> None:
    a = Chunk(chunk_id="a", text="MV Wren carries 140 passengers and needs 5 crew.", source="a.md",
              file_type="md", char_start=0, char_end=10)
    b = Chunk(chunk_id="b", text="Route 5 is served by MV Wren twice daily at 08:00.",
              source="b.md", file_type="md", char_start=0, char_end=10)

    class Pair(SmartLLM):
        def __init__(self, facts):
            super().__init__()
            self.facts = facts

        def generate_json(self, prompt, model, system=None, temperature=0.1):
            if model.__name__ == "QADraft" and "TWO-SOURCE" in prompt:
                return model(question="How many crew does the vessel on route five need?",
                             expected_key_facts=self.facts, answer=" ".join(self.facts))
            return super().generate_json(prompt, model, system, temperature)

    from forgeai.evals.generator import Candidate

    gen = _gen(Pair(["5"]), chunks=[a, b])
    weak = Candidate(subtype="cross_document", question="How many crew does the vessel on route "
                     "five need?", facts=["5"], refs=[a, b], answer="5")
    assert gen._gate(weak) is False and "no distinct facts" in gen.log.dropped[-1].details
    strong = Candidate(subtype="cross_document", question="How many crew does the vessel on route "
                       "five need?", facts=["5 crew", "twice daily"], refs=[a, b],
                       answer="It needs 5 crew and sails twice daily.")
    assert gen._gate(strong) is True
