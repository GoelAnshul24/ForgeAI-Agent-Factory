"""Two-layer tool selection.

Layer 1 (LLM, advisory): propose tools from the registry descriptions.
Layer 2 (deterministic, decides): attach a tool only with hard evidence from the brief, the
requester's own answers, the kept topics and the documents. Evidence can add a tool the LLM
missed; the LLM can never attach a tool without evidence. Every registry tool gets exactly
one recorded decision ("attached because ..." / "rejected because ...").

Evidence text deliberately excludes (a) answers the LLM invented in --auto mode and (b) the
must-refuse topics, so a refused "staff salaries" cannot pull in a calculator.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field

from forgeai.docproc.models import TableData
from forgeai.intake.groundability import content_words, light_stem
from forgeai.llm.base import LLMClient, LLMError
from forgeai.prompts import load_prompt
from forgeai.schemas.agent_config import ToolDecision
from forgeai.schemas.groundability import GroundabilityReport
from forgeai.schemas.requirements import GroundabilityStatus, Requirements
from forgeai.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def _rx(*patterns: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(patterns) + r")\b", re.IGNORECASE)


WEATHER_TERMS = _rx(
    r"weather", r"forecasts?", r"temperatures?", r"rain(?:fall|y|s)?", r"snow(?:fall|y)?",
    r"storms?", r"stormy", r"wind ?speeds?", r"wind conditions", r"windy", r"gales?",
    r"sea states?", r"wave heights?", r"humidity", r"precipitation", r"meteorolog\w*",
    r"heat ?waves?", r"frost",
)
# Weather words alone describe documented content just as often ("weather cancellation rules"):
# the tool fetches LIVE data, so it needs live wording or a weather word next to a time /
# trip-planning cue in the same sentence.
LIVE_WEATHER = _rx(
    r"forecasts?", r"forecasting", r"(?:current|live|latest|today'?s|tomorrow'?s|real[- ]time)"
    r" (?:weather|conditions|temperatures?|wind)", r"weather (?:today|tomorrow|tonight|now|"
    r"this week(?:end)?|update|report|outlook)", r"weather conditions (?:at|for|in|on|now)",
    r"will it (?:rain|snow|storm|be windy|be sunny)", r"check (?:the )?weather",
)
LIVE_CUES = _rx(
    r"today", r"tomorrow", r"tonight", r"now", r"currently", r"current", r"live", r"latest",
    r"upcoming", r"this week(?:end)?", r"next (?:few )?(?:hours|days)", r"expected", r"predicted",
    r"before (?:departure|departing|sailing|leaving|setting (?:out|off)|travel(?:l?ing)?|the trip)",
    r"plan(?:ning)? (?:trips?|travel|outings?|work|routes?|activities)",
)


def live_weather_evidence(text: str) -> list[str]:
    """Evidence that answers need LIVE weather data (not documented weather rules)."""
    hits = _matches(LIVE_WEATHER, text)
    for sentence in re.split(r"(?<=[.!?;])\s+|\n", text):
        w = _matches(WEATHER_TERMS, sentence)
        cue = _matches(LIVE_CUES, sentence)
        if w and cue:
            hits += [f"{w[0]} + '{cue[0]}'"]
    return sorted(set(hits))


DATE_TERMS = _rx(
    r"today'?s?", r"current date", r"what day", r"deadlines?", r"due dates?", r"due by",
    r"expir\w*", r"days? (?:until|left|remaining|before|since|ago)", r"notice periods?",
    r"overdue", r"upcoming", r"this (?:week|month|year)", r"next (?:week|month|year)",
    r"how long (?:until|ago|since)", r"anniversar(?:y|ies)", r"countdown",
)
COMPUTE_TERMS = _rx(
    r"calculat\w*", r"comput\w*", r"totals?", r"totall?ing", r"sum of", r"summ?ing",
    r"averag\w*", r"percent\w*", r"convert\w*", r"conversions?", r"pro[- ]?rata",
    r"prorat\w*", r"difference between", r"multipl\w*", r"estimat\w*", r"arithmetic",
)
MONEY_QTY_TERMS = _rx(
    r"prices?", r"priced", r"pricing", r"costs?", r"costing", r"fees?", r"rates?",
    r"quotes?", r"budgets?", r"amounts?", r"quantit(?:y|ies)", r"how much", r"how many",
)


class ProposedTool(BaseModel):
    """One tool proposed by the LLM."""

    model_config = ConfigDict(extra="forbid")

    name: str
    reason: str = ""


class ToolProposal(BaseModel):
    """LLM output for `tool_selection`."""

    model_config = ConfigDict(extra="forbid")

    tools: list[ProposedTool] = Field(default_factory=list)


@dataclass
class ToolSelection:
    """Outcome of the two-layer decision."""

    tools: list[str]
    decisions: list[ToolDecision]
    llm_proposal: list[ProposedTool] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def evidence_text(req: Requirements) -> str:
    """Brief + kept topics + the requester's own answers, with must-refuse phrases removed."""
    parts = [req.brief, *req.must_answer_topics]
    parts += [qa.answer for qa in req.clarifying_qa if qa.source != "auto"]
    text = "\n".join(p for p in parts if p)
    for topic in sorted(req.must_refuse_topics, key=len, reverse=True):
        text = re.sub(re.escape(topic), " ", text, flags=re.IGNORECASE)
    return text


