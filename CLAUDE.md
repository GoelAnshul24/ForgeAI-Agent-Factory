# ForgeAI — project memory

## Goal
ForgeAI is the OceanAI Jr. GenAI Engineer assignment ("The Agent That Builds Agents").
Given a one-paragraph brief plus a folder of documents, it autonomously produces a
working, tested agent (system prompt, retrieval config, tool selection, output contract,
auto-generated eval set), improves it with a critic–optimizer loop (max 3 iterations),
and delivers an honest quality report. At review it runs **unattended on an unseen brief
and document folder**, so every stage must be generic. Never hardcode to the demos.

Source docs: `docs/OceanAI_Jr_GenAI_Engineer_Campus_Recruitment_Assignment.pdf`,
`docs/ForgeAI_Project_Overview.md`.

## The 9 mandatory core requirements
1. **Intake interviewer**: read brief + inspect docs, ask ≤5 clarifying questions (CLI ok), write
   structured requirements (scope, audience, tone, must-answer, must-refuse).
2. **Groundability guard**: flag brief topics the docs cannot support at requirements stage.
3. **Agent generator**: declarative definition: system prompt, chunking/retrieval params,
   tools from registry (only the ones needed), output contract.
4. **Eval generator**: ≥20 generated cases (answerable w/ source+key facts, out-of-scope refusals,
   edge cases: ambiguous, cross-document). Commit the generation prompts.
5. **Judge**: per-case grounded / correct / refused-when-should. LLM judge defended against
   position, self-preference and verbosity bias, combined with deterministic checks.
6. **Critic–optimizer loop**: classify failures (retrieval miss / prompt defect / hallucination /
   wrong refusal) → targeted fix (not regeneration) → re-run. Max 3 iterations. Log every
   change: what, why, failures addressed, score before/after.
7. **Honest reporting**: agent definition, per-iteration scorecard, report of what still fails & why.
8. **Runnable product**: generic chat runner (CLI or simple UI) that loads any definition.
9. **Two full demos**: two very different briefs/doc sets, all artifacts committed.

Tool registry (3–4 tools): CSV lookup, calculator, keyless HTTP API (open-meteo), current date.
Attaching an irrelevant tool is a defect.

## Tech stack
Python 3.11+ · FastAPI · Pydantic v2 + pydantic-settings · ChromaDB · SQLite ·
Sentence Transformers · Ollama (default, local) + optional OpenAI-compatible cloud LLM
with automatic fallback to Ollama. httpx for HTTP. pytest for tests.

## Folder structure
```
forgeai/
  config.py          settings from .env (pydantic-settings)
  db.py              SQLite run tracking (runs, iterations, scores)
  llm/               LLMClient interface, Ollama + cloud clients, factory w/ fallback
  schemas/           Pydantic models: requirements, agent_config, evals, optimization, groundability
  docproc/           models, loaders (pdf/md/txt/csv/docx), chunking, indexer (Chroma), inventory
  tools/             Tool base + 4 tools + ToolRegistry (see "Tool registry" below)
  intake/            interviewer, groundability guard, artifacts, pipeline (see "Intake" below)
  generator/         heuristics, tool selection, system prompt, validator, pipeline (see "Generator")
  runtime/           generic Agent (any AgentConfig) + chat CLI (see "Runtime")
  evals/             eval generator: sampling, quality gates, generator, artifacts, pipeline (see "Evals")
  judge/             deterministic checks, LLM judge, scoring, calibration, runner (see "Judge")
  optimizer/         failure classifier, fix operators, critic-optimizer loop (see "Optimizer")
  reporting/         final_report.md builder
  pipeline.py        run_factory: all stages, resumable, budgeted (see "Pipeline, CLI, API")
  api/               FastAPI app (runs, uploads, Q&A, start, status, SSE, files, chat)
  __main__.py        `python -m forgeai run|serve`
samples/             sample doc sets for manual runs (coastal_ferry/ + coastal_ferry_brief.txt)
demos/               the two committed demos: hr/ and procurement/, each brief.txt + docs/ + run/ (complete
                     artifacts copied from runs/demo-<name>/, never hand-edited); procurement/sources/ =
                     frozen markdown the supplier PDFs are rendered from (scripts/synthesize_demo_docs.py)
  prompts/           every LLM prompt as <name>.v<N>.md + loader (load_prompt, {{placeholders}})
runs/                per-run artifacts runs/<run_id>/ (+ forgeai.sqlite3, chroma/ — gitignored)
tests/               pytest, no LLM/network calls (except indexer tests: local embedding model)
  stress/            Step 11 stress cases: whole factory on hostile inputs (fake LLM, real embedder)
  fixtures/docs      tiny neutral fixture folder (2 md + 1 csv, fictional research station)
  fixtures/intake    brief_gap.txt (asks for salaries/payroll the docs lack), answers.json
  fixtures/docs_library  second neutral doc set (fictional community library, 2 md, no CSV)
  fixtures/agents    two hand-made AgentConfigs: station_agent.json (csv_lookup+calculator),
                     library_agent.json (current_date); relative docs_dir
scripts/             CLI utilities (check_setup, index_folder, try_tools, run_intake, run_generate,
                     run_evalgen, calibrate_judge, run_eval, run_optimize, make_report)
docs/                assignment PDF + design overview
```

## Hard rules
- **Generated agents are validated declarative configs, never generated executable code.**
  The runtime is shared; an agent is an `AgentConfig` JSON validated by Pydantic.
- Nothing domain-specific (HR, procurement, ...) in core code. Demos live under `runs/`/`demos/` only.
- All LLM output that feeds the pipeline goes through `LLMClient.generate_json` (schema-validated,
  retry + repair). Never trust raw model text.
- Prompts live in `forgeai/prompts/` as files, never inline string literals in pipeline code.
- Every LLM call logs tokens + latency (`LLMClient.usage`), needed for budget tracking.

## Coding conventions
- Type hints and docstrings on every public function/class. Small, readable modules.
- Pydantic v2 models with `extra="forbid"` for anything generated by an LLM.
- Tests must not hit the LLM: use the `scripted` fixture (`tests/conftest.py`). Indexer tests
  use the real embedding model (cached after first download) with an ephemeral Chroma client.
- Heavy imports (torch/sentence-transformers, chromadb, pypdf, docx) stay lazy inside functions.
- Chunks are exact slices of their document (`doc.text[char_start:char_end]`); keep it that way.
- Run tests: `.venv\Scripts\python -m pytest -q`.

## Development plan (11 steps)
Step 1 foundation → 2 document ingestion & indexing → 3 tool registry → 4 intake interviewer +
groundability guard → 5 agent generator → 6 generic runtime + chat runner → 7 eval generator → 8 judge
→ 9 critic–optimizer loop + honest report → 10 pipeline + CLI + API → 11 (set by the user;
expected: reporting + API, demos &
unseen-brief hardening). Record the actual step content in the progress log.

