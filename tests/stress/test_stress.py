"""Step 11 stress cases: the full factory on hostile inputs (mocked LLM, real embedder).

Each case runs `run_factory` end to end and checks it never crashes, never attaches an irrelevant
tool, reports eval shortfalls honestly instead of padding, and writes a report. Results are
summarised in `stress_test_report.md` at the repo root.

1. brief mostly unsupported by the documents
2. very few / tiny documents
3. messy documents (empty + blank PDF, cp1252 text, docx, semicolon CSV, unsupported + empty files)
4. a totally different domain (IT helpdesk) with date-dependent questions
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from forgeai.config import get_settings
from forgeai.pipeline import FactoryOptions, run_factory
from tests.fake_factory_llm import FactoryFakeLLM

FIXTURE_DOCS = Path(__file__).parents[1] / "fixtures" / "docs"


class StressLLM(FactoryFakeLLM):
    """FactoryFakeLLM whose requirements follow the brief under test (topics are configurable)."""

    def __init__(self, answer_topics: list[str], refuse_topics: list[str] | None = None,
                 tools: list[str] | None = None) -> None:
        """Topics the fake requirements writer returns; optional advisory tool proposal."""
        super().__init__()
        self.answer_topics = answer_topics
        self.refuse_topics = refuse_topics or []
        self.tools = tools or []

    def _reply(self, title: str, prompt: str) -> Any:
        if title == "RequirementsDraft":
            return {"scope": "Answer the users' questions from the provided documents.",
                    "audience": "employees", "tone": "neutral",
                    "must_answer_topics": self.answer_topics,
                    "must_refuse_topics": self.refuse_topics, "assumptions": []}
        if title == "ToolProposal":
            return {"tools": [{"name": t, "reason": "proposed"} for t in self.tools]}
        if title == "PersonaDraft":
            return {"agent_name": "Helper", "description": "Answers questions from documents.",
                    "role": "You are a careful assistant that answers from the documents.",
                    "topic_guidance": ""}
        return super()._reply(title, prompt)


@pytest.fixture
def env(tmp_path: Path, monkeypatch) -> dict:
    """Isolated runs dir, SQLite DB and Chroma dir."""
    monkeypatch.setattr(get_settings(), "chroma_dir", tmp_path / "chroma")
    return {"runs": tmp_path / "runs", "db": tmp_path / "t.sqlite3", "tmp": tmp_path}


@pytest.fixture(scope="module")
def embedder_ready() -> None:
    """Skip when the local embedding model is not available."""
    from forgeai.docproc.indexer import get_embedder

    try:
        get_embedder().embed(["warm-up"])
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"embedding model unavailable: {exc}")


def _run(env: dict, run_id: str, brief: str, docs: Path, llm: StressLLM, **opts):
    options = FactoryOptions(**{"eval_target": 24, "max_iterations": 1, "summarize_docs": False,
                                **opts})
    res = run_factory(brief, docs, run_id=run_id, options=options, llm=llm,
                      runs_dir=env["runs"], db_path=env["db"])
    print(f"\nSTRESS {run_id}: {_summary(res)} pass_rate={res.pass_rate}")   # for the report
    return res


def _load(run_dir: Path, name: str) -> dict:
    return json.loads((run_dir / name).read_text("utf-8"))


def _summary(res) -> dict:
    d = res.run_dir
    out: dict[str, Any] = {"status": res.status, "error": res.error,
                           "report": (d / "final_report.md").is_file()}
    if (d / "agent_config.json").is_file():
        out["tools"] = _load(d, "agent_config.json")["tools"]
    if (d / "evals.json").is_file():
        ev = _load(d, "evals.json")
        out["n_evals"] = len(ev["cases"])
        out["shortfall"] = ev.get("shortfall")
        out["meets_minimum"] = ev.get("meets_minimum")
    return out


# --------------------------------------------------------------------------- 1. unsupported brief
def test_brief_mostly_unsupported_by_docs(env, embedder_ready) -> None:
    brief = ("An assistant for station staff that explains staff salaries, the payroll schedule, "
             "pension contributions, stock options and water recycling.")
    llm = StressLLM(["staff salaries", "payroll schedule", "pension contributions",
                     "stock options", "water recycling"])
    res = _run(env, "stress-unsupported", brief, FIXTURE_DOCS, llm)
    s = _summary(res)
    assert res.status == "completed", s
    req = _load(res.run_dir, "requirements.json")
    refused = " ".join(req["must_refuse_topics"]).lower()
    for gap in ("salaries", "payroll", "pension", "stock options"):
        assert gap in refused, (gap, req["must_refuse_topics"])
    assert "water recycling" in [t.lower() for t in req["must_answer_topics"]]
    report = (res.run_dir / "groundability_report.json").read_text("utf-8")
    assert "unsupported" in report
    assert s["report"]
    # 'water' matching the single CSV value 'Water salinity probe' is not table evidence
    assert "csv_lookup" not in s["tools"], s


def test_single_value_word_is_not_table_evidence() -> None:
    from forgeai.generator.tool_selection import strong_table_evidence

    one = ["water~instruments.csv value 'Water salinity probe'"]
    assert strong_table_evidence(one) == []
    two = one + ["barometer~instruments.csv value 'Digital barometer'"]
    assert strong_table_evidence(two) == two
    col = ["cost~instruments.csv:unit_cost_eur"]
    assert strong_table_evidence(col) == col


def test_brief_entirely_unsupported_does_not_crash(env, embedder_ready) -> None:
    brief = "An assistant that explains cryptocurrency taxation and football transfer rules."
    llm = StressLLM(["cryptocurrency taxation", "football transfer rules"])
    res = _run(env, "stress-none", brief, FIXTURE_DOCS, llm)
    s = _summary(res)
    assert res.status in {"completed", "blocked"}, s
    assert (res.run_dir / "final_report.md").is_file()
    req = _load(res.run_dir, "requirements.json")
    assert req["must_answer_topics"] == []


# --------------------------------------------------------------------------- 2. tiny docs
def test_tiny_document_set_reports_shortfall_honestly(env, embedder_ready) -> None:
    docs = env["tmp"] / "tiny"
    docs.mkdir()
    (docs / "note.md").write_text(
        "# Bike shed\n\nThe bike shed opens at 07:00 and closes at 21:00. Bikes left overnight "
        "are removed after 3 days.\n", "utf-8")
    llm = StressLLM(["bike shed opening hours"])
    res = _run(env, "stress-tiny", "Answer questions about the bike shed.", docs, llm)
    s = _summary(res)
    assert res.status == "completed", s
    assert s["tools"] == []
    ev = _load(res.run_dir, "evals.json")
    assert len(ev["cases"]) == len({c["question"] for c in ev["cases"]})   # never padded
    if len(ev["cases"]) < 20:
        assert ev["meets_minimum"] is False and ev["shortfall"]
        assert "below the minimum of 20" in (res.run_dir / "final_report.md").read_text("utf-8")


# --------------------------------------------------------------------------- 3. messy docs
def _blank_pdf(path: Path) -> None:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()                       # a page with no text layer = "scanned"
    pdf.output(str(path))


def test_messy_documents_are_skipped_or_loaded_without_crash(env, embedder_ready) -> None:
    import docx

    docs = env["tmp"] / "messy"
    docs.mkdir()
    (docs / "empty.pdf").write_bytes(b"")
    _blank_pdf(docs / "scanned.pdf")
    (docs / "corrupt.pdf").write_bytes(b"%PDF-1.4 garbage \x00\x01 not a pdf")
    (docs / "notes_cp1252.txt").write_bytes(
        "Café rules: the café serves crème brûlée on Fridays until "
        "15:00. Prices are 4 € per portion.".encode("cp1252"))
    d = docx.Document()
    d.add_heading("Parking", level=1)
    d.add_paragraph("Visitor parking is in lot C. Permits cost 12 EUR per month for staff.")
    d.save(str(docs / "parking.docx"))
    (docs / "menu.csv").write_text("dish;price_eur;day\nsoup;3.50;Monday\nstew;6.20;Tuesday\n",
                                   "utf-8")
    (docs / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (docs / "blank.md").write_text("   \n", "utf-8")
    llm = StressLLM(["cafe rules", "visitor parking", "menu prices"])
    res = _run(env, "stress-messy", "Answer staff questions about the cafe, menu and parking.",
               docs, llm)
    s = _summary(res)
    assert res.status == "completed", s
    inv = _load(res.run_dir, "inventory.json")
    text = json.dumps(inv)
    for bad in ("empty.pdf", "scanned.pdf", "corrupt.pdf", "image.png", "blank.md"):
        assert bad in text, bad                       # reported as skipped, not silently lost
    assert "parking.docx" in text and "notes_cp1252.txt" in text and "menu.csv" in text
    assert "weather" not in s["tools"] and "current_date" not in s["tools"]


# --------------------------------------------------------------------------- 4. different domain
def test_different_domain_attaches_only_relevant_tools(env, embedder_ready) -> None:
    docs = env["tmp"] / "helpdesk"
    docs.mkdir()
    (docs / "passwords.md").write_text(
        "# Password policy\n\nPasswords expire every 90 days. A new password needs at least 14 "
        "characters and cannot repeat the last 5 passwords. After 6 failed attempts the account "
        "is locked for 30 minutes.\n\n# VPN\n\nThe VPN client must be updated within 7 days of a "
        "new release. Connect to vpn gateway EU-2 when travelling in Europe.\n", "utf-8")
    (docs / "tickets.md").write_text(
        "# Support tickets\n\nPriority 1 tickets are answered within 1 hour, priority 2 within 4 "
        "hours and priority 3 within 2 working days. Laptops are replaced every 4 years.\n",
        "utf-8")
    brief = ("An IT helpdesk assistant for employees: password expiry and how many days until "
             "a password expires from today, VPN rules, and ticket response times.")
    llm = StressLLM(["password expiry", "VPN rules", "ticket response times"],
                    tools=["weather", "csv_lookup", "current_date"])
    res = _run(env, "stress-helpdesk", brief, docs, llm)
    s = _summary(res)
    assert res.status == "completed", s
    assert s["tools"] == ["current_date"], s          # LLM proposed weather/csv: vetoed
    cfg = _load(res.run_dir, "agent_config.json")
    decisions = {d["tool"]: d for d in cfg["design_notes"]["tool_decisions"]}
    assert set(decisions) == {"csv_lookup", "calculator", "weather", "current_date"}


def test_corpus_rescue_table_columns_and_exact_phrases() -> None:
    """Short topics that embed poorly but are table columns / exact phrases become partial."""
    from forgeai.intake.groundability import CorpusSignals

    c = CorpusSignals.build(["## Payment Terms\nInvoices are paid within 30 days."],
                            {"parts.csv": ["part_number", "lead_time_days", "stock_qty"]})
    assert c.table_match("lead time") == "parts.csv:lead_time_days"
    assert c.table_match("stock level") == "parts.csv:stock_qty"
    assert c.table_match("time off") is None              # head word of the column missing
    assert c.table_match("staff salaries") is None
    c2 = CorpusSignals.build([], {"inv.csv": ["item_id", "in_stock"]})
    assert c2.table_match("stock options") is None          # equity, not inventory
    assert c2.table_match("stock level") == "inv.csv:in_stock"
    assert c.phrase_match("payment terms") and not c.phrase_match("payment schedule")
    assert not c.phrase_match("payment")                  # single words never rescue


def test_rescued_topic_is_partial_never_supported() -> None:
    from forgeai.docproc.models import Chunk, RetrievedChunk
    from forgeai.intake.groundability import CorpusSignals, assess_topic, default_thresholds

    chunk = Chunk(chunk_id="c1", source="parts.csv", text="part_number: A-1; lead_time_days: 5",
                  file_type="csv", char_start=0, char_end=10)
    weak = lambda q, k: [RetrievedChunk(chunk=chunk, score=0.27)]   # noqa: E731
    c = CorpusSignals.build([], {"parts.csv": ["part_number", "lead_time_days"]})
    th = default_thresholds()
    assert assess_topic("lead time", "s", weak, None, th).verdict.value == "unsupported"
    v = assess_topic("lead time", "s", weak, None, th, c)
    assert v.verdict.value == "partial" and "Lexical rescue" in v.llm_reason
