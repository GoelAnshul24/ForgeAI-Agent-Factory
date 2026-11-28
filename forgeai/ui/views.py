"""Streamlit pages for the ForgeAI UI. All data comes from `forgeai.ui.backend`."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from forgeai.ui import backend as B

PAGES: dict[str, Any] = {}  # name -> st.Page, filled by app.py (for page links)
TAGLINE = "Turn a brief and a folder of documents into a grounded, evaluated and optimized AI agent."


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
    marker = ref.path / "iterations.json"
    mtime = max((p.stat().st_mtime for p in (marker, ref.path / "final_report.md",
                                             ref.path / "evals.json") if p.is_file()),
                default=0.0)
    return _summary(str(ref.path), mtime)


def sidebar() -> None:
    """Brand + the run selector shared by Inspector, Chat and Artifacts."""
    with st.sidebar:
        st.markdown("### ForgeAI")
        st.caption("The Agent That Builds Agents")
        runs = _runs()
        pending = st.session_state.pop("pending_run_key", None)
        if pending and pending in {r.key for r in runs}:
            st.session_state["run_key"] = pending
        if runs:
            keys = [r.key for r in runs]
            labels = {r.key: (r.label if r.is_demo else f"Run · {r.label}") for r in runs}
            _selected_run()  # makes sure run_key holds a valid key before the widget exists
            st.selectbox("Selected run", keys,
                         format_func=lambda k: labels[k], key="run_key",
                         help="Used by Run inspector, Chat and Artifact explorer. Demos are "
                              "committed, completed runs; local runs live under runs/.")
        st.divider()
        st.caption("Results are read from run artifacts on disk; nothing here edits them.")


def _flow_chart() -> None:
    dot = """
    digraph {
      rankdir=LR; bgcolor="transparent";
      node [shape=box, style="rounded,filled", fillcolor="#f2f4f7", color="#98a2b3",
            fontname="Helvetica", fontsize=11];
      edge [color="#98a2b3"];
      in [label="Brief +\\nDocuments", fillcolor="#e0eaff"];
      a [label="Intake"]; b [label="Groundability"]; c [label="Agent\\ngeneration"];
      d [label="Eval\\ngeneration"]; e [label="Judge"]; f [label="Optimizer\\n(max 3)"];
      out [label="Final agent\\n+ report", fillcolor="#dcfae6"];
      in -> a -> b -> c -> d -> e -> f -> out; f -> e [style=dashed, label=" re-evaluate",
      fontsize=9, fontcolor="#98a2b3"];
    }"""
    st.graphviz_chart(dot, width="stretch")


# --- Overview ---------------------------------------------------------------------------------

def overview_page() -> None:
    """What ForgeAI does, the pipeline, capability evidence, navigation."""
    st.title("ForgeAI")
    st.markdown(f"**The Agent That Builds Agents.** {TAGLINE}")
    _flow_chart()
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**1. Understand the request**")
        st.caption("Asks up to 5 clarifying questions, writes structured requirements, and "
                   "flags topics the documents cannot support before anything is built.")
    with c2:
        st.markdown("**2. Build and test**")
        st.caption("Generates a declarative agent (prompt, retrieval, tools, output contract) "
                   "and its own eval set, then judges every answer.")
    with c3:
        st.markdown("**3. Improve honestly**")
        st.caption("Classifies failures, applies one targeted fix per iteration, keeps it "
                   "only on a measured gain, and reports what still fails.")

    st.subheader("Core capabilities, with evidence")
    demos = B.list_demos()
    st.caption("Each row checks that the capability's artifacts exist in the committed demo "
               "runs (read from disk now).")
    rows = B.capability_evidence(demos)
    st.dataframe(pd.DataFrame([{
        "Capability": r["capability"], "What it does": r["what"],
        "Evidence artifact": r["evidence"],
        "Status": ("present in all demos" if r["ok"] else
                   ("present in " + ", ".join(r["present_in"]) if r["present_in"] else "missing")),
    } for r in rows]), hide_index=True, width="stretch")
    st.caption("Plus: a 4-tool registry (csv_lookup, calculator, weather, current_date), "
               "a chat runtime, a CLI and a REST API.")

    st.subheader("Committed demo runs")
    cols = st.columns(max(1, len(demos)))
    for col, ref in zip(cols, demos):
        s = _summary_for(ref)
        sc = s.scorecard
        with col:
            with st.container(border=True):
                st.markdown(f"**{ref.label}** · {s.agent_name or ''}")
                m1, m2, m3 = st.columns(3)
                m1.metric("Eval cases", s.eval_count or "–")
                m2.metric("Final pass rate", _pct(B.pass_rate(sc)),
                          help=f"{sc['passed']}/{sc['total']}" if sc else None)
                m3.metric("Iterations tried", len(s.iterations))
                st.caption("Tools: " + (", ".join(s.tools) or "none"))
    st.divider()
    l1, l2, l3 = st.columns(3)
    _link(l1, "demos", "Explore the demo results →")
    _link(l2, "factory", "Build a new agent →")
    _link(l3, "chat", "Chat with a generated agent →")


def _link(where: Any, page: str, label: str) -> None:
    if page in PAGES:
        where.page_link(PAGES[page], label=label)


# --- Results rendering (shared by Demo results and Run inspector) ----------------------------

def render_summary(s: B.RunSummary, key: str) -> None:
    """Metrics, requirements, configuration, evaluation and reports for one run."""
    sc = s.scorecard
    base = s.baseline
    st.caption(f"Run status: **{s.status}**")
    c = st.columns(6)
    c[0].metric("Eval cases", s.eval_count if s.eval_count is not None else "–")
    c[1].metric("Passed", f"{sc['passed']}/{sc['total']}" if sc else "–")
    gain = (B.pass_rate(sc) or 0) - (B.pass_rate(base) or 0) if sc and base else 0.0
    c[2].metric("Final pass rate", _pct(B.pass_rate(sc)),
                delta=f"{gain:+.0%} vs baseline" if abs(gain) > 1e-9 else None)
    c[3].metric("Baseline pass rate", _pct(B.pass_rate(base)))
    c[4].metric("Mean score", f"{sc['mean_score']:.2f}" if sc and sc.get("mean_score") is not None
                else "–")
    c[5].metric("Optimizer iterations", len(s.iterations))
    if sc and B.pass_rate(sc) is not None and B.pass_rate(sc) >= 0.85:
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


def _bullets(items: list[str]) -> None:
    st.markdown("\n".join(f"- {i}" for i in items) if items else "_none_")


def _render_requirements(s: B.RunSummary) -> None:
    r = s.requirements
    if not r:
        st.info("No requirements yet.")
        return
    if s.brief:
        with st.expander("Brief", expanded=False):
            st.write(s.brief)
    a, b = st.columns(2)
    with a:
        st.markdown(f"**Scope:** {r.get('scope', '')}")
        st.markdown(f"**Audience:** {r.get('audience', '')}  \n**Tone:** {r.get('tone', '')}")
        st.markdown("**Must answer**")
        _bullets(r.get("must_answer_topics", []))
    with b:
        st.markdown("**Must refuse**")
        reasons = r.get("refuse_reasons") or {}
        _bullets([f"{t}" + (f" — _{reasons[t]}_" if reasons.get(t) else "")
                  for t in r.get("must_refuse_topics", [])])
        if r.get("assumptions"):
            st.markdown("**Assumptions (unattended mode)**")
            _bullets(r["assumptions"])
    g = s.groundability
    if g:
        st.markdown("**Groundability guard**")
        topics = g.get("topics", [])
        if topics:
            st.dataframe(pd.DataFrame([{
                "Topic": t.get("topic"), "Verdict": t.get("verdict"),
                "Max similarity": round(t.get("max_score") or 0, 2),
                "Term coverage": round(t.get("lexical_coverage") or 0, 2),
                "Action": t.get("action"),
            } for t in topics]), hide_index=True, width="stretch")
        for w in g.get("warnings", []):
            st.warning(w)
        if g.get("dropped_refusals"):
            st.caption("Assumed refusals dropped because the documents cover them: "
                       + ", ".join(map(str, g["dropped_refusals"])))
        if g.get("restored_topics"):
            st.caption("Requested subjects restored by the completeness check: "
                       + ", ".join(map(str, g["restored_topics"])))
    qa = r.get("clarifying_qa") or []
    if qa:
        with st.expander(f"Clarifying questions ({len(qa)})"):
            for q in qa:
                st.markdown(f"**Q:** {q.get('question')}  \n**A:** {q.get('answer')} "
                            f"_({q.get('source', '')})_")


def _render_config(s: B.RunSummary) -> None:
    cfg = s.config
    if not cfg:
        st.info("No agent configuration yet.")
        return
    st.caption(("Final accepted config (final_agent_config.json)" if s.config_is_final else
                "Generated config (agent_config.json); the optimizer has not finished")
               + f" · version {cfg.get('version')}")
    st.markdown(f"**{cfg.get('name')}** — {cfg.get('description', '')}")
    st.markdown("**Tools**")
    dec = s.tool_decisions
    if dec:
        st.dataframe(pd.DataFrame([{"Tool": d.get("tool"),
                                    "Decision": "attached" if d.get("attached") else "rejected",
                                    "Reason": d.get("reason")} for d in dec]),
                     hide_index=True, width="stretch")
    else:
        st.write(", ".join(s.tools) or "none")
    a, b, c = st.columns(3)
    ch, rt = cfg.get("chunking", {}), cfg.get("retrieval", {})
    with a:
        st.markdown("**Chunking**")
        st.markdown(f"- strategy: `{ch.get('strategy')}`\n- size: {ch.get('chunk_size')}\n"
                    f"- overlap: {ch.get('chunk_overlap')}")
    with b:
        st.markdown("**Retrieval**")
        st.markdown(f"- top_k: {rt.get('top_k')}\n- similarity floor: "
                    f"{rt.get('similarity_threshold')}\n- keyword query: "
                    f"{rt.get('keyword_query', False)}")
    rp = cfg.get("refusal_policy", {})
    with c:
        st.markdown("**Refusal policy**")
        st.markdown(f"- min top score: {rp.get('min_top_score')}\n- min question coverage: "
                    f"{rp.get('min_question_coverage', 0)}\n- refuse topics: "
                    f"{len(rp.get('refuse_topics', []))} "
                    f"({len(rp.get('absolute_refuse_topics', []))} absolute)")
    oc = cfg.get("output_contract", {})
    st.markdown(f"**Output contract:** {oc.get('format', 'json')} with fields "
                f"`{', '.join(oc.get('fields', []))}`; citations "
                f"{'required' if oc.get('require_citations') else 'optional'}; max "
                f"{oc.get('max_answer_words')} words")
    with st.expander("System prompt"):
        st.code(cfg.get("system_prompt", ""), language="markdown", wrap_lines=True)
    with st.expander("Full config (JSON)"):
        st.json(cfg, expanded=False)


def _render_evaluation(s: B.RunSummary) -> None:
    if not s.baseline:
        st.info("No evaluation yet.")
        return
    if s.decoding:
        st.caption(f"Agent decoding during evals: temperature {s.decoding.get('temperature')}, "
                   f"seed {s.decoding.get('seed')}"
                   + ("; flipped cases re-checked under both configs" if s.recheck else ""))
    rows = [{"Step": "Baseline (iter 0)", "Change": "generated agent",
             "Pass rate": _pct(B.pass_rate(s.baseline)),
             "Mean": s.baseline.get("mean_score"), "Fixed": "", "Regressions": "",
             "Unstable": "", "Decision": "baseline"}]
    for it in s.iterations:
        rows.append({"Step": f"Iteration {it.iteration}", "Change": it.operator, "Pass rate": f"{_pct(it.pass_before)} → "
                     f"{_pct(it.pass_after)}", "Mean": it.mean_after,
                     "Fixed": ", ".join(it.fixed), "Regressions": ", ".join(it.regressions),
                     "Unstable": ", ".join(it.unstable),
                     "Decision": "accepted" if it.accepted else "reverted"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if s.stop_reason:
        st.caption(f"Loop stopped: {s.stop_reason}. Final config = "
                   + ("baseline (no change kept)" if not s.final_iteration
                      else f"iteration {s.final_iteration}"))
    for it in s.iterations:
        with st.expander(f"Iteration {it.iteration} · {it.operator} · "
                         f"{'accepted' if it.accepted else 'reverted'}"):
            st.markdown(f"**Targeted category:** {it.category}  \n**Change:** {it.what_changed}"
                        f"  \n**Decision:** {it.decision}")
    sc = s.scorecard
    if sc and sc.get("by_subtype"):
        st.markdown("**Results by case type (final)**")
        st.dataframe(pd.DataFrame([{"Type": k, "Passed": v["passed"], "Total": v["total"]}
                                   for k, v in sc["by_subtype"].items()]),
                     hide_index=True, width="stretch")
    st.markdown(f"**Remaining failed cases ({len(s.failed)})**")
    if not s.failed:
        st.success("No case failed in the final iteration (see the report's inflation note).")
    for f in s.failed:
        with st.expander(f"{f.case_id} · {f.subtype or ''} · {f.category or 'unclassified'}"):
            st.markdown(f"**Question:** {f.question}")
            st.markdown(f"**Agent answer:** {f.answer or '_(empty)_'}")
            st.markdown(f"**Judge flags:** {', '.join(f.flags) or '-'}")
            if f.evidence:
                st.caption("Classifier evidence: " + "; ".join(f.evidence[-3:]))
    if sc:
        st.caption(f"Judge model `{sc.get('judge_model')}`, agent model `{sc.get('agent_model')}`"
                   + (" — same model (self-preference risk, flagged)" if sc.get("same_model")
                      else ""))


def _render_reports(s: B.RunSummary, key: str) -> None:
    options = [p for p in ("final_report.md", "iterations.md", "requirements.md",
                           "groundability_report.md", "agent_config.md", "evals.md")
               if (s.path / p).is_file()]
    if not options:
        st.info("No reports yet.")
        return
    choice = st.radio("Report", options, horizontal=True, key=f"report-{key}",
                      label_visibility="collapsed")
    st.markdown(_safe_md(B.read_artifact(s.path, choice)))


def _safe_md(text: str) -> str:
    """Escape '$' so Streamlit does not render prices as LaTeX."""
    return text.replace("$", "\\$")


# --- Demo results -----------------------------------------------------------------------------

def demo_results_page() -> None:
    """The committed HR and procurement demos, read from their artifacts."""
    st.title("Demo results")
    st.caption("Real, completed, unattended runs of the full pipeline with a local "
               "qwen2.5:3b model. Every number below is read from the committed artifacts in "
               "demos/<name>/run/.")
    demos = B.list_demos()
    if not demos:
        st.error("No committed demos found under demos/.")
        return
    tabs = st.tabs([d.label for d in demos])
    for tab, ref in zip(tabs, demos):
        with tab:
            s = _summary_for(ref)
            st.markdown(f"**Agent:** {s.agent_name} · **run id:** `{s.run_id}` · "
                        f"**tools:** {', '.join(s.tools) or 'none'}")
            render_summary(s, key=ref.key)


# --- Run inspector ----------------------------------------------------------------------------

def inspector_page() -> None:
    """Results for the run selected in the sidebar (demo or local run)."""
    ref = _selected_run()
    st.title("Run inspector")
    if ref is None:
        st.info("No runs yet. Build one in the Agent factory, or add demos.")
        return
    s = _summary_for(ref)
    st.caption(f"{'Committed demo' if ref.is_demo else 'Local run'} · `{ref.path.name}` · "
               f"agent {s.agent_name or '(not generated yet)'}")
    if not ref.is_demo:
        stages, fin = B.stage_progress(ref.path)
        if any(st_.status != "pending" for st_ in stages):
            with st.expander("Pipeline stages", expanded=s.status != "completed"):
                _stage_table(stages, fin)
    render_summary(s, key=ref.key)


# --- Factory ----------------------------------------------------------------------------------

def factory_page() -> None:
    """Brief + documents -> the existing pipeline, in a background thread, with live progress."""
    st.title("Agent factory")
    st.caption("Runs the full pipeline unattended (clarifying questions are answered with "
               "recorded assumptions). With a local 3B model on CPU a full run takes roughly "
               "45–90 minutes; progress appears below and on the Run inspector.")
    exts = B.supported_extensions()
    with st.form("factory"):
        brief = st.text_area("Agent brief", height=140, placeholder=(
            "One paragraph: who the agent serves, what it must answer from the documents, "
            "and anything it must refuse."))
        files = st.file_uploader("Documents", accept_multiple_files=True,
                                 type=[e.lstrip(".") for e in exts],
                                 help="Supported: " + ", ".join(exts))
        with st.expander("Advanced settings"):
            a, b, c = st.columns(3)
            eval_target = a.number_input("Eval target (cases)", 4, 60, 24)
            max_iter = b.number_input("Max optimizer iterations", 0, 3, 3)
            opt_target = c.slider("Stop when pass rate reaches", 0.5, 1.0, 0.85, 0.05)
            d, e, f = st.columns(3)
            max_calls = d.number_input("LLM-call budget (0 = default)", 0, 5000, 0)
            max_min = e.number_input("Time budget, minutes (0 = default)", 0, 600, 0)
            skip_opt = f.checkbox("Skip optimization", False)
            run_id = st.text_input("Run id (optional)", placeholder="auto-generated",
                                   help="Letters, digits, '.', '_' and '-'.")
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


@st.fragment(run_every=3)
def _factory_progress(rid: str) -> None:
    run_dir = Path(B.get_settings().runs_dir) / rid
    stages, fin = B.stage_progress(run_dir)
    running = B.is_running(rid)
    started = st.session_state.get("factory_started")
    elapsed = f" · {int((time.time() - started) // 60)} min elapsed" if started and running else ""
    st.subheader(f"Run `{rid}`")
    if fin:
        status = fin.get("status")
        (st.success if status == "completed" else st.error)(
            f"Finished: {status}" + (f" — {fin.get('error')}" if fin.get("error") else ""))
    elif running:
        cur = next((x.label for x in stages if x.status == "running"), "starting")
        st.info(f"Running: {cur}{elapsed}")
    else:
        st.warning("No worker is running for this run in this app session (it may have been "
                   "started elsewhere, or the app restarted). Resume with: "
                   f"`python -m forgeai run --run-id {rid} --auto`")
    _stage_table(stages, fin)
    ready = [p for p, _ in B.KEY_ARTIFACTS if (run_dir / p).is_file()]
    if ready:
        st.caption("Artifacts available: " + ", ".join(ready))
    if fin and fin.get("status") == "completed":
        if st.session_state.get("run_key") != f"run:{rid}":
            st.session_state["pending_run_key"] = f"run:{rid}"
        _link(st, "inspector", "Open the results in the Run inspector →")


def _stage_table(stages: list[B.StageState], fin: dict[str, Any] | None) -> None:
    icon = {"done": "✓ done", "running": "… running", "skipped": "↷ skipped",
            "failed": "✗ failed", "pending": "· pending"}
    st.dataframe(pd.DataFrame([{
        "Stage": x.label, "Status": icon.get(x.status, x.status),
        "Seconds": None if x.seconds is None else round(x.seconds),
        "LLM calls": x.llm_calls, "Details": x.detail,
    } for x in stages]), hide_index=True, width="stretch")
    if fin and fin.get("budget"):
        b = fin["budget"]
        st.caption(f"Budget used: {b.get('calls')} LLM calls, {b.get('elapsed_s')} s"
                   + (f" — {b.get('reason')}" if b.get("reason") else ""))


# --- Chat -------------------------------------------------------------------------------------

@st.cache_resource(show_spinner=False)
def _agent(config_path: str, mtime: float) -> Any:  # mtime busts the cache on change
    return B.load_agent(Path(config_path))


def chat_page() -> None:
    """Chat with the selected run's agent through the generic runtime."""
    st.title("Chat with an agent")
    ref = _selected_run()
    if ref is None:
        st.info("No runs yet.")
        return
    cfg_path = B.agent_config_path(ref.path)
    if cfg_path is None:
        st.info(f"{ref.label} has no agent config yet.")
        return
    cfg = json.loads(cfg_path.read_text("utf-8"))
    top = st.columns([3, 1])
    top[0].caption(f"Agent **{cfg.get('name')}** from {ref.label} · `{cfg_path.name}` · tools: "
                   f"{', '.join(cfg.get('tools') or []) or 'none'}. Answers come from the local "
                   "model; each takes several seconds on CPU.")
    show_debug = top[1].toggle("Show retrieval details", False)
    hist_key = f"chat:{cfg_path}"
    history: list[dict[str, Any]] = st.session_state.setdefault(hist_key, [])
    if top[1].button("Reset conversation"):
        history.clear()
    try:
        with st.spinner("Loading agent (first load builds the document index)…"):
            agent = _agent(str(cfg_path), cfg_path.stat().st_mtime)
    except Exception as exc:  # noqa: BLE001 - AgentLoadError or index problems
        st.error(f"The agent could not be loaded: {exc}")
        return
    for w in getattr(agent, "load_warnings", []) or []:
        st.caption(f"Note: {w}")
    for turn in history:
        _render_turn(turn, show_debug)
    q = st.chat_input("Ask the agent a question")
    if q:
        turn = {"role": "user", "content": q}
        _render_turn(turn, show_debug)
        prior = [{"role": t["role"], "content": t["content"]} for t in history]
        with st.chat_message("assistant"):
            with st.spinner("Thinking…"):
                try:
                    r = B.chat_turn(agent, q, prior)
                except Exception as exc:  # noqa: BLE001 - e.g. model server down
                    st.error(f"The model call failed: {exc}. Check System status.")
                    return
        history.append(turn)
        history.append({"role": "assistant", "content": r["answer"], "result": r})
        st.rerun()