## Pipeline, CLI, API (Step 10)
- `forgeai/pipeline.py`: `run_factory(brief, docs_folder, run_id, options=FactoryOptions(...), llm,
  on_event, ask, runs_dir, db_path)` → `FactoryResult{status: completed|failed|blocked|
  budget_exhausted, stages, error, report, pass_rate, budget}`. Stages `intake, generate, evalgen,
  eval (iter_0), optimize, report`; SQLite table `stages` (status/started/finished/seconds/llm_calls/
  error; `db.set_stage/get_stages`). Resume: a stage is skipped if done in the DB AND its outputs exist
  (`STAGE_OUTPUTS`). A failing stage is recorded, the rest marked skipped, `write_partial_report` writes
  final_report.md (PARTIAL + stage table + full body when agent/evals/baseline exist). Events →
  `runs/<id>/logs/events.jsonl` + callback; `logs/pipeline.log`. Budget: `llm/budget.BudgetedClient`
  wraps the LLM (max calls / wall time; `BudgetExceeded` is an LLMError so stages degrade, the
  pipeline stops between stages). Settings `FORGEAI_BUDGET_MAX_LLM_CALLS` (600),
  `FORGEAI_BUDGET_MAX_MINUTES` (180). Intake reuses an existing DB run; `preset_questions` (API) and
  `runs/<id>/answers.json` switch intake to answers_file mode. `groundability.json` = copy of the guard
  report; each `iter_<n>/` also gets `failures.json`.
- CLI `forgeai/__main__.py`: `python -m forgeai run --brief/--brief-file --docs --auto|--interactive|
  --answers-file [--run-id] [--eval-target] [--max-iterations] [--max-llm-calls] [--max-minutes]
  [--skip-optimize]` (exit 0/2/3/4 = completed/failed/blocked/budget); `python -m forgeai serve`.
- API `forgeai/api/app.py` (`create_app(runs_dir, db_path, llm_factory)`): POST /runs, POST
  /runs/{id}/documents (multipart; type = loader extensions, `FORGEAI_API_MAX_UPLOAD_MB` 20,
  `FORGEAI_API_MAX_FILES` 50, safe names), GET /runs/{id}/questions, POST /runs/{id}/answers, POST
  /runs/{id}/start (202, daemon thread), GET /runs/{id}/status, GET /runs/{id}/events (SSE tail of
  events.jsonl until run_finished), GET /runs/{id}/files[/{path}] (traversal-safe), POST
  /runs/{id}/chat (session history; final_agent_config.json preferred), GET /health. CORS
  `FORGEAI_API_CORS_ORIGINS`. Requires `python-multipart`.
- Tests: `tests/fake_factory_llm.py` (schema-aware fake LLM driving every stage) +
  `tests/test_pipeline_api.py` (full mocked run, resume, crash+resume, budget, API incl. SSE).

## Optimizer + report (`forgeai/optimizer/`, `forgeai/reporting/`, core req. 6 + 7)
`run_optimization(run_dir, max_iterations=3, target=0.85, tolerance=0.01, eval_fn=None)`: baseline =
`iter_0` (reused if present, `--fresh-baseline` to re-run) → per iteration (hard cap 3): stop if no
failures / pass rate ≥ target → `classify_all` → most common category (ties: wrong_refusal,
retrieval_miss, hallucination, prompt_defect) → first untried applicable operator → write
`iter_<n>/agent_config.json` → eval → accept iff pass rate up by > tolerance (or equal and mean score
+0.02) AND regressions < fixed (per-case compare), else REVERT. Stops after 2 consecutive reverts or
when no operator applies. Writes `iterations.json/.md` (ChangeLogEntry: operator, config_diff, why,
failures_addressed, score before/after = pass rate, mean before/after, fixed, regressions,
accepted, decision_reason), `final_agent_config.json`; DB iterations + status completed.
CLI `scripts/run_optimize.py runs/<id>` (also writes the report), `scripts/make_report.py runs/<id>`.
- `classifier.py`: one category per failed case (see module docstring for the rule order):
  missed_refusal / wrongful_refusal (→ wrong_refusal), refused after retrieval miss / source not
  retrieved / right source wrong chunk (→ retrieval_miss), unsupported numbers/claims with the source
  retrieved (→ hallucination), facts present in the passages seen (→ prompt_defect); partial presence
  → LLM tie-break (`failure_tiebreak.v1`), fallback ≥ half present. Evidence stored per case. The
  runner now saves in-context chunk ids + texts in results.json (older results fall back).
- `fixes.py` operators (each declares `addresses`): widen_retrieval (top_k +2, floor −0.05),
  keyword_query (`retrieval.keyword_query`: second query of content words, merged), rechunk_smaller
  (×0.75, 20% overlap, new collection `…_i<n>` → re-index), relax_refusal (min_top_score −0.05 +
  rule), strict_refusal (+0.05 + rule), strict_grounding (rule + `temperature` 0.0), llm_prompt_patch
  (`prompt_patch.v1`, one general rule, rejected if it contains an expected fact/number → generic
  rule). Rules are prompt files `optimizer_rule_*.v1.md`, appended under `## Optimizer rules`.
  `AgentConfig` gained `temperature` (0.1) and `retrieval.keyword_query` (False).
- `reporting/report.py` → `final_report.md`: headline with eval-set size, inflation warning at ≥ 85%,
  brief/requirements, groundability flags (+ dropped refusals, restored topics), final config + tool
  decisions, per-iteration table (accepted/REVERTED), remaining failures grouped by category with 2
  examples + evidence + why, judge calibration + same-model caveat, limitations, next steps. Never
  states a bare 100%.

## Judge (`forgeai/judge/`, core req. 5)
`run_eval(run_dir, iteration, llm, judge_llm, audit, limit)` answers every case of `evals.json` with
`Agent.answer` and judges it → `runs/<run_id>/iter_<n>/{results.json, scorecard.json, scorecard.md}`,
DB score + status evaluating → evaluated. CLIs: `scripts/run_eval.py runs/<run_id> [--iteration N]
[--limit N] [--audit] [--no-llm-judge]`, `scripts/calibrate_judge.py [--no-llm]`.
- `deterministic.py` (first): `refusal_check` (flag or refusal phrases; hedges on must-refuse cases =
  ambiguous), `key_fact_coverage`/`fact_present` (numbers must match after unit normalisation
  €/EUR/14.5≈14.50; substring, fuzzy ≥ 0.80, or ≥ 70% stemmed words), `source_check` (basename),
  `grounding_check` (evidence = in-context chunks + ok tool outputs; any answer number absent from
  evidence+question → hard fail `unsupported_numbers`; claim supported by ≥ 50% word overlap or
  embedding ≥ 0.60), `format_check` (citations, verified, word limit, no plain_text/safe_refusal).
