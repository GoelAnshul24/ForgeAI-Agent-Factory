"""Streamlit pages for the ForgeAI UI. Data comes from `forgeai.ui.backend`; presentation
helpers from `forgeai.ui.theme`."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from forgeai.ui import backend as B
from forgeai.ui import theme as T

PAGES: dict[str, Any] = {}  # name -> st.Page, filled by app.py (for page links)
TAGLINE = "Turn a brief and a folder of documents into a grounded, evaluated and optimized AI agent."
STATUS_WORD = {"completed": "COMPLETED", "partial": "PARTIAL", "in progress": "IN PROGRESS",
               "not started": "NOT STARTED"}
STAGE_WORD = {"done": "DONE", "running": "RUNNING", "skipped": "SKIPPED", "failed": "FAILED",
              "pending": "PENDING"}
CONF_COLOR = {"high": "green", "medium": "blue", "low": "orange"}


# --- shared helpers ---------------------------------------------------------------------------

def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x:.0%}"


def _runs() -> list[B.RunRef]:
    return B.list_all_runs()


def _selected_run() -> B.RunRef | None:
    runs = _runs()
    if not runs:
        return None
    key = st.session_state.get("run_key")
    by_key = {r.key: r for r in runs}
    if key not in by_key:
        st.session_state["run_key"] = runs[0].key
        key = runs[0].key
    return by_key[key]


@st.cache_data(show_spinner=False, ttl=10)
def _summary(path: str, mtime: float) -> B.RunSummary:  # mtime busts the cache on change
    return B.load_summary(Path(path))


def _summary_for(ref: B.RunRef) -> B.RunSummary:
    mtime = max((p.stat().st_mtime for p in (ref.path / "iterations.json",
                                             ref.path / "final_report.md",
                                             ref.path / "evals.json") if p.is_file()),
                default=0.0)
    return _summary(str(ref.path), mtime)


@st.cache_data(show_spinner=False, ttl=30)
def _system() -> dict[str, Any]:
    return B.system_status()


def _where(ref: B.RunRef) -> str:
    """Repo-relative folder of a run (demos/hr/run, runs/<id>)."""
    try:
        return ref.path.resolve().relative_to(B.PROJECT_ROOT).as_posix()
    except ValueError:
        return ref.path.name


def _link(where: Any, page: str, label: str) -> None:
    if page in PAGES:
        where.page_link(PAGES[page], label=label)


def _safe_md(text: str) -> str:
    """Escape '$' so Streamlit does not render prices as LaTeX."""
    return text.replace("$", "\\$")


def _bullets(items: list[str]) -> None:
    st.markdown("\n".join(f"- {i}" for i in items) if items else "_none_")


def sidebar() -> None:
    """The run selector shared by Inspector, Chat and Artifacts (logo comes from theme)."""
    with st.sidebar:
        if B.showcase_mode():
            with st.container(horizontal=True, gap="small", vertical_alignment="center"):
                st.badge("PUBLIC SHOWCASE", color="violet")
                st.caption("Read-only demo")
        runs = _runs()
        pending = st.session_state.pop("pending_run_key", None)
        if pending and pending in {r.key for r in runs}:
            st.session_state["run_key"] = pending
        if runs:
            keys = [r.key for r in runs]
            labels = {r.key: (r.label if r.is_demo else f"Run · {r.label}") for r in runs}
            _selected_run()  # makes sure run_key holds a valid key before the widget exists
            st.selectbox("Selected run", keys, format_func=lambda k: labels[k], key="run_key",
                         help="Used by Run inspector, Chat and Artifact explorer. Demos are "
                              "committed, completed runs; local runs live under runs/.")
        st.caption("The Agent That Builds Agents. Results are read from run artifacts; the UI "
                   "never edits them.")


# --- Overview ---------------------------------------------------------------------------------

def overview_page() -> None:
    """What ForgeAI does, the pipeline, evidence-backed status, navigation."""
    T.header("ForgeAI", TAGLINE, eyebrow="The Agent That Builds Agents")
    chk = B.checklist_status()
    demos = B.list_demos()
    done = sum(1 for d in demos if _summary_for(d).status == "completed")
    sysinfo = _system()
    showcase = sysinfo.get("mode") == "showcase"
    runtime = "Not needed" if showcase else (
        "Ollama" if sysinfo["provider"] == "ollama" else "Cloud")
    T.metrics([
        ("Core requirements", f"{chk['passed']}/{chk['total']} PASS" if chk["total"] else "–",
         "Verdicts from docs/REQUIREMENTS_CHECKLIST.md"),
        ("Test suite", f"{chk['tests_passed']} passing" if chk["tests_passed"] else "–",
         "Documented in docs/REQUIREMENTS_CHECKLIST.md; re-check with "
         ".venv\\Scripts\\python -m pytest -q (no LLM, no network)"),
        ("Real demo runs", f"{done}/{len(demos)} done",
         "Committed, unattended end-to-end runs in demos/<name>/run/"),
        ("Local model runtime" if runtime == "Ollama" else "Model runtime", runtime,
         "Public showcase: everything shown is read from committed run artifacts; running "
         f"ForgeAI locally uses {sysinfo['ollama_model']} via Ollama" if showcase else
         f"Model: {sysinfo['ollama_model']} (open weights" + (", local)" if runtime == "Ollama"
                                                             else "; cloud with local fallback)")),
    ], card_width=180)

    st.subheader("How it works")
    T.pipeline_strip()
    phases = [
        ("Phase 1", "Understand the request",
         "Up to 5 clarifying questions become structured requirements. The groundability guard "
         "flags topics the documents cannot support before anything is built."),
        ("Phase 2", "Build and test",
         "A declarative agent (prompt, retrieval, only the tools it needs, output contract), its "
         "own eval set, and a judge that checks every answer."),
        ("Phase 3", "Improve honestly",
         "Failures are classified, one targeted fix is tried per iteration, kept only on a "
         "reproducible gain, and what still fails is reported."),
    ]
    for col, (eyebrow, title, body) in zip(st.columns(3), phases):
        with col.container(border=True, height="stretch"):
            st.markdown(f'<div class="fa-eyebrow">{eyebrow}</div>', unsafe_allow_html=True)
            st.markdown(f"**{title}**")
            st.caption(body)

    st.subheader("Core capabilities, with evidence")
    st.caption("Each capability is checked against its artifacts in every committed demo run, "
               "read from disk now.")
    rows = B.capability_evidence(demos)
    for i in range(0, len(rows), 2):
        for col, r in zip(st.columns(2), rows[i:i + 2]):
            with col.container(border=True):
                head = st.columns([3, 2])
                head[0].markdown(f"**{r['capability']}**")
                with head[1]:
                    T.badge("PASS" if r["ok"] else ("PARTIAL" if r["present_in"] else "MISSING"),
                            help="Evidence present in: " + (", ".join(r["present_in"]) or "none"))
                st.caption(r["what"])
                st.markdown(" ".join(f"`{f.strip()}`" for f in r["evidence"].split(",")))
    st.caption("Also: a 4-tool registry (csv_lookup, calculator, weather, current_date), a chat "
               "runtime, a CLI and a REST API.")

    st.subheader("Committed demo runs")
    for col, ref in zip(st.columns(max(1, len(demos))), demos):
        s = _summary_for(ref)
        sc = s.scorecard
        with col.container(border=True):
            h = st.columns([3, 2])
            h[0].markdown(f"**{ref.label}** · {s.agent_name or ''}")
            with h[1]:
                T.badge(STATUS_WORD.get(s.status, s.status))
            m = st.columns(3)
            m[0].metric("Eval cases", s.eval_count or "–")
            m[1].metric("Pass rate", _pct(B.pass_rate(sc)),
                        help=f"{sc['passed']}/{sc['total']} final" if sc else None)
            m[2].metric("Iterations", len(s.iterations))
            st.caption("Tools: " + (", ".join(f"`{t}`" for t in s.tools) or "none"))
    st.divider()
    l1, l2, l3 = st.columns(3)
    _link(l1, "demos", "Explore the demo results →")
    _link(l2, "factory", "Build a new agent →")
    _link(l3, "chat", "See recorded agent answers →" if showcase else
          "Chat with a generated agent →")


# --- Results rendering (shared by Demo results and Run inspector) ----------------------------

def render_summary(s: B.RunSummary, key: str) -> None:
    """Metrics, requirements, configuration, evaluation and reports for one run."""
    sc, base = s.scorecard, s.baseline
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        T.badge(STATUS_WORD.get(s.status, s.status))
        if s.config:
            T.badge("FINAL CONFIG" if s.config_is_final else "GENERATED CONFIG")
        st.caption(f"Agent **{s.agent_name or '–'}** · run `{s.run_id}` · tools: "
                   + (", ".join(f"`{t}`" for t in s.tools) or "none"))
    gain = (B.pass_rate(sc) or 0) - (B.pass_rate(base) or 0) if sc and base else 0.0
    T.metrics([
        ("Eval cases", s.eval_count if s.eval_count is not None else "–",
         "Generated eval cases (answerable, out-of-scope, edge)"),
        ("Passed", f"{sc['passed']}/{sc['total']}" if sc else "–", "Final accepted config"),
        ("Pass rate", _pct(B.pass_rate(sc)),
         "Final pass rate" + (f" ({gain:+.0%} vs baseline)" if abs(gain) > 1e-9 else
                              ", same as baseline")),
        ("Baseline", _pct(B.pass_rate(base)), "Generated agent before any optimizer change"),
        ("Mean score", f"{sc['mean_score']:.2f}" if sc and sc.get("mean_score") is not None
         else "–", "Mean per-case judge score (0–1)"),
        ("Iterations", len(s.iterations), "Optimizer iterations tried (max 3)"),
    ])
    if sc and (B.pass_rate(sc) or 0) >= 0.85:
        st.info("A pass rate of 85% or more on a generated eval set may be inflated. The final "
                "report explains why.")
    t_req, t_cfg, t_eval, t_rep = st.tabs(["Requirements", "Agent configuration", "Evaluation",
                                           "Reports"])
    with t_req:
        _render_requirements(s)
    with t_cfg:
        _render_config(s)
    with t_eval:
        _render_evaluation(s)
    with t_rep:
        _render_reports(s, key)


def _render_requirements(s: B.RunSummary) -> None:
    r = s.requirements
    if not r:
        T.empty_state("No requirements yet", "They appear when the intake stage finishes.")
        return
    st.markdown(f"**Scope.** {r.get('scope', '')}")
    st.caption(f"Audience: {r.get('audience', '')} · Tone: {r.get('tone', '')}")
    a, b = st.columns(2)
    with a.container(border=True, height="stretch"):
        st.markdown(f"**Must answer** ({len(r.get('must_answer_topics', []))})")
        _bullets(r.get("must_answer_topics", []))
    with b.container(border=True, height="stretch"):
        reasons = r.get("refuse_reasons") or {}
        st.markdown(f"**Must refuse** ({len(r.get('must_refuse_topics', []))})")
        _bullets([t + (f" — _{reasons[t]}_" if reasons.get(t) else "")
                  for t in r.get("must_refuse_topics", [])])
    g = s.groundability
    if g:
        st.markdown("##### Groundability guard")
        st.caption("Can the documents support each requested topic? Verdicts combine retrieval "
                   "similarity, term coverage and an LLM quote check.")
        for w in g.get("warnings", []):
            st.warning(w)
        topics = g.get("topics", [])
        if topics:
            st.dataframe(pd.DataFrame([{
                "Topic": t.get("topic"), "Verdict": str(t.get("verdict", "")).upper(),
                "Max similarity": float(t.get("max_score") or 0),
                "Term coverage": float(t.get("lexical_coverage") or 0),
                "Action": t.get("action"),
            } for t in topics]), hide_index=True, width="stretch", column_config={
                "Max similarity": st.column_config.ProgressColumn(min_value=0, max_value=1,
                                                                  format="%.2f"),
                "Term coverage": st.column_config.ProgressColumn(min_value=0, max_value=1,
                                                                 format="%.2f")})
        if g.get("dropped_refusals"):
            st.caption("Assumed refusals dropped because the documents cover them: "
                       + ", ".join(map(str, g["dropped_refusals"])))
        if g.get("restored_topics"):
            st.caption("Requested subjects restored by the completeness check: "
                       + ", ".join(map(str, g["restored_topics"])))
    if r.get("assumptions"):
        with st.expander(f"Assumptions recorded in unattended mode ({len(r['assumptions'])})"):
            _bullets(r["assumptions"])
    qa = r.get("clarifying_qa") or []
    if qa:
        with st.expander(f"Clarifying questions ({len(qa)})"):
            for q in qa:
                st.markdown(f"**Q:** {q.get('question')}  \n**A:** {q.get('answer')} "
                            f"_({q.get('source', '')})_")
    if s.brief:
        with st.expander("Original brief"):
            st.write(s.brief)


def _render_config(s: B.RunSummary) -> None:
    cfg = s.config
    if not cfg:
        T.empty_state("No agent configuration yet",
                      "It appears when the generation stage finishes.")
        return
    st.markdown(f"**{cfg.get('name')}** · version {cfg.get('version')} — "
                f"{cfg.get('description', '')}")
    st.caption("Final accepted config (final_agent_config.json)" if s.config_is_final else
               "Generated config (agent_config.json); the optimizer has not finished.")
    st.markdown("##### Tools")
    dec = s.tool_decisions
    if dec:
        for i in range(0, len(dec), 2):
            for col, d in zip(st.columns(2), dec[i:i + 2]):
                with col.container(border=True, height="stretch"):
                    h = st.columns([3, 2])
                    h[0].markdown(f"`{d.get('tool')}`")
                    with h[1]:
                        st.badge("ATTACHED" if d.get("attached") else "REJECTED",
                                 color="green" if d.get("attached") else "gray")
                    st.caption(d.get("reason", ""))
    else:
        st.write(", ".join(s.tools) or "none")
    st.markdown("##### Retrieval and refusal")
    ch, rt, rp = cfg.get("chunking", {}), cfg.get("retrieval", {}), cfg.get("refusal_policy", {})
    a, b, c = st.columns(3)
    with a.container(border=True, height="stretch"):
        st.markdown("**Chunking**")
        st.markdown(f"- strategy `{ch.get('strategy')}`\n- size {ch.get('chunk_size')}\n"
                    f"- overlap {ch.get('chunk_overlap')}")
    with b.container(border=True, height="stretch"):
        st.markdown("**Retrieval**")
        st.markdown(f"- top_k {rt.get('top_k')}\n- similarity floor "
                    f"{rt.get('similarity_threshold')}\n- keyword query "
                    f"{'on' if rt.get('keyword_query') else 'off'}")
    with c.container(border=True, height="stretch"):
        st.markdown("**Refusal policy**")
        st.markdown(f"- min top score {rp.get('min_top_score')}\n- min question coverage "
                    f"{rp.get('min_question_coverage', 0)}\n- {len(rp.get('refuse_topics', []))} "
                    f"refuse topics ({len(rp.get('absolute_refuse_topics', []))} absolute)")
    oc = cfg.get("output_contract", {})
    st.markdown("##### Output contract")
    st.markdown(f"{str(oc.get('format', 'json')).upper()} with fields "
                + ", ".join(f"`{f}`" for f in oc.get("fields", []))
                + f" · citations {'required' if oc.get('require_citations') else 'optional'}"
                f" · max {oc.get('max_answer_words')} words")
    with st.expander("System prompt"):
        st.code(cfg.get("system_prompt", ""), language="markdown", wrap_lines=True)
    with st.expander("Full config (JSON)"):
        st.json(cfg, expanded=False)


def _render_evaluation(s: B.RunSummary) -> None:
    if not s.baseline:
        T.empty_state("No evaluation yet", "Scores appear when the baseline evaluation finishes.")
        return
    if s.decoding:
        st.caption(f"Every eval decodes the agent at temperature {s.decoding.get('temperature')} "
                   f"with seed {s.decoding.get('seed')}"
                   + ("; flipped cases are re-checked under both configs, and only reproduced "
                      "flips decide accept or revert." if s.recheck else "."))
    st.markdown("##### Optimization timeline")
    with st.container(border=True):
        h = st.columns([4, 2])
        h[0].markdown(f"**Baseline** · generated agent · pass rate {_pct(B.pass_rate(s.baseline))}"
                      f" · mean {s.baseline.get('mean_score')}")
        with h[1]:
            T.badge("BASELINE")
    for it in s.iterations:
        with st.container(border=True):
            h = st.columns([4, 2])
            h[0].markdown(f"**Iteration {it.iteration}** · `{it.operator}` · pass rate "
                          f"{_pct(it.pass_before)} → {_pct(it.pass_after)}")
            with h[1]:
                T.badge("ACCEPTED" if it.accepted else "REVERTED")
            st.caption(f"Targets {it.category}. {it.what_changed}")
            chips = [f"fixed: {', '.join(it.fixed) or '–'}",
                     f"regressions: {', '.join(it.regressions) or '–'}"]
            if it.unstable:
                chips.append(f"unstable: {', '.join(it.unstable)}")
            st.markdown(" · ".join(chips))
            with st.expander("Decision details"):
                st.write(it.decision)
    if s.stop_reason:
        st.caption(f"Loop stopped: {s.stop_reason}. Final config = "
                   + ("the baseline (no change was kept)." if not s.final_iteration
                      else f"iteration {s.final_iteration}."))
    sc = s.scorecard
    if sc and sc.get("by_subtype"):
        st.markdown("##### Results by case type (final)")
        st.dataframe(pd.DataFrame([{"Case type": k, "Passed": v["passed"], "Total": v["total"],
                                    "Pass rate": v["passed"] / v["total"] if v["total"] else 0}
                                   for k, v in sc["by_subtype"].items()]),
                     hide_index=True, width="stretch", column_config={
                         "Pass rate": st.column_config.ProgressColumn(min_value=0, max_value=1,
                                                                      format="percent")})
    st.markdown(f"##### Remaining failed cases ({len(s.failed)})")
    if not s.failed:
        st.success("No case failed in the final iteration. See the report's inflation note.")
    else:
        st.caption("Failure category from the optimizer's deterministic classifier. The judge "
                   "flags explain what the check found.")
    for f in s.failed:
        with st.expander(f"{f.case_id} · {f.subtype or ''} · {f.category or 'unclassified'}"):
            st.markdown(f"**Question.** {_safe_md(f.question)}")
            st.markdown(f"**Agent answer.** {_safe_md(f.answer) or '_(empty)_'}")
            st.markdown("**Judge flags.** " + (", ".join(f"`{x}`" for x in f.flags) or "–"))
            if f.evidence:
                st.caption("Classifier evidence: " + "; ".join(f.evidence[-3:]))
    if sc:
        st.caption(f"Judge model `{sc.get('judge_model')}`, agent model `{sc.get('agent_model')}`"
                   + (" — the same model, so self-preference is possible (flagged in every "
                      "scorecard)." if sc.get("same_model") else "."))


def _render_reports(s: B.RunSummary, key: str) -> None:
    labels = {"final_report.md": "Final report", "iterations.md": "Optimization log",
              "requirements.md": "Requirements", "groundability_report.md": "Groundability",
              "agent_config.md": "Agent definition", "evals.md": "Eval set"}
    options = [p for p in labels if (s.path / p).is_file()]
    if not options:
        T.empty_state("No reports yet", "Reports are written as the stages finish.")
        return
    choice = st.segmented_control("Report", options, format_func=lambda p: labels[p],
                                  default=options[0], required=True, key=f"report-{key}",
                                  label_visibility="collapsed")
    with st.container(border=True):
        st.markdown(_safe_md(B.read_artifact(s.path, choice or options[0])))


# --- Demo results -----------------------------------------------------------------------------

def demo_results_page() -> None:
    """The committed HR and procurement demos, read from their artifacts."""
    T.header("Demo results", "Real, completed, unattended runs of the full pipeline with a local "
             "qwen2.5:3b model. Every number is read from the committed artifacts in "
             "demos/<name>/run/.", eyebrow="Committed runs")
    demos = B.list_demos()
    if not demos:
        T.empty_state("No committed demos found", "Expected demos/<name>/run/ folders.")
        return
    by_label = {d.label: d for d in demos}
    choice = st.segmented_control("Demo", list(by_label), default=list(by_label)[0],
                                  required=True, key="demo_choice")
    ref = by_label[choice or list(by_label)[0]]
    render_summary(_summary_for(ref), key=ref.key)


# --- Run inspector ----------------------------------------------------------------------------

def _stage_stepper(stages: list[B.StageState]) -> None:
    for col, x in zip(st.columns(len(stages)), stages):
        with col.container(border=True, height="stretch"):
            st.markdown(f"**{x.label}**")
            T.badge(STAGE_WORD.get(x.status, x.status.upper()))
            if x.seconds is not None:
                st.caption(f"{x.seconds / 60:.1f} min · {x.llm_calls or 0} LLM calls")


def inspector_page() -> None:
    """Results for the run selected in the sidebar (demo or local run)."""
    ref = _selected_run()
    T.header("Run inspector", "Status, scores, optimizer history and artifacts of the run "
             "selected in the sidebar.", eyebrow="Inspect")
    if ref is None:
        T.empty_state("No runs yet", "Build one in the Agent factory, or add demos.")
        return
    s = _summary_for(ref)
    st.caption(f"{'Committed demo' if ref.is_demo else 'Local run'} · folder `{_where(ref)}`")
    stages, fin = B.stage_progress(ref.path)
    if any(x.status != "pending" for x in stages):
        st.markdown("##### Pipeline stages (latest attempt)")
        if ref.is_demo:
            st.caption("Demos were resumed for their last re-run, so earlier stages show as "
                       "skipped (already done).")
        _stage_stepper(stages)
    cfg = B.agent_config_path(ref.path)
    st.caption("Final agent: " + (f"available (`{cfg.name}`), open it in Chat" if cfg else
                                  "not generated yet"))
    _engineering_panels(ref)
    render_summary(s, key=ref.key)


def _engineering_panels(ref: B.RunRef) -> None:
    """Budget, observability and human-checkpoint panels (only what the run recorded)."""
    budget = B.budget_info(ref.path)
    obs = B.observability_for(ref.path)
    decisions = B.checkpoint_decisions(ref.path)
    if not (budget or obs or decisions):
        return
    with st.expander("Run telemetry: budget, LLM usage, checkpoints"):
        if budget:
            c, u = budget.get("configured", {}), budget.get("used", {})
            with st.container(horizontal=True, gap="small", vertical_alignment="center"):
                T.badge("STOPPED BY BUDGET" if budget.get("stopped_by_budget") else
                        "WITHIN BUDGET")
                st.caption(f"limits: calls {c.get('max_llm_calls') or 'none'}, minutes "
                           f"{c.get('max_minutes') or 'none'}, tokens "
                           f"{c.get('max_tokens') or 'none'}, optimizer iterations "
                           f"{c.get('max_optimizer_iterations')} · token accounting: "
                           f"{budget.get('token_accounting')}")
        if obs:
            t = obs["totals"]

            def v(x: Any) -> str:
                return "–" if x is None else str(x)

            T.metrics([
                ("LLM calls", v(t["llm_calls"]), "All stages and attempts"),
                ("Tokens", v(t["total_tokens"]), "Finished attempts (provider-reported)"),
                ("Failed calls", v(t["failed_calls"]), None),
                ("Judge calls", obs["judge"]["llm_judge_calls"], "Gray-zone LLM judge votes"),
                ("Tool calls", obs["tools"]["calls"], "In evaluation answers"),
                ("Attempts", obs["attempts"], "Pipeline starts (resumes count)"),
            ])
            if obs["per_stage"]:
                st.dataframe(pd.DataFrame([{
                    "Stage": k, "Runs": d["runs"], "Seconds": d["seconds"],
                    "LLM calls": d["llm_calls"],
                    "Tokens": None if d.get("prompt_tokens") is None else
                    d["prompt_tokens"] + d["completion_tokens"],
                    "Failed": d.get("failed_calls")} for k, d in obs["per_stage"].items()]),
                    hide_index=True, width="stretch")
            if obs["not_recorded"]:
                st.caption("Not recorded for this run: " + "; ".join(obs["not_recorded"]))
        if decisions:
            st.markdown("**Human checkpoints**")
            st.dataframe(pd.DataFrame([{
                "Checkpoint": d["name"], "Key": d["key"], "Decision": d["action"].upper(),
                "By": d["decided_by"], "Changed fields": ", ".join(d.get("changed_fields")
                                                                    or []) or "–",
                "Note": d.get("note") or "–"} for d in decisions]),
                hide_index=True, width="stretch")


# --- Factory ----------------------------------------------------------------------------------

def factory_page() -> None:
    """Brief + documents -> the existing pipeline, in a background thread, with live progress."""
    T.header("Agent factory", "Describe the agent, add its documents, and ForgeAI builds, tests "
             "and optimizes it unattended.", eyebrow="Build")
    if B.showcase_mode():
        _factory_showcase()
        return
    st.info("A full run with a local 3B model on CPU takes roughly 45–90 minutes. It runs in "
            "the background; progress appears below and in the Run inspector. Clarifying "
            "questions are answered with recorded assumptions (unattended mode).")
    exts = B.supported_extensions()
    with st.form("factory"):
        st.markdown("##### 1 · Describe the agent")
        brief = st.text_area(
            "Agent brief", height=130, label_visibility="collapsed",
            placeholder="One paragraph: who the agent serves, what it must answer from the "
                        "documents, and anything it must refuse. Example: An assistant for our "
                        "shore staff that answers leave, travel and expense policy questions, "
                        "citing the policy; it must not give legal or medical advice.")
        st.markdown("##### 2 · Add documents")
        files = st.file_uploader(
            "Documents", accept_multiple_files=True, label_visibility="collapsed",
            type=[e.lstrip(".") for e in exts],
            help="The agent answers only from these. Tables (CSV) enable the lookup tool.")
        st.caption("Supported: " + ", ".join(exts) + ". Up to 20 MB per file.")
        st.markdown("##### 3 · Configure the run")
        with st.expander("Advanced settings (defaults match the CLI)"):
            a, b, c = st.columns(3)
            eval_target = a.number_input("Eval target (cases)", 4, 60, 24)
            max_iter = b.number_input("Max optimizer iterations", 0, 3, 3)
            opt_target = c.slider("Stop at pass rate", 0.5, 1.0, 0.85, 0.05)
            d, e, f = st.columns(3)
            max_calls = d.number_input("LLM-call budget (0 = default)", 0, 5000, 0)
            max_min = e.number_input("Time budget, min (0 = default)", 0, 600, 0)
            skip_opt = f.checkbox("Skip optimization", False)
            run_id = st.text_input("Run id (optional)", placeholder="auto-generated",
                                   help="Letters, digits, '.', '_' and '-'.")
        st.markdown("##### 4 · Build")
        submitted = st.form_submit_button("Build Agent", type="primary")
    if files:
        st.caption("Selected: " + ", ".join(f"{f.name} ({f.size / 1024:.0f} KB)" for f in files))
    if submitted:
        try:
            run_dir = B.prepare_run(brief, [(f.name, f.getvalue()) for f in (files or [])],
                                    run_id=run_id.strip() or None)
            B.start_factory(run_dir, B.FactorySettings(
                eval_target=int(eval_target), max_iterations=int(max_iter),
                optimize_target=float(opt_target), max_llm_calls=int(max_calls) or None,
                max_minutes=float(max_min) or None, skip_optimize=bool(skip_opt)))
            st.session_state["factory_run"] = run_dir.name
            st.session_state["factory_started"] = time.time()
            st.success(f"Started run `{run_dir.name}`.")
        except (ValueError, RuntimeError) as exc:
            st.error(str(exc))
    rid = st.session_state.get("factory_run")
    if rid:
        _factory_progress(rid)


def _factory_showcase() -> None:
    """Read-only presentation of the factory: what it takes and does, no execution, no
    uploads accepted (nothing is stored on the public host)."""
    st.info(B.SHOWCASE_FACTORY_MSG + " This public showcase is read-only, so the Build action "
            "is disabled and no documents are accepted.", icon=":material/lock:")
    T.pipeline_strip()
    exts = B.supported_extensions()
    with st.container(border=True):
        st.markdown("##### 1 · Describe the agent")
        st.text_area("Agent brief", height=90, disabled=True, label_visibility="collapsed",
                     placeholder="One paragraph: who the agent serves, what it must answer from "
                                 "the documents, and anything it must refuse.")
        st.markdown("##### 2 · Add documents")
        st.caption("Accepted when run locally: " + ", ".join(exts)
                   + " (up to 20 MB per file). Tables (CSV) enable the lookup tool. Uploads are "
                     "disabled in the public showcase.")
        st.markdown("##### 3 · Configure the run")
        st.caption("Eval target (24), optimizer iterations (max 3), stop target (85%), LLM-call /"
                   " time / token budgets, opt-in human checkpoints.")
        st.markdown("##### 4 · Build")
        st.button("Build Agent", type="primary", disabled=True,
                  help="Disabled in the public showcase")
    st.markdown("**Run it locally**")
    st.code("ollama pull qwen2.5:3b\n"
            ".venv\\Scripts\\python -m forgeai run --brief-file brief.txt --docs docs --auto\n"
            ".venv\\Scripts\\python -m streamlit run forgeai/ui/app.py --server.address localhost",
            language="powershell")
    st.caption("The two committed demos on the Demo results page were produced exactly this way.")


@st.fragment(run_every=3)
def _factory_progress(rid: str) -> None:
    run_dir = Path(B.get_settings().runs_dir) / rid
    stages, fin = B.stage_progress(run_dir)
    running = B.is_running(rid)
    started = st.session_state.get("factory_started")
    st.markdown(f"##### Run `{rid}`")
    if fin:
        status = fin.get("status")
        (st.success if status == "completed" else st.error)(
            f"Finished: {status}" + (f" — {fin.get('error')}" if fin.get("error") else ""))
    elif running:
        cur = next((x.label for x in stages if x.status == "running"), "starting")
        mins = f" · {int((time.time() - started) // 60)} min elapsed" if started else ""
        st.info(f"Running: {cur}{mins}")
    else:
        st.warning("No worker is running for this run in this app session (it may have been "
                   "started elsewhere, or the app restarted). Resume with: "
                   f"`python -m forgeai run --run-id {rid} --auto`")
    _stage_stepper(stages)
    if fin and fin.get("budget"):
        b = fin["budget"]
        st.caption(f"Budget used: {b.get('calls')} LLM calls, {b.get('elapsed_s')} s"
                   + (f" — {b.get('reason')}" if b.get("reason") else ""))
    ready = [p for p, _ in B.KEY_ARTIFACTS if (run_dir / p).is_file()]
    if ready:
        st.caption("Artifacts available: " + ", ".join(f"`{p}`" for p in ready))
    if fin and fin.get("status") == "completed":
        if st.session_state.get("run_key") != f"run:{rid}":
            st.session_state["pending_run_key"] = f"run:{rid}"
        _link(st, "inspector", "Open the results in the Run inspector →")


# --- Chat -------------------------------------------------------------------------------------

@st.cache_resource(show_spinner=False)
def _agent(config_path: str, mtime: float) -> Any:  # mtime busts the cache on change
    return B.load_agent(Path(config_path))


def chat_page() -> None:
    """Chat with the selected run's agent through the generic runtime."""
    if B.showcase_mode():
        _chat_showcase()
        return
    T.header("Chat with an agent", "Ask the generated agent questions. Answers come from its "
             "documents through the same runtime the evals used.", eyebrow="Inspect")
    ref = _selected_run()
    if ref is None:
        T.empty_state("No runs yet", "Select a demo in the sidebar or build an agent first.")
        return
    cfg_path = B.agent_config_path(ref.path)
    if cfg_path is None:
        T.empty_state(f"{ref.label} has no agent yet",
                      "The agent appears when the generation stage finishes.")
        return
    cfg = json.loads(cfg_path.read_text("utf-8"))
    info = _system()
    ready = info["ollama_reachable"] and info["model_available"]
    with st.container(border=True):
        top = st.columns([5, 2])
        top[0].markdown(f"**{cfg.get('name')}** — {cfg.get('description', '')}")
        with top[1]:
            T.badge("READY" if ready else "UNAVAILABLE",
                    help=None if ready else "The local model is not reachable; see System status")
        m = st.columns(3)
        m[0].caption(f"Source: {'committed demo' if ref.is_demo else 'local run'} "
                     f"**{ref.label}** · `{cfg_path.name}`")
        m[1].caption(f"Model: **{info['ollama_model']}** via {info['provider']}")
        m[2].caption("Tools: " + (", ".join(f"`{t}`" for t in cfg.get("tools") or []) or "none"))
    if not ready:
        st.warning("The local model is not reachable, so the agent cannot answer right now. "
                   "Start Ollama and pull the model (see System status).")
    hist_key = f"chat:{cfg_path}"
    history: list[dict[str, Any]] = st.session_state.setdefault(hist_key, [])
    c1, c2, _ = st.columns([2, 2, 4])
    show_debug = c1.toggle("Retrieval details", False,
                           help="Passages, scores, tool calls and decision steps per answer")
    if c2.button("Reset conversation", disabled=not history):
        history.clear()
        st.rerun()
    if not history:
        _chat_welcome(ref, cfg)
    for turn in history:
        _render_turn(turn, show_debug)
    q = st.chat_input("Ask the agent a question", disabled=not ready)
    q = q or st.session_state.pop("chat_pending", None)
    if not q:
        return
    try:
        with st.spinner("Loading agent (the first load builds the document index)…"):
            agent = _agent(str(cfg_path), cfg_path.stat().st_mtime)
    except Exception as exc:  # noqa: BLE001 - AgentLoadError or index problems
        st.error(f"The agent could not be loaded: {exc}")
        return
    turn = {"role": "user", "content": q}
    _render_turn(turn, show_debug)
    prior = [{"role": t["role"], "content": t["content"]} for t in history]
    with st.chat_message("assistant", avatar=":material/smart_toy:"):
        with st.spinner("Retrieving and answering…"):
            try:
                r = B.chat_turn(agent, q, prior)
            except Exception as exc:  # noqa: BLE001 - e.g. model server down
                st.error(f"The model call failed: {exc}. Check System status.")
                return
    history.append(turn)
    history.append({"role": "assistant", "content": r["answer"], "result": r})
    st.rerun()


