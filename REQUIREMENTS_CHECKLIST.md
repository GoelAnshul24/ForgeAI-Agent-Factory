# Core requirements checklist (PASS / FAIL with evidence)

Evidence paths are relative to the repo root. "Demo" artifacts are in `demos/hr/run/` and
`demos/procurement/run/`. Each was produced by an unattended real-model run (qwen2.5:3b) that
completed every stage: intake, generate, evalgen, eval, optimize and report.

| # | Requirement | Verdict | Evidence |
|---|---|---|---|
| 1 | **Intake interviewer:** reads brief + docs, ≤ 5 clarifying questions (CLI), structured requirements (scope, audience, tone, must-answer, must-refuse) | PASS | Code: `forgeai/intake/interviewer.py` (5-question cap enforced in code; modes interactive / answers_file / auto; completeness check restores requested subjects the writer dropped). Demos: `demos/*/run/clarifying_questions.json`, `requirements.{json,md}`. Tests: `tests/test_intake.py`, `tests/test_runtime_hardening.py`. |
| 2 | **Groundability guard:** flags brief topics the docs cannot support, at requirements stage | PASS | Code: `forgeai/intake/groundability.py` (retrieval score + term coverage + LLM quote check, with a table-column / exact-phrase rescue; policies block / downgrade_to_refuse / warn). Demo HR: `demos/hr/run/groundability_report.md` flags "pension contributions" as unsupported and moves it to must-refuse; "salary review timetable" is flagged *partial* (a documented scattered-word limitation; the agent still refuses it at runtime). Demo procurement: all 11 topics kept, including table-column topics. Stress cases 1a/1b (`tests/stress/`). |
| 3 | **Agent generator:** declarative system prompt, chunking/retrieval params, only needed tools, output contract | PASS | Code: `forgeai/generator/`, schema `forgeai/schemas/agent_config.py` (validated JSON, never code). Demos: `agent_config.{json,md}`, with one reasoned `ToolDecision` per registry tool. HR: no tools (all 4 rejected). Procurement: csv_lookup + calculator; weather and current_date rejected with reasons. Stress case 4: LLM-proposed weather/csv vetoed; stress case 1a: a single shared word no longer attaches csv_lookup. |
| 4 | **Eval generator:** ≥ 20 cases (answerable w/ source + key facts, out-of-scope refusals, ambiguous, cross-document edge cases); generation prompts committed | PASS | Code: `forgeai/evals/`. Prompts: `forgeai/prompts/eval_*.v1.md` (10 files). Demos: `evals.{json,md}`. HR **22** cases (12 answerable / 4 out-of-scope / 6 edge: ambiguous, cross-document, false premise); procurement **21** (12 / 6 / 3: ambiguous, false premise, numeric lookup). Shortfalls are reported, never padded. Dropped candidates + reasons: `eval_generation_log.json`. |
| 5 | **Judge:** grounded / correct / refused-when-should per case; LLM judge defended against position, self-preference and verbosity bias; combined with deterministic checks | PASS (with caveat) | Code: `forgeai/judge/` (deterministic first; single-answer, one criterion per call; blind to agent metadata; shuffled-fact majority votes; rubric ignores length; configurable judge model). Calibration: `runs/judge_calibration.md` (8/10, re-run after the evidence fix). Tool outputs are judge evidence: they come first and are never cut off by the prompt budget, and citing `tool:csv_lookup` counts as citing the table it read. Demos: `iter_<n>/scorecard.md`, `results.json` (per case: refusal, key-fact coverage, sources, grounding, format, who decided). Caveat: with one local model the judge is the agent's model; `same_model` is flagged in every scorecard rather than eliminated. |
| 6 | **Critic–optimizer loop:** classify failures, targeted fix (not regeneration), re-run, max 3 iterations, log what/why/failures addressed/score before/after | PASS | Code: `forgeai/optimizer/` (classifier: retrieval miss / prompt defect / hallucination / wrong refusal; 8 small config-patch operators; accept only on measured net gain, per-case regression check; stop after 3 iterations or 2 consecutive reverts). Comparisons are reproducible: every eval decodes the agent at temperature 0 with a fixed seed, and every flipped case is re-run under both configs, so only reproduced flips count (others are logged as unstable). Demos: `iterations.{json,md}`, `iter_<n>/{agent_config.json, scorecard.md, results.json, failures.json}`, `final_agent_config.json`. HR: `llm_prompt_patch` (fixed 1, broke 1) and `question_support` (no change), both reverted. Procurement: `widen_retrieval` (broke 2) and `keyword_query` (no change), both reverted. Tests: `tests/test_optimizer.py`, `tests/test_audit_fixes.py`. |
| 7 | **Honest reporting:** agent definition, per-iteration scorecard, what still fails and why | PASS | Code: `forgeai/reporting/report.py` (eval-set size, below-minimum and inflation warnings, never a bare 100%, remaining failures by category with examples and evidence, judge reliability, limitations). Demos: `final_report.md`. HR: 17/22, 5 failures explained. Procurement: 19/21, with an inflation note at ≥ 85% and 2 failures explained. README "What still fails" classifies every remaining failure (ForgeAI defect / model limitation / weak eval / acceptable): none is a ForgeAI defect. |
| 8 | **Runnable product:** generic chat runner (CLI or simple UI) that loads any definition | PASS | `forgeai/runtime/agent.py` + `python -m forgeai.runtime.chat --config <any agent_config.json>` (all 8 committed demo configs load from the repo root); `python -m forgeai run` (one command, resumable); REST API `forgeai/api/app.py` (`/runs/{id}/chat`). Streamlit UI `forgeai/ui/app.py` (demo results, factory, run inspector, chat through the same runtime, artifact explorer). Tests: `tests/test_runtime.py`, `tests/test_runtime_hardening.py`, `tests/test_pipeline_api.py`. |
| 9 | **Two full demos:** two very different briefs/doc sets, all artifacts committed | PASS | `demos/hr/` (3 markdown policies, prose only, planted unsupported topics) and `demos/procurement/` (160-row CSV + 2 PDFs, needs csv_lookup + calculator). Each has `brief.txt`, `docs/` and a complete `run/` (requirements, groundability, agent, evals, every iteration, final config, final report, logs). Synthesis: `scripts/synthesize_demo_docs.py` + `forgeai/prompts/demo_synthesis/`. |