- `scoring.judge_case` combination rule: clear deterministic verdicts are final; gray zones
  (coverage 0.34–0.8, spelled-out numbers, grounding < 0.8 without bad numbers, hedged refusals) go
  to the LLM; disagreements logged (gray: LLM vs deterministic lean; `audit`: LLM vs clear verdict,
  deterministic wins). Score = 0.45 correctness (coverage, or 0.6 coverage + 0.4 LLM yes-share) +
  0.30 grounded + 0.15 sources + 0.10 format; refusal cases 0.85 refusal + 0.15 format. Pass =
  refusal right AND (refusal case OR correct AND grounded) AND score ≥ `FORGEAI_JUDGE_PASS_THRESHOLD`
  (0.6). Failure flags (Step 9 input): wrongful_refusal, missed_refusal, missing_facts,
  ungrounded_claims, unsupported_numbers, missing_sources, format_violation,
  expected_source_not_retrieved.
- `llm_judge.py` bias defenses: (a) no pairwise — one answer, one criterion per call; (b) judge model
  configurable (`FORGEAI_JUDGE_PROVIDER` ollama|cloud|same, `FORGEAI_JUDGE_MODEL`), `same_model`
  flagged in the scorecard; (c) rubric says ignore length/style, deterministic coverage outweighs the
  LLM; (d) `FORGEAI_JUDGE_VOTES` (3) calls with seeded shuffled fact order, majority, ties = no;
  (e) judge sees only question + reference + answer text (no confidence/sources/refused flag).
  Prompts `judge_rubric.v1` + `judge_criterion_{correct,grounded,refusal}.v1`.
- `calibration.py`: 10 labelled synthetic answers (short/verbose correct, verbose wrong, hallucinated
  number, wrongful/correct/missed refusal, spelled-out paraphrase, unsupported extra claim, partial);
  `runs/judge_calibration.{json,md}`; `run_eval` copies its summary into `Scorecard.judge_reliability`.
- Schemas: `schemas/judge.py` (`CheckResult`, `JudgeVerdict`, `Disagreement`, `CaseResult`);
  `Scorecard` gained mean_score, pass_threshold, by_subtype, failure_flags, llm_judged_cases,
  disagreements, judge_model, agent_model, same_model, judge_reliability.

## Evals (`forgeai/evals/`, core req. 4)
`run_evalgen(run_dir, target=24, seed=7)` needs requirements.json, inventory.json, agent_config.json;
retrieves through `Agent.from_config(...).retrieve` (same index the agent uses); chunks with the
agent's own `ChunkingParams` (chunk ids match). Writes `evals.json` (`GeneratedEvalSet`), `evals.md`,
`eval_generation_log.json` (every dropped candidate + reason). CLI `scripts/run_evalgen.py`.
- Mix (`plan_quotas`): answerable `fact` 50%; out_of_scope 25% (`refuse_topic` ≤ half, from absolute +
  unsupported + policy refuse topics; rest `unanswerable_in_domain`); edge 25% (`ambiguous`,
  `cross_document` 2/6, `false_premise` ≥1, `numeric_lookup` ≥1). No 2nd source → cross quota to
  ambiguous; no CSV and no calculator+numbers → numeric quota to ambiguous (logged notes).
- Sampling: `usable_chunks` (no CSV schema chunks, ≥ 80 chars of body); `StratifiedSampler` seeded
  round-robin over sources, each chunk used ≤ 2×; reused chunks get "already asked" questions in the
  prompt. Cross-document partner = best retrieved chunk from another source.
- Gate order for answerable/edge drafts (`generator._gate`, helpers in `gates.py`): `trivially_bad`
  (< 4 / > 40 words, refers to "the text/excerpt…", not a question; "since/given/as…" premises OK) →
  `clean_fact` (strip "EXCERPT A:") → `verify_fact` on EVERY fact (each number must appear exactly;
  substring / ≥ 0.85 fuzzy block / all stemmed content words with prefix match ≥ 60% or unit
  abbreviation min~minutes; 16–25-word facts only if near-verbatim; > 25 rejected) — ONE failing fact
  drops the case (`fact_not_in_source`) → bare field names dropped (`is_field_label`), `column: value`
  → value (`strip_field_label`), duplicates/contained facts merged (`unique_facts`) → relevance: keep
  facts the draft's own `answer` states (`facts_not_in_own_answer` if none) → echo facts (already in
  the question) removed; all echoed = `answer_leaked` → cross_document needs two DIFFERENT facts, one
  verified per source (`not_two_sources`). Source rank in retrieval is recorded, never a drop reason.
- Out-of-scope gate: refuse-topic questions must not hit an answer topic (`overlaps_answer_topic`),
  and must hit a refuse topic by their own words or pass `out_of_scope_check` (best < min_top_score,
  or < 0.45 with compound-aware term coverage < 0.5). In-domain dense corpora inflate cosine (org name
  in every chunk), so a relaxed band exists: best < 0.75 AND more than half of the question's specific
  terms (minus filler + words in > 25% of chunks) occur NOWHERE in the corpus (`corpus_absence`) AND
  the LLM (`eval_oos_verify.v1`) says the top evidence does not answer it — the LLM can only veto.
  Refuse topics used: absolute + unsupported, plus policy topics that are not carve-outs/conflicts,
  share no terms with answer topics, and are not covered by the docs (retrieval check). Refuse-topic
  questions are drafted one topic per call. `dedupe`: exact normalised + cosine ≥ 0.90, never across
  different identifiers (R1-A vs R1-B); same subtype + chunk(s) + facts = duplicate test.
- Draft headroom: false_premise and cross_document drafted at 2× (highest failure rates).
- Rounds: up to 3, only for missing quota per subtype; surplus logged; shortfall per type reported in
  `GeneratedEvalSet.shortfall`, `meets_minimum` (≥ 20); never padded. `as_eval_set()` = strict EvalSet.
- EvalCase gained `subtype`, `expected_behavior` (answer | refuse | correct_premise — false premise
  expects a correction, decided by the user), `source_refs`, `provenance` (prompt, round, best score,
  source rank). Validators: false_premise ⇒ correct_premise + facts; cross_document ⇒ ≥ 2 sources.
- Prompts: `eval_answerable`, `eval_out_of_scope`, `eval_edge_cases` + per-kind blocks
  `eval_edge_{ambiguous,cross_document,false_premise,numeric_lookup}`, `eval_oos_{refuse_topic,in_domain}`,
  `eval_oos_verify` (veto in the relaxed out-of-scope band).
- Log (`eval_generation_log.json`): dropped (reason + details), accepted, echo/irrelevant facts removed,
  relaxed out-of-scope accepts with evidence, skipped refuse topics + why, notes, usage.