REFUSAL_KIND_TEXT = {
    "must_refuse_topic": "refused before any model call: the topic is on the agent's refuse "
                         "list (set by the groundability guard)",
    "soft_refusal": "the model said the documents do not cover it; the runtime turned that "
                    "into a structured refusal",
    "low_retrieval_score": "refused before any model call: no retrieved passage was relevant "
                           "enough",
    "low_question_support": "refused: too few of the question's terms appear in the retrieved "
                            "passages",
    "model": "the model itself refused, as instructed by its grounding rules",
}


def _chat_showcase() -> None:
    """Public showcase: recorded agent examples from the committed demo runs. No model call,
    nothing generated: every question, answer, verdict, source and tool call is read from the
    committed final-iteration results."""
    T.header("Recorded Agent Examples", "Real questions and answers from the completed, "
             "committed demo runs, with the judge's verdict, citations and tool calls.",
             eyebrow="Agent behaviour")
    st.info("These are recorded answers the generated agents gave during their committed "
            "evaluation runs, not live model responses. Live Chat is available in local/full "
            "mode with a configured model provider.", icon=":material/info:")
    demos = B.list_demos()
    if not demos:
        T.empty_state("No committed demos found", "Expected demos/<name>/run/ folders.")
        return
    by_label = {d.label: d for d in demos}
    sel = _selected_run()
    default = sel.label if sel is not None and sel.label in by_label else list(by_label)[0]
    choice = st.segmented_control("Demo", list(by_label), default=default, required=True,
                                  key="examples_demo")
    ref = by_label[choice or default]
    cfg_path = B.agent_config_path(ref.path)
    cfg = json.loads(cfg_path.read_text("utf-8")) if cfg_path else {}
    examples = B.recorded_examples(ref.path)
    answers = [e for e in examples if not e["refused"]]
    refusals = [e for e in examples if e["refused"]]
    with st.container(border=True):
        top = st.columns([5, 2])
        top[0].markdown(f"**{cfg.get('name', ref.label)}** — {cfg.get('description', '')}")
        with top[1]:
            T.badge("RECORDED")
        m = st.columns(3)
        m[0].caption(f"Source: committed **{ref.label}** run")
        m[1].caption("Tools: " + (", ".join(f"`{t}`" for t in cfg.get("tools") or []) or "none"))
        m[2].caption(f"Artifact: `{examples[0]['artifact'] if examples else '-'}`")
    if not examples:
        T.empty_state("No recorded examples", "This run has no judged results to show.")
        return
    st.markdown(f"##### Answered questions ({len(answers)})")
    st.caption("Cases the agent answered and the judge passed, one per source document where "
               "possible, including table lookups when the agent has tools.")
    for e in answers:
        _recorded_turn(e)
    if refusals:
        st.markdown(f"##### Refusals ({len(refusals)})")
        st.caption("Out-of-scope questions the agent correctly refused, showing the grounding "
                   "and refusal behaviour.")
        for e in refusals:
            _recorded_turn(e)
    st.caption("Selection: passed cases from the final evaluation iteration. Failed cases and "
               "their explanations are on the Demo results page (Evaluation tab).")