def _render_turn(turn: dict[str, Any], show_debug: bool) -> None:
    with st.chat_message(turn["role"]):
        if turn["role"] == "user":
            st.markdown(_safe_md(turn["content"]))
            return
        r = turn.get("result") or {}
        if r.get("refused"):
            st.warning(_safe_md(turn["content"]))
            st.caption(f"Refused ({r.get('refusal_kind') or 'model'}): "
                       f"{r.get('refusal_reason') or ''}")
        else:
            st.markdown(_safe_md(turn["content"]))
        meta = [f"confidence: {r.get('confidence')}"] if r.get("confidence") else []
        if r.get("sources"):
            meta.append("sources: " + ", ".join(r["sources"]))
        if r and not r.get("citations_verified", True):
            meta.append("citations NOT verified")
        if meta:
            st.caption(" · ".join(meta))
        if show_debug and r.get("debug"):
            d = r["debug"]
            with st.expander("Retrieval and decision details"):
                st.caption(f"Best retrieval score {d['best_score']:.2f} · {d['llm_calls']} LLM "
                           f"call(s) · {d['latency_ms']} ms" + (f" · fallback {d['fallback']}"
                                                                if d.get("fallback") else ""))
                st.markdown("**Decision steps**")
                _bullets(d["steps"])
                if d["tool_calls"]:
                    st.markdown("**Tool calls**")
                    st.dataframe(pd.DataFrame(d["tool_calls"]), hide_index=True,
                                 width="stretch")
                st.markdown("**Retrieved passages**")
                st.dataframe(pd.DataFrame(d["retrieved"]), hide_index=True,
                             width="stretch")
                for w in d.get("warnings", []):
                    st.caption(f"warning: {w}")