## Runtime (`forgeai/runtime/`, core req. 8)
`Agent.from_config(path, llm=, retriever=, client=, embedder=, strict=False, docs_dir=None)` loads ANY
AgentConfig: `docs_dir` overrides the recorded folder (chat `--docs`); relative `knowledge.docs_dir`
resolves against the config file, then the working dir (generator now writes cwd-relative paths);
JSON-schema decoding (no tools) uses `decoding_schema()` = AgentAnswer with every field required
(else qwen omitted `sources`: Step 11 HR bug); fatal checks (unknown tool, csv_lookup
without CSV, floor > min_top_score, leftover placeholders, missing docs) raise `AgentLoadError`; the
full generator validator only warns unless `strict`. Index: reuse `knowledge.collection_name` if its
stored chunking/embedder match, else rebuild (`load_warnings` says why). Tools: `build_registry(cfg.tools)`
instantiates ONLY the listed tools; `execute(allowed=cfg.tools)` refuses others.
`answer(question, history)` → `AgentResponse {answer, sources, confidence, refused, refusal_reason,
refusal_kind, citations_verified, trace}`; `contract_view()` = output-contract fields only.
- Order: retrieve top_k (min_score 0; context = chunks ≥ similarity floor) → absolute refuse topic
  (`topic_hits`, stemmed content words) → policy refuse topic unless an answer topic/carve-out also
  matches (precedence) → best score < min_top_score refuses, unless a tool trigger applies (csv_lookup:
  ≥ 2 question words match table columns/values; weather/date/compute regexes from tool_selection) →
  LLM (system prompt + tool protocol with the AgentAnswer final format; JSON schema mode when no tools)
  → tool loop (MAX_TOOL_CALLS = 3, then `runtime_tool_limit`, further tool requests ignored) → parse
  AgentAnswer (bare `{"answer": ...}` accepted with defaults, `fallback="incomplete_object"`) → else
  `generate_json` repair (`runtime_repair`) → else plain text flagged UNVERIFIED (if prose) or safe
  refusal. LLM errors → safe refusal. Never raises on model output.
- Citations: claimed sources must be in-context chunk sources (case/basename/brackets normalised) or
  `tool:<name>` of a successful call; others dropped → confidence low, `citations_verified=False`.
- Trace (Judge evidence): retrieval query, every retrieved chunk with score + in_context, best score,
  ordered `steps`, tool calls (args/output/error/latency), LLM calls, tokens, latency, raw outputs,
  claimed vs dropped sources, warnings, fallback kind.
- History: last 6 messages sent to the LLM; retrieval query is expanded with the previous user turn
  only for short questions with a follow-up cue ("and…", "what about", "it/those/there"…).
- Chat: `python -m forgeai.runtime.chat --config <agent_config.json> [--debug] [-q "..."]...
  [--strict]`; `/quit`, `/reset`, `/help`. `run_chat(agent, read, write, debug, questions)` is testable.
- Prompts: `runtime_user_turn`, `runtime_tool_result`, `runtime_tool_limit`, `runtime_repair` (v1).

## Generator (`forgeai/generator/`, core req. 3)
`run_generate(run_dir, llm, index=True)` reads requirements.json, inventory.json,
groundability_report.json → `generate_agent_config(...)` → `validate_agent_config` → writes
agent_config.json, agent_config.md, generation_log.json; builds Chroma collection
`forge_<run_id>_agent` with the chosen chunking. DB: generating → generated | failed; iteration 0
recorded. CLI: `scripts/run_generate.py runs/<run_id> [--no-index]`.
- `heuristics.py` (no LLM): strategy by dominant prose type (md/docx → paragraph, pdf/txt →
  sentence_window); chunk_size by mean prose length (<3k: 600, <30k: 800, else 1000); overlap 10%
  (paragraph) / 15%; top_k by chunk count (<20: 4, <300: 5, else 6); similarity floor 0.25;
  `refusal_policy.min_top_score` = guard partial threshold (0.30). Rationale strings stored.
- `tool_selection.py`: layer 1 LLM proposal (`tool_selection.v1`) is advisory; layer 2 decides from
  evidence text = brief + must_answer topics + non-`auto` answers, with must-refuse phrases removed.
  csv_lookup: CSV exists (hard veto otherwise) AND (guard evidence for a kept topic came from a CSV, or
  brief/topic words match column names/values). weather: explicit weather terms only (place names
  are not evidence; weather words alone, e.g. "weather cancellation rules", are documented content —
  needs `LIVE_WEATHER` wording (forecast, today's/current weather, will it rain…) or a weather word
  plus a time/trip-planning cue in the same sentence, `live_weather_evidence`). calculator: compute
  verbs, or money/quantity words + a numeric CSV column.
  current_date: deadline/expiry/today/days-until wording. LLM proposal alone never attaches anything.
  Table-term evidence (`strong_table_evidence`, Step 11): a column-name match, or >= 2 distinct
  request words matching cell values (one word vs one value attached csv_lookup wrongly).
  One `ToolDecision` per registry tool, reason starts "attached because"/"rejected because".
- `system_prompt.py` (hybrid): LLM writes persona only (`system_prompt_writer.v1`; sees the brief with
  must-refuse phrases stripped); a persona mentioning a refused topic is rejected (1 retry, then a
  deterministic persona). Fixed sections: `## Role`, `## Topics you answer`, `## Grounding rule`,
  `## Refusal rules`, `## Citation rule`, `## Tools`, `## Output format`. Refusal reasons in the
  prompt are short ("the documents do not cover this topic"); diagnostics stay in requirements.json.
- `validator.py`: tools ⊆ registry and == attached decisions; one decision per tool; csv_lookup ⇒
  csv_tables; similarity floor ≤ min_top_score; all sections present; no placeholders (`{{x}}`,
  `{name}`, `[INSERT…]`, TODO); refusal section names every refused topic + the message; tools
  section lists exactly the attached tools; contract fields shown; requirements' refuse topics covered.
- `conflicts.py` (refuse vs answer precedence): refuse topics are split into **absolute** (moved by the
  guard: unsupported flag or guard `refuse_reasons`; always refused, never carved out) and **policy**
  (broad writer/`--auto` categories). Post-groundability `must_answer_topics` win over policy topics:
  the prompt always states `PRECEDENCE_RULE`, and detected overlaps (shared stemmed terms, or MiniLM
  cosine ≥ 0.25) become explicit carve-outs `refusal_policy.refuse_topic_exceptions` + `design_notes.
  topic_conflicts`. False positives are harmless (they only permit an already-supported topic);
  detection failure falls back to shared terms. Calibration: real overlaps 0.26–0.33, unrelated ≤ 0.25.
- Schema (`schemas/agent_config.py`): `AgentAnswer {answer, sources, confidence: high|medium|low,
  refused, refusal_reason}` is the runtime reply contract (`OutputContract.validate_answer`);
  `RefusalPolicy {conditions, min_top_score, refuse_topics, refuse_topic_reasons, refusal_message}`;
  `AgentConfig` adds `answer_topics`, `partial_topics`, `knowledge`, `design_notes`, `provenance`.
- For Step 6 (runtime): the tool protocol's final `{"answer": "..."}` (`FinalAnswer`, extra=forbid)
  must be reconciled with `AgentAnswer` (parse the final reply as AgentAnswer); enforce
  `min_top_score` in code, not only in the prompt.

## Intake (`forgeai/intake/`, core req. 1 + 2)
`run_intake(brief, folder, mode, answers_file, policy, run_id, llm, ...)` → `IntakeOutcome`:
load → inventory → interview → index (Chroma collection `collection_name_for(run_id, "docs")`,
reusable later) → groundability → artifacts in `runs/<run_id>/`: brief.txt, inventory.{json,md},
clarifying_questions.json, requirements.{json,md}, groundability_report.{json,md}, intake_log.json.
DB status: intake → intake_done | blocked | failed.
- Interviewer: ≤5 questions (cap enforced in code, duplicates dropped); modes `interactive`
  (blank reply → assumed default), `answers_file` (JSON list or `{"1": ...}`/`{question: ...}`,
  optionally wrapped in `{"answers": ...}`), `auto` (LLM defaults recorded as `assumptions`).
  Every LLM failure degrades to a recorded fallback; `auto` never reads stdin. Topics that are
  only CSV column names are dropped. Completeness check (`restore_requested_subjects`,
  `requirements_coverage.v1`): the LLM extracts the brief's requested subjects; phrases verified as
  copied from the brief and not covered by any topic (and not just the audience) are re-added to
  must_answer (the guard then judges them) → `report.restored_topics`.
- Guard, per must-answer topic: retrieval verdict = max cosine (supported ≥ 0.45, partial ≥ 0.30)
  AND lexical coverage of the topic's content words in the evidence (≥ 0.66 / ≥ 0.5 — 0.66 so that
  2 of 3 words (0.667) passes; light stemmer,
  filler words like "rules"/"policy" ignored). LLM check (`groundability_check.v1`) must quote the
  supporting sentence; a quote not found in the evidence downgrades its verdict. Final = most
  conservative; the LLM is skipped when retrieval already says unsupported.