def _recorded_turn(e: dict[str, Any]) -> None:
    """One recorded question/answer pair with its verdict, confidence, citations and tools."""
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(_safe_md(e["question"]))
    with st.chat_message("assistant", avatar=":material/smart_toy:"):
        if e["refused"]:
            st.warning(_safe_md(e["answer"]), icon=":material/block:")
            kind = e.get("refusal_kind") or "model"
            st.caption(f"Refusal ({kind}): {REFUSAL_KIND_TEXT.get(kind, kind)}"
                       + (f" — reason: {e['refusal_reason']}" if e.get("refusal_reason") else ""))
        else:
            st.markdown(_safe_md(e["answer"]))
        with st.container(horizontal=True, gap="small", vertical_alignment="center"):
            st.badge("JUDGE: PASS" if e["passed"] else "JUDGE: FAIL",
                     color="green" if e["passed"] else "red")
            if e.get("confidence"):
                st.badge(f"confidence {e['confidence']}",
                         color=CONF_COLOR.get(str(e["confidence"]), "gray"))
            for src in e["sources"]:
                st.badge(src, icon=":material/description:", color="gray")
        if e.get("tools"):
            st.caption("Tool calls: " + "; ".join(
                f"`{t['tool']}` {t['call']} ({t['by']}"
                + (f", {t['rows']} row{'s' if t['rows'] != 1 else ''}" if t.get("rows") is not None
                   else "") + ("" if t["ok"] else ", failed") + ")" for t in e["tools"]))
        st.caption(f"Eval case `{e['case_id']}` ({e['subtype'] or e['type']}) · iteration "
                   f"{e['iteration']} · score {e['score']:.2f}"
                   if e.get("score") is not None else f"Eval case `{e['case_id']}`")


