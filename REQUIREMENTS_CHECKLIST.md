# Core requirements checklist (PASS / FAIL with evidence)

Evidence paths are relative to the repo root. "Demo" artifacts are in `demos/hr/run/` and
`demos/procurement/run/`, produced by one unattended real-model run each.

| # | Requirement | Verdict | Evidence |
|---|---|---|---|
| 1 | **Intake interviewer:** reads brief + docs, ≤ 5 clarifying questions (CLI), structured requirements (scope, audience, tone, must-answer, must-refuse) | PASS | Code: `forgeai/intake/interviewer.py` (5-question cap enforced in code; modes interactive / answers_file / auto). Demos: `demos/*/run/clarifying_questions.json`, `requirements.{json,md}`. Tests: `tests/test_intake.py`. |
| 2 | **Groundability guard:** flags brief topics the docs cannot support, at requirements stage | PASS | Code: `forgeai/intake/groundability.py` (retrieval score + term coverage + LLM quote check; block / downgrade_to_refuse / warn). Demo HR: `demos/hr/run/groundability_report.md` flags "pension contributions" as unsupported and moves it to must-refuse ("salary review timetable" was not kept as a separate topic: limitation). Stress case 1 (`tests/stress/`). |
| 3 | **Agent generator:** declarative system prompt, chunking/retrieval params, only needed tools, output contract | PASS | Code: `forgeai/generator/`, schema `forgeai/schemas/agent_config.py` (validated JSON, never code). Demos: `agent_config.{json,md}` with one reasoned `ToolDecision` per registry tool. HR: no tools. Procurement: csv_lookup + calculator, weather/current_date rejected with reasons. Stress case 4: LLM-proposed weather/csv vetoed. |
| 4 | **Eval generator:** ≥ 20 cases (answerable w/ source + key facts, out-of-scope refusals, ambiguous, cross-document edge cases); generation prompts committed | PASS | Code: `forgeai/evals/`. Prompts: `forgeai/prompts/eval_*.v1.md` (10 files). Demos: `evals.{json,md}`: HR **22** cases (12 answerable / 5 out-of-scope / 5 edge), procurement **22** (12 / 6 / 4), shortfalls reported, never padded. Dropped candidates + reasons: `eval_generation_log.json`. |
| 5 | **Judge:** grounded / correct / refused-when-should per case; LLM judge defended against position, self-preference and verbosity bias; combined with deterministic checks | PASS (with caveat) | Code: `forgeai/judge/` (deterministic first; single-answer, one criterion per call; blind to agent metadata; shuffled-fact majority votes; rubric ignores length; configurable judge model). Calibration: `runs/judge_calibration.md` (8/10). Demos: `iter_<n>/scorecard.md`, `results.json`. Caveat: only one local model, so judge = agent model; `same_model` is flagged in every scorecard rather than eliminated. |
| 6 | **Critic–optimizer loop:** classify failures, targeted fix (not regeneration), re-run, max 3 iterations, log what/why/failures addressed/score before/after | PASS (demo loops interrupted) | Code: `forgeai/optimizer/` (classifier: retrieval miss / prompt defect / hallucination / wrong refusal; 7 small config-patch operators; accept-or-revert by per-case comparison). Demos: `iter_<n>/{agent_config.json, scorecard.md, failures.json}`; HR: iter 1 strict_refusal reverted, iter 2 relax_refusal 17/22 → 18/22 accepted, iter 3 eval interrupted; procurement: iter 1 prompt patch reverted (1 fixed, 1 regressed), iter 2 eval interrupted. Caveat: both loops were stopped at the submission cutoff before writing `iterations.json`; `iterations_partial.md` reconstructs the log deterministically (`scripts/summarize_interrupted_run.py`). Full mocked loop incl. `iterations.json`: `tests/test_optimizer.py`, `tests/test_pipeline_api.py`; earlier complete live loop: `runs/sample-ferry/iterations.md`. |
| 7 | **Honest reporting:** agent definition, per-iteration scorecard, what still fails and why | PASS | Code: `forgeai/reporting/report.py` (eval-set size, below-minimum and inflation warnings, never a bare 100%, remaining failures by category with examples and evidence, judge reliability, limitations). Demos: `final_report.md` (PARTIAL reports, because the optimizer was interrupted; they score the baseline and list the interrupted stage). Complete report from a finished live run: `runs/sample-ferry/final_report.md`. |
| 8 | **Runnable product:** generic chat runner (CLI or simple UI) that loads any definition | PASS | `forgeai/runtime/agent.py` + `python -m forgeai.runtime.chat --config <any agent_config.json>`; `python -m forgeai run` (one command); REST API `forgeai/api/app.py` (`/runs/{id}/chat`). Tests: `tests/test_runtime.py`, `tests/test_pipeline_api.py`. |
| 9 | **Two full demos:** two very different briefs/doc sets, all artifacts committed | PASS | `demos/hr/` (3 markdown policies, prose-only, planted unsupported topic) and `demos/procurement/` (160-row CSV + 2 PDFs, needs csv_lookup + calculator). Each has `brief.txt`, `docs/` and `run/` with every artifact the run produced (intake → eval complete, optimizer interrupted at the cutoff; see README results table). Synthesis: `scripts/synthesize_demo_docs.py` + `forgeai/prompts/demo_synthesis/`. |

## Committed prompts

All LLM prompts are versioned files (none inline in pipeline code): `forgeai/prompts/*.v1.md`
(intake, groundability, generator, eval generation, judge, optimizer, runtime) and
`forgeai/prompts/demo_synthesis/*.md` (demo document synthesis). Loaded through
`forgeai/prompts/__init__.py:load_prompt`.

## Tool registry (3–4 tools)

`forgeai/tools/`: `csv_lookup`, `calculator`, `weather` (keyless Open-Meteo), `current_date`.
Attaching an irrelevant tool is treated as a defect: a deterministic evidence layer decides every
tool (`forgeai/generator/tool_selection.py`), the LLM proposal is advisory only.

## Tests

`.venv\Scripts\python -m pytest -q` → **405 passed** (mocked LLM; includes `tests/stress/`, 8 tests).