# --- Artifact explorer ------------------------------------------------------------------------

def artifacts_page() -> None:
    """Browse the selected run's text artifacts (confined to that run folder)."""
    st.title("Artifact explorer")
    ref = _selected_run()
    if ref is None:
        st.info("No runs yet.")
        return
    files = B.list_artifacts(ref.path)
    if not files:
        st.info("This run has no artifacts yet.")
        return
    labels = dict(B.KEY_ARTIFACTS)
    st.caption(f"{ref.label} · {len(files)} text artifacts. Only files inside this run folder "
               "can be opened.")
    choice = st.selectbox("Artifact", files,
                          format_func=lambda p: f"{labels[p]} — {p}" if p in labels else p)
    try:
        text = B.read_artifact(ref.path, choice)
    except B.ArtifactError as exc:
        st.error(str(exc))
        return
    st.download_button("Download", text, file_name=Path(choice).name)
    if choice.endswith(".md"):
        st.markdown(_safe_md(text))
    elif choice.endswith(".json"):
        try:
            st.json(json.loads(text), expanded=1)
        except json.JSONDecodeError:
            st.code(text)
    else:
        st.code(text[:200_000], language=None, wrap_lines=True)


# --- System -----------------------------------------------------------------------------------

def system_page() -> None:
    """Model/provider configuration and local model availability (no secrets)."""
    st.title("System status")
    info = B.system_status()
    a, b, c = st.columns(3)
    a.metric("LLM provider", info["provider"])
    b.metric("Ollama server", "reachable" if info["ollama_reachable"] else "not reachable")
    c.metric(f"Model {info['ollama_model']}", "available" if info["model_available"] else
             "not found")
    if not info["ollama_reachable"]:
        st.warning("Chat and new factory runs need a running Ollama server with the model "
                   "pulled (`ollama pull qwen2.5:3b`). Demo results do not.")
    st.markdown(f"- Judge model: {info['judge']}\n- Eval decoding: temperature "
                f"{info['eval_decoding']['temperature']}, seed {info['eval_decoding']['seed']}\n"
                f"- Cloud API key configured: {'yes' if info['cloud_key_configured'] else 'no'}"
                + (f"\n- Cloud model: {info['cloud_model']}" if info["cloud_model"] else ""))
    ref = _selected_run()
    if ref:
        st.markdown(f"- Selected run: {ref.label} (`{ref.path.name}`)")
    st.caption(f"{len(B.list_demos())} committed demos, {len(B.list_local_runs())} local runs.")