def _chat_welcome(ref: B.RunRef, cfg: dict[str, Any]) -> None:
    with st.container(border=True):
        st.markdown("**Start a conversation**")
        topics = cfg.get("answer_topics") or []
        st.caption("This agent answers from its documents" + (
            f" about: {', '.join(topics[:8])}{'…' if len(topics) > 8 else ''}." if topics
            else ".") + " It refuses questions the documents cannot support, and says why.")
        qs = B.suggested_questions(ref.path)
        if qs:
            st.caption("Suggested questions (eval questions this agent answered correctly):")
            for i in range(0, len(qs), 2):
                for col, q in zip(st.columns(2), qs[i:i + 2]):
                    if col.button(q, key=f"sugg-{ref.key}-{q}", width="stretch"):
                        st.session_state["chat_pending"] = q
                        st.rerun()


def _render_turn(turn: dict[str, Any], show_debug: bool) -> None:
    if turn["role"] == "user":
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(_safe_md(turn["content"]))
        return
    r = turn.get("result") or {}
    with st.chat_message("assistant", avatar=":material/smart_toy:"):
        if r.get("refused"):
            st.warning(_safe_md(turn["content"]), icon=":material/block:")
            st.caption(f"Refused ({r.get('refusal_kind') or 'model'}): "
                       f"{r.get('refusal_reason') or 'no reason given'}")
        else:
            st.markdown(_safe_md(turn["content"]))
        with st.container(horizontal=True, gap="small", vertical_alignment="center"):
            if r.get("confidence"):
                st.badge(f"confidence {r['confidence']}",
                         color=CONF_COLOR.get(str(r["confidence"]), "gray"))
            for src in r.get("sources") or []:
                st.badge(src, icon=":material/description:", color="gray")
            if r and not r.get("citations_verified", True):
                st.badge("citations not verified", color="red")
        if show_debug and r.get("debug"):
            d = r["debug"]
            with st.expander("Retrieval and decision details"):
                st.caption(f"Best retrieval score {d['best_score']:.2f} · {d['llm_calls']} LLM "
                           f"call(s) · {d['latency_ms'] / 1000:.1f} s"
                           + (f" · fallback {d['fallback']}" if d.get("fallback") else ""))
                st.markdown("**Decision steps**")
                _bullets(d["steps"])
                if d["tool_calls"]:
                    st.markdown("**Tool calls**")
                    st.dataframe(pd.DataFrame(d["tool_calls"]), hide_index=True,
                                 width="stretch")
                st.markdown("**Retrieved passages**")
                st.dataframe(pd.DataFrame(d["retrieved"]), hide_index=True, width="stretch",
                             column_config={"score": st.column_config.ProgressColumn(
                                 min_value=0, max_value=1, format="%.2f")})
                for w in d.get("warnings", []):
                    st.caption(f"warning: {w}")