- Policies (`FORGEAI_GROUNDABILITY_POLICY`): `downgrade_to_refuse` (default: unsupported →
  must_refuse_topics + `refuse_reasons`), `block` (report.blocked, CLI exit 3), `warn` (kept, flagged).
  Partial topics stay in must_answer, flagged "answer only covered aspects".
- Assumed refusals (`review_assumed_refusals`, after the policy): a non-guard must_refuse topic the
  docs cover (deterministic verdict supported OR partial) is dropped unless the brief or the
  requester's own (non-auto) answers ask to refuse it (refusal cue + ≥ half the topic's words in one
  sentence) → assumption note + warning + `report.dropped_refusals`. Calibration (ferry): covered
  0.33–0.61 partial/supported vs medical/legal/personal advice 0.14–0.18 unsupported.
- CSV tables get a schema chunk (`csv_schema_document`: columns in plain words + sample values) so
  table topics are retrievable.
- Step 11 guard hardening: (a) an LLM "supported" without a verifiable quote is capped at partial
  (an empty quote used to force unsupported and erase strongly retrieved topics); (b) lexical rescue
  `CorpusSignals` (built in intake from all document texts + CSV columns): an `unsupported` topic
  becomes **partial** (never supported, LLM skipped) if it names a table column (the column's head
  word; every other literal topic word is a column part or a qualifier like "level"/"number":
  "stock level" ~ stock_qty, "time off" !~ lead_time_days, "stock options" !~ in_stock) or its exact
  multi-word phrase occurs in the docs ("payment terms" heading). Short topics embed poorly
  against CSV row chunks (0.27) and PDF text (0.28).

## Tool registry (`forgeai/tools/`)
Exactly four tools; each has `name`, `description`, `when_to_use`, `when_not_to_use`, a Pydantic
`input_model` (`extra=forbid`), `safe_timeout`, `example_args`. `Tool.run(**kwargs)` → `ToolResult
{tool, ok, output, error, latency_ms}`: validates input, enforces timeout, never raises, caps output
at 6000 chars.
| name | args (`?` = optional) | notes |
|---|---|---|
| `csv_lookup` | `table?, key_column?, key_value?, match?: exact\|contains\|fuzzy (default fuzzy), filters?: {col: value}, columns?: [col], limit?: 1-50 (10)` | any CSV (`LoadResult.tables`); columns resolved case-insensitively; refuses to dump a whole table; char budget → `truncated` |
| `calculator` | `expression: str (≤300)` | AST whitelist: + - * / // % ** (), round/min/max/sum/abs; caps on exponent, int size, depth |
| `weather` | `location? \| latitude?+longitude?, days?: 1-7` | Open-Meteo geocoding + forecast, keyless; injectable `httpx.Client`; offline → ok=false |
| `current_date` | `timezone?: IANA` | default zone from `FORGEAI_TOOL_TIMEZONE`; injectable clock |

`ToolRegistry` (`default_registry(tables, timezone, csv_key_columns)`): `list_tools()`, `get()`,
`validate_selection(names)` (raises `UnknownToolError`), `describe_for_llm(names?)` (for the generator),
`build_tool_call_instructions(names)` (runtime protocol: reply `{"tool": ..., "args": {...}}` or
`{"answer": ...}`), `parse_tool_call(text)`, `execute(call, allowed=...)` (refuses tools not attached).

## Progress log
- **Step 1 (2026-11-27): Foundation. Done.**
  - `forgeai/config.py` (pydantic-settings, `FORGEAI_*` env vars), `forgeai/db.py` (runs/iterations/scores).
  - LLM layer: `LLMClient` (chat + `generate_json` with fence stripping, JSON extraction, 3× repair
    retries, per-call token/latency `UsageTracker`), `OllamaClient` (schema passed as `format`),
    `CloudClient` (OpenAI-compatible, `json_object` mode), `get_llm()` with sticky `FallbackClient`.
  - Schemas: Requirements (≤5 clarifying Q&A, groundability flags), AgentConfig (`extra=forbid`),
    EvalCase/EvalSet (≥20, type consistency rules)/EvalResult/Scorecard, FailureCategory/ChangeLogEntry.
  - `scripts/check_setup.py`, 48 pytest tests passing (no network).
  - Live verification (2026-11-27): Ollama 0.40.18 + `qwen2.5:3b`. `check_setup.py` OVERALL PASS
    (chat + `generate_json` first-try valid; 2 calls, 209 tokens, ~14.8s incl. cold model load).