def _matches(pattern: re.Pattern[str], text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in pattern.finditer(text)})


def numeric_columns(table: TableData, min_share: float = 0.8) -> list[str]:
    """Columns whose non-empty values are (mostly) numbers."""
    out = []
    for c in table.columns:
        vals = [r.get(c, "").replace(",", "").strip() for r in table.rows]
        vals = [v for v in vals if v]
        if not vals:
            continue
        ok = 0
        for v in vals:
            try:
                float(v)
                ok += 1
            except ValueError:
                pass
        if ok / len(vals) >= min_share:
            out.append(c)
    return out


def table_term_matches(text: str, tables: list[TableData], max_values: int = 200) -> list[str]:
    """Words of `text` that match (stemmed) a table's column names or text values.

    E.g. "what instruments cost" vs column `unit_cost_eur` -> "cost~unit_cost_eur".
    Generic filler words and very short tokens are ignored.
    """
    words = {light_stem(w): w for w in content_words(text)}
    hits: list[str] = []
    for t in tables:
        for col in t.columns:
            for part in content_words(re.sub(r"[_\-.]+", " ", col)):
                st = light_stem(part)
                if st in words:
                    hits.append(f"{words[st]}~{t.source}:{col}")
        seen = 0
        for row in t.rows:
            for col in t.columns:
                val = row.get(col, "")
                if not val or seen >= max_values:
                    continue
                seen += 1
                for part in content_words(val):
                    st = light_stem(part)
                    if st in words:
                        hits.append(f"{words[st]}~{t.source} value '{val[:30]}'")
    return sorted(set(hits))[:10]


def strong_table_evidence(hits: list[str]) -> list[str]:
    """Hits that justify csv_lookup: any column-name match, or >= 2 distinct words hitting values.

    Step 11 stress fix: one shared word with a single cell value (brief "water recycling" vs the
    value "Water salinity probe") attached csv_lookup to an agent that never needs the table.
    The runtime applies the same >= 2-word rule before a table question bypasses refusal.
    """
    column_hits = [h for h in hits if " value '" not in h]
    value_words = {h.split("~", 1)[0] for h in hits if " value '" in h}
    if column_hits or len(value_words) >= 2:
        return hits
    return []


def csv_backed_topics(report: GroundabilityReport | None, tables: list[TableData]) -> list[str]:
    """Kept topics whose supporting evidence comes from a CSV table."""
    if report is None or not tables:
        return []
    sources = {t.source for t in tables}
    floor = report.thresholds.partial_min_score
    return [t.topic for t in report.topics
            if t.verdict != GroundabilityStatus.UNSUPPORTED
            and any(e.source in sources and e.score >= floor for e in t.evidence)]


def propose_tools(llm: LLMClient, req: Requirements, registry: ToolRegistry,
                  has_csv: bool) -> ToolProposal:
    """Layer 1: ask the LLM which tools the agent needs."""
    prompt = load_prompt(
        "tool_selection",
        tools=registry.describe_for_llm(),
        brief=req.brief or req.scope,
        answer_topics="; ".join(req.must_answer_topics) or "(none)",
        refuse_topics="; ".join(req.must_refuse_topics) or "(none)",
        has_csv="yes" if has_csv else "no",
    )
    return llm.generate_json(prompt, ToolProposal, temperature=0.0)


def _quote(terms: list[str]) -> str:
    return ", ".join(f"'{t}'" for t in terms)