# --- Compare runs ---------------------------------------------------------------------------

def compare_page() -> None:
    """Two runs side by side; per-case changes only when they share an eval set."""
    T.header("Compare runs", "Headline results and configuration differences of two runs. "
             "Per-case changes are shown only when both were judged on the same eval set.",
             eyebrow="Inspect")
    runs = _runs()
    if len(runs) < 2:
        T.empty_state("Need two runs", "Commit or build at least two runs to compare.")
        return
    keys = [r.key for r in runs]
    labels = {r.key: (r.label if r.is_demo else f"Run · {r.label}") for r in runs}
    a_col, b_col = st.columns(2)
    a = a_col.selectbox("Baseline (A)", keys, index=0, format_func=lambda k: labels[k],
                        key="cmp_a")
    b = b_col.selectbox("Candidate (B)", keys, index=1, format_func=lambda k: labels[k],
                        key="cmp_b")
    if a == b:
        st.info("Pick two different runs.")
        return
    by = {r.key: r for r in runs}
    c = _comparison(str(by[a].path), str(by[b].path))
    A, Bd = c["a"], c["b"]

    def pct(x: Any) -> str:
        return _pct(x) if isinstance(x, float) else "–"

    st.dataframe(pd.DataFrame([
        {"": "Agent", "A": A["agent"], "B": Bd["agent"]},
        {"": "Status", "A": A["status"], "B": Bd["status"]},
        {"": "Eval cases", "A": A["eval_cases"], "B": Bd["eval_cases"]},
        {"": "Passed", "A": f"{A['passed']}/{A['total']}" if A["total"] else "–",
         "B": f"{Bd['passed']}/{Bd['total']}" if Bd["total"] else "–"},
        {"": "Pass rate", "A": pct(A["pass_rate"]), "B": pct(Bd["pass_rate"])},
        {"": "Mean score", "A": A["mean_score"], "B": Bd["mean_score"]},
        {"": "Optimizer iterations", "A": A["iterations"], "B": Bd["iterations"]},
        {"": "Tools", "A": ", ".join(A["tools"]) or "none",
         "B": ", ".join(Bd["tools"]) or "none"},
    ]).astype(str), hide_index=True, width="stretch")
    st.markdown("##### Configuration differences (A → B)")
    if c["config_diff"]:
        st.markdown("\n".join(f"- `{d}`" for d in c["config_diff"][:40]))
    else:
        st.caption("No differences in the compared configuration fields.")
    st.markdown("##### Per-case changes")
    if not c["compatible"]:
        st.warning(f"Not comparable case by case: {c['compatibility']}. Pass rates on "
                   "different eval sets measure different things, so no fixed / regressed "
                   "cases are shown.")
        return
    r = c["regression"]
    s = r["summary"]
    st.caption(c["compatibility"])
    T.metrics([("Fixed", len(s["fixed"]), ", ".join(s["fixed"]) or None),
               ("Regressed", len(s["regressed"]), ", ".join(s["regressed"]) or None),
               ("Unchanged", len(s["unchanged_pass"]) + len(s["unchanged_fail"]), None),
               ("Score delta", f"{s['mean_score_delta']:+.3f}", "Mean score B − A")])
    with st.container(horizontal=True, gap="small", vertical_alignment="center"):
        T.badge("ACCEPTED" if r["verdict"]["accept"] else "REVERTED",
                help=r["verdict"]["policy"])
        st.caption(f"Regression policy verdict for B over A: {r['verdict']['reason']}")