- **Step 2 (2026-11-27): Document processing & indexing. Done.**
  - `forgeai/docproc/`: `loaders.load_folder` (recursive, sorted, pdf/md/txt/csv/docx; skips
    empty/scanned/corrupt/huge/unsupported files into `LoadResult.skipped`, never crashes; CSV kept
    as `TableData` + row-group `Document`s; docx headings → markdown `#`).
  - `chunking`: strategies `fixed` / `paragraph` (default, heading-aware) / `sentence_window`;
    `ChunkingParams.strategy` added (alias `ChunkingConfig`). CSV rows never split. Deterministic ids.
  - `indexer`: lazy cached MiniLM embedder (cache-first, works offline after first download), Chroma
    cosine collections named by `collection_name_for(run_id, agent)`; `build_index` (replaces),
    `retrieve(query, collection, top_k, min_score)`, `delete_collection`, `collection_info`.
  - `inventory.build_inventory` → `DocumentInventory` (per-file stats, CSV columns, LLM summary+topics
    via `prompts/doc_summary.v1.md`; LLM failure → warning, not error). `to_text()` for intake.
  - `scripts/index_folder.py`: inventory → index → interactive or `-q` queries.
  - 88 tests passing. Live run on fixtures with qwen2.5:3b: summaries good (4 calls, ~1.7k tokens).
  - Observations for later steps: relevant hits score ~0.5–0.75 and unrelated ~0.02–0.3 with MiniLM,
    so the 0.3 default threshold is borderline for CSV row text (0.33). Exact CSV questions should go
    to the CSV lookup tool (Step 5). The first torch import costs ~18s per process on this machine.
- **Step 3 (2026-11-27): Tool registry. Done.** See "Tool registry" section above.
  - `forgeai/tools/`: `base.py` (Tool, ToolInput, ToolResult, ToolSpec, ToolError), `calculator.py`,
    `csv_lookup.py`, `weather.py`, `current_date.py`, `registry.py`. `scripts/try_tools.py` CLI.
  - Config: `FORGEAI_TOOL_TIMEZONE`; `tzdata` added to requirements.
  - 188 tests passing (100 new: calculator correctness + 27 injection + 12 resource-bomb cases,
    csv_lookup, weather via `httpx.MockTransport`, current_date with fixed clock, registry protocol,
    timeout/crash containment). Live checks: Open-Meteo weather OK (~2.8s), all tools via CLI.
  - Known limits: a timed-out tool's worker thread is abandoned, not killed (fine for these tools);
    `AgentConfig.tools` is not yet cross-checked against the registry (generator step will call
    `validate_selection`).