def decide_tools(
    req: Requirements,
    registry: ToolRegistry,
    tables: list[TableData],
    report: GroundabilityReport | None = None,
    proposal: ToolProposal | None = None,
) -> ToolSelection:
    """Layer 2: deterministic decision for every registry tool."""
    text = evidence_text(req)
    proposed: dict[str, str] = {}
    warnings: list[str] = []
    for p in (proposal.tools if proposal else []):
        key = p.name.strip().lower()
        if key in registry.names():
            proposed.setdefault(key, p.reason.strip())
        else:
            warnings.append(f"LLM proposed unknown tool '{p.name}'; ignored")

    numeric = {t.source: numeric_columns(t) for t in tables}
    num_cols = [f"{src}:{c}" for src, cols in numeric.items() for c in cols]
    checks: dict[str, tuple[bool, list[str], str]] = {}

    # csv_lookup
    csv_topics = csv_backed_topics(report, tables)
    term_hits = strong_table_evidence(table_term_matches(text, tables)) if tables else []
    if not tables:
        checks["csv_lookup"] = (False, [], "the documents contain no CSV table (hard veto)")
    elif csv_topics or term_hits:
        ev = [f"topic '{t}'" for t in csv_topics] + term_hits
        why = (f"requested topic(s) {_quote(csv_topics)} are answered from CSV data"
               if csv_topics else
               f"the request refers to table contents ({', '.join(term_hits[:3])})")
        checks["csv_lookup"] = (True, ev, f"{why} ({', '.join(t.source for t in tables)})")
    else:
        checks["csv_lookup"] = (False, [f"table {t.source}" for t in tables],
                                "CSV files exist but no requested topic is answered from them "
                                "and the request never refers to their columns or values")

    # weather
    live = live_weather_evidence(text)
    mentioned = _matches(WEATHER_TERMS, text)
    if live:
        checks["weather"] = (True, live, f"answers need live weather data ({_quote(live)})")
    elif mentioned:
        checks["weather"] = (False, mentioned, f"weather is mentioned ({_quote(mentioned)}) only "
                             "as documented content (e.g. rules), not as a need for live or "
                             "forecast data")
    else:
        checks["weather"] = (False, [], "nothing in the brief, the requested topics or the "
                             "requester's answers mentions weather (a place name alone is not "
                             "evidence)")

    # calculator
    comp = _matches(COMPUTE_TERMS, text)
    money = _matches(MONEY_QTY_TERMS, text)
    if comp:
        checks["calculator"] = (True, comp, f"the request implies computation ({_quote(comp)})")
    elif money and num_cols:
        checks["calculator"] = (True, money + num_cols,
                                f"the request asks about amounts ({_quote(money)}) and the data "
                                f"has numeric columns ({', '.join(num_cols[:4])})")
    elif money:
        checks["calculator"] = (False, money, f"amount words ({_quote(money)}) appear but there is "
                                "no numeric table and no computation is requested")
    else:
        checks["calculator"] = (False, [], "no computation or numeric amounts are requested")

    # current_date
    d = _matches(DATE_TERMS, text)
    checks["current_date"] = (bool(d), d, f"answers depend on the current date ({_quote(d)})" if d
                              else "no requested answer depends on today's date "
                                   "(no deadlines, expiry, 'today' or days-until wording)")

    decisions: list[ToolDecision] = []
    attached: list[str] = []
    for name in registry.names():
        ok, ev, why = checks.get(name, (False, [], "no deterministic rule exists for this tool"))
        llm_yes = name in proposed
        if ok:
            tail = "; the LLM also proposed it" if llm_yes else \
                "; added by the validator although the LLM did not propose it"
            reason = f"attached because {why}{tail}"
            attached.append(name)
        else:
            tail = f"; overrides the LLM proposal ({proposed[name] or 'no reason given'})" \
                if llm_yes else ""
            reason = f"rejected because {why}{tail}"
        decisions.append(ToolDecision(tool=name, attached=ok, reason=reason, evidence=ev,
                                      llm_proposed=llm_yes))
    return ToolSelection(tools=attached, decisions=decisions,
                         llm_proposal=list(proposal.tools) if proposal else [], warnings=warnings)


def select_tools(
    req: Requirements,
    registry: ToolRegistry,
    tables: list[TableData],
    report: GroundabilityReport | None,
    llm: LLMClient | None,
) -> ToolSelection:
    """Run both layers. An LLM failure leaves layer 2 to decide alone (recorded as a warning)."""
    proposal: ToolProposal | None = None
    warnings: list[str] = []
    if llm is not None:
        try:
            proposal = propose_tools(llm, req, registry, has_csv=bool(tables))
        except LLMError as exc:
            logger.warning("Tool proposal failed: %s", exc)
            warnings.append(f"LLM tool proposal failed ({type(exc).__name__}); "
                            "deterministic evidence decided alone")
    sel = decide_tools(req, registry, tables, report, proposal)
    sel.warnings = warnings + sel.warnings
    return sel