@st.cache_data(show_spinner=False, ttl=30)
def _comparison(a: str, b: str) -> dict[str, Any]:
    return B.compare_run_dirs(Path(a), Path(b))


# --- Artifact explorer ------------------------------------------------------------------------

def artifacts_page() -> None:
    """Browse the selected run's text artifacts (confined to that run folder)."""
    T.header("Artifact explorer", "Every text artifact the pipeline wrote for the selected run, "
             "grouped by stage. Only files inside that run folder can be opened.",
             eyebrow="Inspect")
    ref = _selected_run()
    if ref is None:
        T.empty_state("No runs yet", "Select a demo in the sidebar or build an agent first.")
        return
    groups = B.grouped_artifacts(ref.path)
    if not groups:
        T.empty_state("No artifacts yet", "Artifacts appear as the pipeline stages finish.")
        return
    total = sum(len(v) for v in groups.values())
    st.caption(f"{ref.label} · {total} text artifacts")
    cat = st.segmented_control("Category", list(groups), default=list(groups)[0], required=True,
                               format_func=lambda c: f"{c} ({len(groups[c])})",
                               key=f"art-cat-{ref.key}", label_visibility="collapsed")
    files = groups[cat or list(groups)[0]]
    labels = dict(B.KEY_ARTIFACTS)
    choice = files[0] if len(files) == 1 else st.selectbox(
        "File", files, format_func=lambda p: f"{labels[p]} — {p}" if p in labels else p,
        key=f"art-file-{ref.key}-{cat}")
    try:
        text = B.read_artifact(ref.path, choice)
    except B.ArtifactError as exc:
        st.error(str(exc))
        return
    with st.container(border=True):
        h = st.columns([5, 1])
        h[0].markdown(f"**{labels.get(choice, Path(choice).name)}**  \n`{choice}` · "
                      f"{len(text.encode('utf-8')) / 1024:.1f} KB")
        h[1].download_button("Download", text, file_name=Path(choice).name, width="stretch")
        if choice.endswith(".md"):
            st.markdown(_safe_md(text))
        elif choice.endswith(".json"):
            try:
                st.json(json.loads(text), expanded=1)
            except json.JSONDecodeError:
                st.code(text)
        else:
            st.code(text[:200_000], language=None, wrap_lines=True)