## Optional stretch capabilities (not mandatory)

The table above is the complete mandatory assessment (9/9). The following were added afterwards
as optional engineering features; they are not part of the nine requirements. Details:
`STEP12_STRETCH.md`.

| Capability | Evidence |
|---|---|
| Execution budget (calls / minutes / tokens / optimizer iterations, enforced in code) | `forgeai/llm/budget.py`, `pipeline.write_budget`, report section; `tests/test_step12.py` |
| Opt-in human checkpoints with provenance and resume safety | `forgeai/checkpoints.py`, `pipeline._stage_checkpoint`, optimizer `approve_fn`; tests |
| Budget-aware prompt tournament (optimizer operator) | `forgeai/optimizer/tournament.py`; tests |
| Regression command (`forgeai regress`) | `forgeai/regression.py`; tests (incl. the committed HR iterations) |
| Run comparison in the UI | `forgeai/ui` *Compare runs*; `tests/test_ui.py` |
| Reviewer package (`forgeai package`) | `forgeai/review_package.py`; tests |
| Per-run observability summary (`forgeai observe`) | `forgeai/observability.py`; Run inspector panel; tests |

## Committed prompts

All LLM prompts are versioned files; none are inline in pipeline code. They live in
`forgeai/prompts/*.v1.md` (intake, groundability, generator, eval generation, judge, optimizer,
runtime) and `forgeai/prompts/demo_synthesis/*.md` (demo document synthesis), and are loaded
through `forgeai/prompts/__init__.py:load_prompt`.

## Tool registry (3–4 tools)

`forgeai/tools/` holds four tools: `csv_lookup`, `calculator`, `weather` (keyless Open-Meteo) and
`current_date`.

Attaching an irrelevant tool is treated as a defect. A deterministic evidence layer decides every
tool (`forgeai/generator/tool_selection.py`); the LLM proposal is advisory only.

At runtime, `csv_lookup` is also exercised deterministically: rows a question clearly names are
prefetched (`forgeai/runtime/table_prefetch.py`). In demo procurement the prefetch ran on 6 of the
21 cases (all 6 passed). Those expected facts also occur in the retrieved passages, so the
prefetch's own contribution is not isolated.

## Tests

`.venv\Scripts\python -m pytest -q` → **524 passed** (mocked LLM, no network; includes `tests/stress/`, `tests/test_runtime_hardening.py`, `tests/test_audit_fixes.py`, `tests/test_ui.py`, the Step 12 stretch tests `tests/test_step12.py` and the public showcase tests `tests/test_showcase.py`).