- **Step 4 (2026-11-27): Intake interviewer + groundability guard. Done.** See "Intake" section.
  - New: `forgeai/intake/` (interviewer, groundability, artifacts, pipeline), `schemas/groundability.py`,
    `scripts/run_intake.py`, prompts `intake_questions.v1`, `intake_auto_answers.v1`,
    `requirements_writer.v1`, `groundability_check.v1`. Requirements gained `brief`, `assumptions`,
    `refuse_reasons`; `must_answer_topics` may now be empty; refuse wins over answer.
    `ClarifyingQA` gained `purpose`, `source`. DB: `create_run(run_id=...)`, statuses intake_done/blocked.
  - Calibration on fixtures (MiniLM, short topic phrases): covered topics 0.41–0.66, uncovered/near-miss
    0.10–0.50 → similarity alone cannot separate them; lexical coverage does (covered 1.0 except
    synonym cases ~0.5; near-misses ≤ 0.5). qwen2.5:3b as judge was wrong in both directions
    (rejected "water recycling" when asked about completeness; accepted irrelevant quotes when
    lenient) → it can only downgrade, and must quote verifiable evidence.
  - Live probe, 15 topics: 8 covered → 5 supported + 3 partial (0 wrongly refused); 7 near-miss/uncovered
    → 5 unsupported + 2 partial ("wind turbine maintenance schedule", "drinking water quality test
    results": kept but flagged). Known limit: synonyms absent from the docs (e.g. "prices" vs "cost")
    cap a topic at partial.
  - Full unattended run (`--auto`) on `tests/fixtures/intake/brief_gap.txt` flags and moves
    "staff salaries" and "payroll schedule" to must_refuse. ~18 LLM calls, ~15k tokens, ~5 min on CPU.
  - 215 tests passing.
- **Step 5 (2026-11-27): Agent generator. Done.** See "Generator" section. Planned in plan mode;
  decisions confirmed by the user: weather needs explicit weather terms (location alone never counts);
  hybrid system prompt (LLM persona + fixed rule sections).
  - New: `forgeai/generator/` (heuristics, tool_selection, system_prompt, validator, generator,
    artifacts, pipeline), `scripts/run_generate.py`, prompts `tool_selection.v1`,
    `system_prompt_writer.v1`. Schema: `AgentAnswer`, JSON `OutputContract`, richer `RefusalPolicy`,
    `KnowledgeBase`, `ToolDecision`, `DesignNotes`, `Provenance`. DB status `generated`.
  - Deviation from plan: an LLM proposal alone never attaches csv_lookup either; it needs guard
    evidence from a CSV or brief words matching column names/values (`table_term_matches`).
  - Live (qwen2.5:3b) on runs/sanity-gap-v2: csv_lookup + calculator attached (calculator added by the
    validator: "cost" + numeric `unit_cost_eur`), weather/current_date rejected, validation passed,
    9 chunks indexed, 3 LLM calls ~1.8k tokens. Docs-only copy (md only): no tools; the LLM's
    csv_lookup proposal was vetoed (no CSV).
  - Live fixes: guard diagnostics leaked into refusal reasons (now short reasons); persona invented
    a "museum" (now sees the brief); persona echoed refused topics from the brief (now stripped).
  - Fixed before commit: broad assumed refuse topics ("financial matters") could override supported
    answer topics ("instruments in stock and their costs"). Now resolved by `conflicts.py` (see
    Generator section): absolute (unsupported) vs policy refusals, answer-topic precedence, explicit
    carve-outs. `RefusalPolicy` gained `absolute_refuse_topics`, `answer_topics_take_precedence`,
    `refuse_topic_exceptions` (schema forbids exceptions on absolute topics); validator checks them.
  - Live re-run: gap run → 'financial matters' carves out the costs topic (semantic), 'staff salaries'
    and 'payroll schedule' stay absolute, no false conflicts for personal/legal matters; docs-only run
    → no tools, no conflicts. Both validated.
  - 252 tests passing (37 in tests/test_generator.py, 6 of them for refuse/answer conflicts).
- **Step 6 (2026-11-27): Generic runtime + chat runner. Done.** See "Runtime" section.
  - New: `forgeai/runtime/` (models, agent, chat), prompts `runtime_user_turn.v1`,
    `runtime_tool_result.v1`, `runtime_tool_limit.v1`, `runtime_repair.v1`; `tools.registry.build_registry`
    (only listed tools) and `build_tool_call_instructions(final_format=...)` (reconciles the tool
    protocol's final reply with `AgentAnswer`); fixtures `tests/fixtures/agents/*.json` +
    `tests/fixtures/docs_library/` (fixture configs written by hand; system prompts assembled with
    `assemble_system_prompt` so they follow the generator's section contract).
  - Live (qwen2.5:3b) on runs/sanity-gap-v2/agent_config.json: grounded answers with verified
    citations (water recycling; follow-up "drinking water" → tank A; probe stock + 410 EUR from the
    CSV), 'staff salaries' refused pre-LLM (absolute topic), 'capital of France' refused pre-LLM
    (0.10 < 0.30). ~13–15 s per answer warm, ~1.6–1.8k prompt tokens. Library fixture: 3/3 correct
    with loans.md citations (incl. "30 days late before 6.00").
  - Live fixes: follow-up expansion polluted unrelated short questions (now needs a follow-up cue);
    one table word ("water") bypassed the low-score refusal (now ≥ 2 distinct table words).
  - Observed: the model computed 2 × 410 itself instead of calling the calculator (correct, but
    unaudited arithmetic); tool use is optional by design. The Judge should flag numeric claims
    not traceable to context or a tool result.
  - 283 tests passing (31 in tests/test_runtime.py).
- **Step 7 (2026-11-27): Eval generator. Done.** See "Evals" section. Planned in plan mode; decisions
  by the user: false premises expect `correct_premise`; demo on a new richer sample.
  - New: `forgeai/evals/` (sampling, gates, generator, artifacts, pipeline), `scripts/run_evalgen.py`,
    10 eval prompts (`eval_*`), schema additions (`EvalSubtype`, `ExpectedBehavior`, `SourceRef`,
    `CaseProvenance`, `DroppedCase`, `GeneratedEvalSet`), `Agent.retrieve`, `Agent.documents`,
    DB status `evals_generated`. Sample: `samples/coastal_ferry/` (3 prose docs + timetable CSV,
    47 chunks) + `samples/coastal_ferry_brief.txt` (planted gap: crew pay/overtime), written by a side
    session; `runs/sample-ferry` = intake (`--auto`) + generate + evalgen.
  - Live iterations on the ferry sample (qwen2.5:3b, ~30–40 LLM calls, ~30k tokens, ~8 min each):
    18 → 23 → 22 → 19 → 24 → 22 cases. Final run: 22/24 (12 answerable, 5 edge, 5 out-of-scope),
    minimum 20 met, strict EvalSet valid, shortfall edge 1 / oos 1 reported, not padded.
  - Fixes found by auditing live output: echo facts dropped whole cases (now removed); one-batch
    refuse-topic drafting drifted into covered subjects (now one topic per call, covered/overlapping
    policy topics skipped); templated lookups (R1-A vs R1-B) merged as duplicates (identifier guard);
    unit words (55 ↔ duration_min) and long verbatim facts rejected (prefix units, verbatim tier);
    irrelevant but true facts, column-label facts, duplicated/contained facts (relevance via the draft's
    own answer, label stripping, merging); dense-corpus cosine inflation made every in-domain OOS
    question "answerable" (relaxed band: corpus-wide absence of > 50% specific terms + LLM veto) — its
    first version (top-3 evidence) let 2 answerable questions through ("safety drills", "ticket
    changes"); fixed with corpus-wide absence. Cross-document now needs two distinct facts.
  - Known limits: run-to-run variance (19–24 cases) from LLM sampling; the 3B model still writes some
    contrived ambiguous / cross-document questions whose facts are only loosely related — the gates
    verify facts exist and are stated in the draft's answer, not that they answer the question well.
    CSV row chunks often rank outside top_k (source_rank None): expected, those cases rely on csv_lookup.
    The Step 4/5 issues seen on this sample (weather tool attached from "weather cancellation rules",
    a covered topic assumed as must-refuse in --auto, "pets" dropped from topics) are NOT fixed here.
  - 346 tests passing (63 in tests/test_evalgen.py).
- **Step 7 follow-up (2026-11-27): Step 4/5 fixes from the ferry sample.** (1) weather tool needs
  live-data wording, not just the word "weather"; (2) assumed (auto) refusals of topics the docs cover
  are dropped (supported or partial), explicit requester refusals kept; guard coverage threshold
  0.67 → 0.66 (2-of-3-words bug); (3) completeness check restores requested subjects the writer
  dropped. Live: runs/sample-ferry-v2 dropped 8 covered refusals and restored 'travelling with pets'
  (supported 0.62); runs/sample-ferry-v3: weather rejected ("documented content"), refuse list =
  medical information, financial advice, crew pay rates, overtime rules; replaying the new rule on
  v2's refuse list also drops liferaft/lifejacket handling, cancellation thresholds, turnaround,
  hull cleaning, passenger care. Still refused: 'fire-fighting equipment' (docs say "fire
  protection"; synonym gap → coverage 0.33). runs/sample-ferry keeps the Step 7 eval artifacts
  (generated from the pre-fix requirements). 356 tests passing.
- **Step 8 (2026-11-27): Judge. Done (deadline mode: one live calibration + one live eval, no tuning).**
  See "Judge" section. New: `forgeai/judge/` (deterministic, llm_judge, scoring, calibration, runner),
  `schemas/judge.py`, Scorecard fields, prompts `judge_rubric.v1` + 3 criterion blocks, scripts
  `calibrate_judge.py`, `run_eval.py`, config `FORGEAI_JUDGE_{PROVIDER,MODEL,PASS_THRESHOLD,VOTES}`,
  DB status `evaluated`. 380 tests passing (24 in tests/test_judge.py).
  - Calibration (qwen2.5:3b judge, 9 LLM calls): 8/10. Deterministic layer alone also 8/10 (misses
    = the two gray zones). LLM misses: `verbose_correct` (padding sentences sent grounding to the
    gray zone, LLM said ungrounded) and `paraphrased_correct` ("five days" vs "5 days", LLM said no).
  - Live eval, runs/sample-ferry iter_0 (Step 5 agent + Step 7 evals, 22 cases, ~10 min, 29 LLM calls,
    ~49k tokens): 15/22 pass (68%), mean score 0.83; answerable 10/12, out_of_scope 4/5, edge 1/5;
    flags missing_facts 6, missing_sources 2, missed_refusal 1; 3 LLM-decided cases, 1 disagreement.
    Spot check of the 7 fails: 4 real agent failures (edge-05 CSV fare not retrieved/no tool call,
    edge-03 invented answer, edge-02 wrong departure time, ans-07 partial + wrong source), 2 weak
    Step 7 cases (edge-01 contrived, ans-08 vague), 1 likely judge false negative (oos-04 soft refusal
    "the data does not specify…" judged not-a-refusal 3/3).
  - Known limits: judge = agent model (qwen2.5:3b; only model installed) → `same_model` flagged;
    deterministic grounding is word-overlap based and missed edge-03's nonsense claim (caught by
    fact coverage instead); soft refusals without the `refused` flag are left to the LLM, which is strict.
- **Step 9 (2026-11-27): Critic–optimizer loop + honest report. Done (deadline mode: one live run).**
  See "Optimizer + report". New: `forgeai/optimizer/` (classifier, fixes, loop), `forgeai/reporting/`,
  `ClassifiedFailure`, ChangeLogEntry fields, `AgentConfig.temperature`, `retrieval.keyword_query`,
  prompts `failure_tiebreak.v1`, `prompt_patch.v1`, `optimizer_rule_*.v1` (4), scripts `run_optimize.py`,
  `make_report.py`; runner stores in-context chunk ids/texts and accepts `config_path`.
  390 tests passing (10 in tests/test_optimizer.py).
  - Live (runs/sample-ferry = the pre-follow-up Step 5 agent + Step 7 evals, baseline iter_0 reused,
    15/22): iter 1 llm_prompt_patch ("review all passages…") 68% → 64% (regression oos-05) REVERTED;
    iter 2 strict_refusal (min_top_score 0.30 → 0.35 + rule) 68% → 59% (fixed edge-05, broke ans-03,
    ans-06, oos-05) REVERTED; stopped after two consecutive reverts. Final = baseline 15/22 (68%).
    ~57 LLM calls, ~100k tokens, ~20 min. `final_report.md` written.
  - Honest notes: the reused iter_0 had no passage texts, so the live classification used the fallback
    (6/7 → prompt_defect); re-classifying iter_1 (which has texts) gives prompt_defect 4, wrong_refusal 3
    (missed 2, wrongful 1), retrieval_miss 1 — the report states the fallback. Both fixes were genuine
    regressions with a 3B agent: generic prompt rules shift behaviour across many cases. This sample
    agent still has the weather tool (pre-fix config; sample-ferry-v3 has the fixed one).
- **Step 10 (2026-11-27): One-command pipeline, CLI, FastAPI + SSE. Done (deadline mode).** See
  "Pipeline, CLI, API". New: `forgeai/pipeline.py`, `forgeai/llm/budget.py`, `forgeai/__main__.py`,
  `forgeai/api/app.py`, DB `stages` table, settings `FORGEAI_BUDGET_*` / `FORGEAI_API_*`,
  `python-multipart` dependency, tests `tests/fake_factory_llm.py` + `tests/test_pipeline_api.py`.
  395 tests passing (mocked full pipeline, resume with 0 LLM calls, crash → partial report → resume,
  budget stop, API flow incl. SSE / uploads / Q&A / files / chat).
  - Real run: `python -m forgeai run --brief-file tests/fixtures/intake/brief_gap.txt --docs
    tests/fixtures/docs --auto --run-id sanity-factory --eval-target 12 --max-iterations 1` →
    completed, exit 0, 19 min, 75 LLM calls, ~69k tokens: intake 384 s (17 calls), generate 49 s,
    evalgen 259 s (12 cases, no shortfall), baseline eval 8/12, optimizer iter 1 strict_refusal
    ACCEPTED 67% → 75% (fixed oos-03, no regressions), report written. Reduced eval target (12) and
    1 iteration were for time only; defaults are 24 cases and 3 iterations.
  - Limitations: the API worker is an in-process daemon thread (a server restart loses running jobs;
    resume via `python -m forgeai run --run-id`); no auth on the API; a full default run on CPU takes
    roughly 45–60 min with qwen2.5:3b.
- **Step 11 (2026-11-27): Demos, stress hardening, README, checklist. Done (submission cutoff).**
  - Demo data: `demos/hr/` (3 md policies, Meridian Marine Services; planted gap: pension
    contributions + salary review timetable) and `demos/procurement/` (160-row parts catalogue CSV +
    supplier terms / delivery-warranty PDFs, Anchorline Fleet Supply). Prose written by Claude from
    `forgeai/prompts/demo_synthesis/*.md`; `scripts/synthesize_demo_docs.py` regenerates the CSV
    (seed 20261127) and renders the PDFs (fpdf2, added to requirements) from `demos/procurement/sources/`.
  - Real runs (`--auto`, defaults, qwen2.5:3b, HR and procurement in parallel):
    HR: 22 evals; iter_0 17/22 (77%, mean 0.87); iter 1 strict_refusal 17/22 reverted; iter 2
    relax_refusal 18/22 accepted (fixed edge-04, 0 regressions); iter 3 widen_retrieval eval
    interrupted. Procurement: csv_lookup + calculator (weather/date rejected); 22 evals; iter_0 11/22
    (50%, mean 0.69); iter 1 llm_prompt_patch 11/22 reverted (fixed oos-01, regressed ans-12);
    iter 2 strict_refusal eval interrupted. Both optimizers were STOPPED by the user at the
    submission cutoff (no iterations.json / final_agent_config.json); `scripts/summarize_interrupted_run.py`
    (deterministic) wrote `iterations_partial.{json,md}` (decision inferred from the next iteration's
    config version) and the pipeline's PARTIAL `final_report.md`. Artifacts copied to `demos/*/run/`
    (+ console logs); working copies `runs/demo-*/` and `runs/_demo_logs/` are gitignored.
  - Bugs found by the demos/stress and fixed (details in `stress_test_report.md`): (1) empty LLM quote
    forced "unsupported" (now partial); (2) csv_lookup attached from one shared value word
    (`strong_table_evidence`); (3) table-column / heading topics refused (`CorpusSignals` rescue to
    partial; first procurement run aborted and re-run); (4) tool-less agents never cited sources
    (`decoding_schema`; HR eval/optimize re-run via resume, intake/agent/evals kept); (5) absolute
    `docs_dir` not portable (cwd-relative paths, cwd fallback, chat `--docs`). HR intake predates
    fixes 1 and 3 ("social media", "purchase orders" refused though mentioned).
  - Procurement weaknesses (3B agent, not fixed): never calls csv_lookup (reads CSV row chunks,
    sometimes the wrong row), soft refusals without `refused`, answers generic OOS questions.
  - `tests/stress/test_stress.py`: 5 whole-factory cases (unsupported / all-unsupported brief, tiny
    docs, messy docs, IT-helpdesk domain) + 3 unit tests; report headline warns below 20 cases.
  - Final README (mermaid architecture, requirement map, setup, commands, demo results, bias
    defenses, limitations, review cheat sheet), `REQUIREMENTS_CHECKLIST.md` (9/9 PASS, req. 6/7 with
    the interruption caveat). 405 tests passing.
  - Pre-submission safety pass: absolute machine paths (`docs_dir`, inventory `folder`, their .md
    views) in 28 committed run files (`demos/*/run/`, `runs/sample-ferry*/`) rewritten to repo-relative
    paths (no results touched); configs load from the repo root without `--docs`. No secrets, .env,
    credentials or emails in committed files; .venv, caches, sqlite, chroma, demo working copies ignored.