# --- System (showcase) -----------------------------------------------------------------------

def _system_showcase() -> None:
    demos = B.list_demos()
    chk = B.checklist_status()
    done = all(_summary_for(d).status == "completed" for d in demos) and bool(demos)
    T.metrics([
        ("Mode", "Showcase", "FORGEAI_SHOWCASE_MODE=true: read-only public demo"),
        ("Model runtime", "Not needed", "Pages read committed artifacts; no model is called"),
        ("Factory", "Disabled", B.SHOWCASE_FACTORY_MSG),
        ("Live chat", "Disabled", B.SHOWCASE_CHAT_MSG),
    ], card_width=180)
    rows = [
        ("Mode", "PUBLIC SHOWCASE", "read-only demo of committed ForgeAI runs"),
        ("Model runtime", "NOT REQUIRED", "nothing on these pages calls a model"),
        ("Factory execution", "DISABLED", B.SHOWCASE_FACTORY_MSG),
        ("Live chat", "DISABLED", "requires a configured model provider; recorded evaluation "
                                  "answers are shown instead"),
        ("Committed demos", "AVAILABLE" if done else "PARTIAL",
         ", ".join(d.label for d in demos) or "none"),
        ("Documented tests", "", f"{chk['tests_passed']} passing (docs/REQUIREMENTS_CHECKLIST.md)"
         if chk["tests_passed"] else "–"),
        ("Full mode", "", "run locally without FORGEAI_SHOWCASE_MODE (see README)"),
    ]
    with st.container(border=True):
        for name, status, detail in rows:
            c = st.columns([2, 2, 5])
            c[0].markdown(f"**{name}**")
            with c[1]:
                if status:
                    T.badge(status)
            c[2].markdown(detail)


# --- System -----------------------------------------------------------------------------------

def system_page() -> None:
    """Model/provider configuration and local model availability (no secrets)."""
    T.header("System status", "Runtime configuration and availability. No credential values "
             "are shown.", eyebrow="Inspect")
    if B.showcase_mode():
        _system_showcase()
        return
    info = B.system_status()
    _system.clear()
    demos, local = B.list_demos(), B.list_local_runs()
    T.metrics([
        ("ForgeAI", "Ready", "UI backend loaded; artifacts readable"),
        ("LLM provider", info["provider"], None),
        ("Ollama server", "Reachable" if info["ollama_reachable"] else "Not reachable",
         info["ollama_url"]),
        ("Model", info["ollama_model"],
         "pulled and available" if info["model_available"] else "not found in Ollama"),
    ], card_width=180)
    if not info["ollama_reachable"] or not info["model_available"]:
        st.warning("Chat and new factory runs need a running Ollama server with the model "
                   f"pulled (`ollama pull {info['ollama_model']}`). Demo results do not.")
    ref = _selected_run()
    chk = B.checklist_status()
    rows = [
        ("Model availability", "AVAILABLE" if info["model_available"] else "UNAVAILABLE",
         info["ollama_model"]),
        ("Judge model", "", info["judge"]),
        ("Eval decoding", "", f"temperature {info['eval_decoding']['temperature']}, seed "
                              f"{info['eval_decoding']['seed']}"),
        ("Cloud API key", "", "configured" if info["cloud_key_configured"] else "not configured"),
        ("Committed demos", "COMPLETED" if demos and all(
            _summary_for(d).status == "completed" for d in demos) else "PARTIAL",
         ", ".join(d.label for d in demos) or "none"),
        ("Local runs", "", f"{len(local)} under runs/"),
        ("Selected run", "", f"{ref.label} (`{_where(ref)}`)" if ref else "none"),
        ("Documented tests", "", f"{chk['tests_passed']} passing (docs/REQUIREMENTS_CHECKLIST.md)"
         if chk["tests_passed"] else "–"),
    ]
    with st.container(border=True):
        for name, status, detail in rows:
            c = st.columns([2, 2, 5])
            c[0].markdown(f"**{name}**")
            with c[1]:
                if status:
                    T.badge(status)
            c[2].markdown(detail)
