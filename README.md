# ForgeAI: The Agent That Builds Agents

ForgeAI turns a one-paragraph brief plus a folder of documents into a working, tested retrieval
agent. One command, unattended, does all of this:

- interviews the requester (≤ 5 questions);
- checks which requested topics the documents can actually support;
- generates a **declarative** agent definition: system prompt, chunking/retrieval parameters, only
  the tools it needs, and an output contract;
- generates its own eval set (≥ 20 cases);
- judges the agent with deterministic checks plus a bias-hardened LLM judge;
- improves it with a critic–optimizer loop (max 3 iterations, each change kept only if it helps);
- writes an honest final report.

Agents are validated JSON configs run by one shared runtime. ForgeAI never generates executable
code. Everything runs locally on a small model (Ollama, `qwen2.5:3b`). An OpenAI-compatible cloud
model can be used instead, with automatic fallback to Ollama.

## Architecture

```mermaid
flowchart LR
    B[brief.txt] --> I
    D[(docs folder<br/>pdf md txt csv docx)] --> L[loaders + inventory<br/>docproc/]
    L --> X[(Chroma index<br/>MiniLM embeddings)]
    L --> I[Intake interviewer<br/>intake/interviewer.py]
    I --> G[Groundability guard<br/>intake/groundability.py]
    X --> G
    G -->|requirements.json<br/>groundability_report| A[Agent generator<br/>generator/]
    R[Tool registry<br/>csv_lookup calculator<br/>weather current_date] --> A
    A -->|agent_config.json| E[Eval generator<br/>evals/]
    E -->|evals.json| J[Judge<br/>judge/]
    A --> RT[Generic runtime<br/>runtime/agent.py]
    RT --> J
    J -->|scorecard + failures| O[Critic–optimizer<br/>optimizer/]
    O -->|patched config, re-eval,<br/>accept or revert| J
    O --> REP[final_report.md<br/>reporting/]
    RT --> CHAT[chat CLI / REST API]
    subgraph Orchestration
      P[pipeline.py run_factory<br/>resumable, budgeted, SQLite stages]
    end
```

Every LLM output that feeds the pipeline goes through `LLMClient.generate_json`, which validates it
against a schema and retries with repair. Every prompt is a versioned file in `forgeai/prompts/`.
Every LLM call logs its tokens and latency.

## The 9 core requirements → where they live

| # | Requirement | Implementation | Artifacts per run (`runs/<id>/`) |
|---|---|---|---|
| 1 | Intake interviewer | `forgeai/intake/interviewer.py`, `pipeline.py`; prompts `intake_questions`, `intake_auto_answers`, `requirements_writer`, `requirements_coverage` | `clarifying_questions.json`, `requirements.{json,md}` |
| 2 | Groundability guard | `forgeai/intake/groundability.py` (retrieval score + term coverage + LLM quote check, policies block / downgrade_to_refuse / warn) | `groundability_report.{json,md}`, `groundability.json` |
| 3 | Agent generator | `forgeai/generator/` (heuristics, two-layer `tool_selection`, hybrid `system_prompt`, `conflicts`, `validator`); schema `forgeai/schemas/agent_config.py` | `agent_config.{json,md}`, `generation_log.json` |
| 4 | Eval generator (≥ 20) | `forgeai/evals/` (stratified sampling, fact-verification gates, dedupe, shortfall reporting); prompts `eval_*.v1.md` | `evals.{json,md}`, `eval_generation_log.json` |
| 5 | Judge with bias defenses | `forgeai/judge/` (`deterministic`, `llm_judge`, `scoring`, `calibration`) | `iter_<n>/scorecard.{json,md}`, `results.json`, `runs/judge_calibration.md` |
| 6 | Critic–optimizer loop | `forgeai/optimizer/` (`classifier`, 7 fix operators in `fixes`, `loop`) | `iter_<n>/agent_config.json`, `iterations.{json,md}`, `final_agent_config.json` |
| 7 | Honest reporting | `forgeai/reporting/report.py` | `final_report.md` |
| 8 | Runnable product | `forgeai/runtime/agent.py` + `chat.py` (loads any config), `forgeai/__main__.py`, `forgeai/api/app.py` | — |
| 9 | Two full demos | `demos/hr/`, `demos/procurement/` (docs, brief, complete run artifacts) | `demos/*/run/` |

## Setup (Windows / PowerShell)

1. Install Python 3.11+ and [Ollama](https://ollama.com/download).
2. Pull the default model:
   ```powershell
   ollama pull qwen2.5:3b
   ```
3. Create the environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   copy .env.example .env
   ```
4. Verify. The first run downloads the MiniLM embedding model once.
   ```powershell
   .venv\Scripts\python scripts\check_setup.py
   .venv\Scripts\python -m pytest -q
   ```

**Cloud model (optional):** set `FORGEAI_LLM_PROVIDER=cloud` plus `FORGEAI_CLOUD_BASE_URL`,
`FORGEAI_CLOUD_API_KEY` and `FORGEAI_CLOUD_MODEL` in `.env`. Failed cloud calls fall back to Ollama.

**Separate judge model:** set `FORGEAI_JUDGE_PROVIDER` and `FORGEAI_JUDGE_MODEL`. This is
recommended, because with one model the judge is the agent's own model, and the scorecard flags
that.

## Run the factory (one command, unattended)

```powershell
.venv\Scripts\python -m forgeai run --brief-file brief.txt --docs "C:\path\to\docs" --auto
```

**Stages.** intake → generate → evalgen (24 cases by default) → baseline eval (`iter_0`) →
optimizer (≤ 3 iterations) → report. Progress prints live, and everything lands in
`runs/<run_id>/`.

**Options:**

| Option | Effect |
|---|---|
| `--run-id ID` | names the run; re-running with the same id resumes and skips finished stages |
| `--interactive` / `--answers-file answers.json` | instead of `--auto` |
| `--eval-target N` | number of eval cases to aim for |
| `--max-iterations N` | optimizer iterations (≤ 3) |
| `--max-llm-calls N --max-minutes M` | safety budget |
| `--skip-optimize` | stop after the baseline eval |

**Exit codes:** 0 completed, 2 failed (a partial report is written), 3 blocked by the groundability
guard, 4 budget exhausted.

On CPU with `qwen2.5:3b`, a full default run takes about 45–90 minutes.

## Chat with a generated agent

```powershell
.venv\Scripts\python -m forgeai.runtime.chat --config demos\procurement\run\agent_config.json
.venv\Scripts\python -m forgeai.runtime.chat --config demos\hr\run\iter_2\agent_config.json
```

Run these from the repository root. Configs store `docs_dir` relative to it (for example
`demos/hr/docs`). `--docs <folder>` overrides the path when a config is used from somewhere else.

The runtime loads ANY `AgentConfig`:
- It rebuilds the index if needed.
- It instantiates only the listed tools.
- It enforces refusal thresholds in code.
- It verifies citations.

Usage:
- `--debug` shows retrieved chunks with scores, tool calls and the decision path.
- `-q "question"` (repeatable) asks non-interactively.
- In the chat, `/reset` clears the conversation and `/quit` exits.

## REST API

```powershell
.venv\Scripts\python -m forgeai serve --port 8000     # OpenAPI docs at http://127.0.0.1:8000/docs
```

```bash
curl -X POST localhost:8000/runs -H "Content-Type: application/json" -d '{"brief": "..."}'   # -> run_id
curl -X POST localhost:8000/runs/$RUN/documents -F files=@guide.md -F files=@prices.csv
curl localhost:8000/runs/$RUN/questions                     # optional clarification
curl -X POST localhost:8000/runs/$RUN/answers -H "Content-Type: application/json" -d '{"answers": ["..."]}'
curl -X POST localhost:8000/runs/$RUN/start -H "Content-Type: application/json" -d '{}'   # 202
curl -N localhost:8000/runs/$RUN/events                     # Server-Sent Events progress
curl localhost:8000/runs/$RUN/status
curl localhost:8000/runs/$RUN/files/final_report.md
curl -X POST localhost:8000/runs/$RUN/chat -H "Content-Type: application/json" -d '{"message": "..."}'
```

## Stage-by-stage scripts (debugging)

| Script | What it does |
|---|---|
| `scripts/index_folder.py <docs>` | inventory and an interactive retrieval probe |
| `scripts/run_intake.py <docs> --brief-file b.txt --auto` | intake only |
| `scripts/run_generate.py runs/<id>` | generate the agent |
| `scripts/run_evalgen.py runs/<id> --target 24` | generate evals |
| `scripts/calibrate_judge.py` | judge calibration on labelled answers |
| `scripts/run_eval.py runs/<id> --iteration 0` | judge one iteration |
| `scripts/run_optimize.py runs/<id>` | optimizer + report |
| `scripts/make_report.py runs/<id>` | rebuild `final_report.md` |
| `scripts/try_tools.py` | exercise the 4 registry tools |
| `scripts/synthesize_demo_docs.py` | rebuild the demo catalogue CSV and supplier PDFs |

## Demos (core requirement 9)

Both demos were run with the commands below and default settings (24-case eval target, 3
iterations, `--auto`). Their outputs are committed under `demos/<name>/run/`.

- **Procurement:** the committed run is the second one. The first was aborted at intake after it
  exposed a groundability bug (fix 3 in `stress_test_report.md`).
- **HR:** the eval, optimize and report stages were re-run through the pipeline's resume after
  the runtime citation fix (fix 4). Its intake, agent and eval set come from the original run.
- **No results were hand-edited.** Only absolute machine paths were rewritten to repo-relative
  ones (see Known limitations).

The documents are fictional and were synthesized from the committed prompts in
`forgeai/prompts/demo_synthesis/` (see the README there).

```powershell
.venv\Scripts\python -m forgeai run --brief-file demos\hr\brief.txt --docs demos\hr\docs --auto --run-id demo-hr
.venv\Scripts\python -m forgeai run --brief-file demos\procurement\brief.txt --docs demos\procurement\docs --auto --run-id demo-procurement
```

| Demo | Documents | Planted test | Tools chosen |
|---|---|---|---|
| **HR, shore staff** (`demos/hr/`) | 3 markdown policies: leave, code of conduct, travel & expenses | brief asks for pension contributions and the salary review timetable, which the docs do not cover | none (no table, no date or weather need) |
| **Ship-spares procurement** (`demos/procurement/`) | 160-row parts catalogue CSV + 2 supplier PDFs (terms & pricing; delivery, warranty, returns) | lookups by part number, order totals with volume discounts | `csv_lookup` + `calculator` (weather and current_date rejected with reasons) |

**Results.** These are real, single runs with qwen2.5:3b as both agent and judge (`same_model`
flagged).

| Demo | Eval cases (target 24) | Baseline `iter_0` | Iteration 1 | Iteration 2 | Iteration 3 |
|---|---|---|---|---|---|
| HR | **22** (12 answerable, 5 out-of-scope, 5 edge; shortfall edge 1, oos 1) | **17/22 (77%)**, mean 0.87 | strict_refusal (min_top_score 0.30→0.35 + refusal rule): 17/22, no case changed → **reverted** | relax_refusal (0.30→0.25 + "answer partial context" rule): **18/22 (82%)**, mean 0.89, fixed edge-04, 0 regressions → **accepted** | widen_retrieval (top_k 5→7, floor 0.25→0.20) on top of iter 2: config written, **eval interrupted** |
| Procurement | **22** (12 answerable, 6 out-of-scope, 4 edge; shortfall edge 2) | **11/22 (50%)**, mean 0.69 | llm_prompt_patch ("include all relevant information and sources"): 11/22, mean 0.72, fixed oos-01, regressed ans-12 → **reverted** | strict_refusal (0.30→0.35 + rule): config written, **eval interrupted** | — |

How to read this table:
- **Both optimizer runs were stopped at the submission cutoff**, before the loop wrote
  `iterations.json` / `final_agent_config.json`.
- `demos/*/run/iterations_partial.md` is a deterministic reconstruction
  (`scripts/summarize_interrupted_run.py`, no LLM): config diffs, per-case fixed/regressions, and
  the loop's accept/revert decision inferred from the next iteration's config version.
- `final_report.md` is the pipeline's own PARTIAL report. It scores the baseline `iter_0`.
- **Latest accepted state:**
  - HR: `demos/hr/run/iter_2/agent_config.json` (18/22).
  - Procurement: the baseline, `demos/procurement/run/agent_config.json` (11/22).

What fails, and why:
- **Procurement:**
  - The 3B model never called `csv_lookup`. It read prices and lead times from retrieved CSV row
    chunks, sometimes from the wrong row.
  - It "soft-refused" out-of-scope questions ("the contexts do not contain…") without setting
    `refused` (4 missed refusals).
  - It answered generic questions from loosely related passages.
- **HR:**
  - The remaining failures are 1 cross-document case, 1 missed refusal, 1 wrongful refusal and
    partial facts.
  - The HR intake ran before guard fixes 1 and 3 in `stress_test_report.md`, so "social media" and
    "purchase orders" were refused although the code of conduct mentions both.
  - "Salary review timetable" was not kept as a separate topic; "pension contributions" was
    flagged and refused as intended.

Read these for the full story:
- `demos/<name>/run/final_report.md`: groundability flags, tool decisions, and remaining failures
  by category with examples.
- `iterations_partial.md`: every optimizer change with its before/after score.
- `logs/`: console output and events. HR's eval stage was re-run through the pipeline's resume
  after the runtime citation fix (`console_part1_*` / `console_part2_*`).

## Judge: bias defenses

1. **No pairwise comparisons.** One answer, one criterion per call (correct / grounded / refusal),
   so there is no position bias.
2. **Configurable judge model.** `FORGEAI_JUDGE_PROVIDER` / `FORGEAI_JUDGE_MODEL` set it.
   `same_model` is flagged in every scorecard and report when the judge equals the agent model
   (self-preference risk).
3. **Length and style are ignored.** The rubric says to ignore them. Deterministic fact coverage
   outweighs the LLM, which counters verbosity bias.
4. **Votes over shuffled facts.** `FORGEAI_JUDGE_VOTES` (3) calls with seeded, shuffled fact order
   and a majority vote; ties count as "no".
5. **Blind judging.** The judge sees only the question, the reference facts and the answer text,
   never the agent's confidence, sources or refusal flag.
6. **Deterministic first.**
   - Refusal detection, number-exact fact coverage, source checks, and number-level grounding
     against the passages and tool outputs the agent actually saw.
   - Clear deterministic verdicts are final. The LLM decides only gray zones, and disagreements are
     logged.
7. **Calibration.** 10 labelled synthetic answers, covering verbose vs short, hallucinated number,
   paraphrase, wrongful/missed refusal, and partial answers. Current agreement is 8/10 with
   qwen2.5:3b (`runs/judge_calibration.md`). The reliability is copied into every scorecard.

## Known limitations

- **Small local model.**
  - `qwen2.5:3b` writes some contrived ambiguous or cross-document eval questions.
  - It sometimes does arithmetic itself instead of calling the calculator.
  - It is a strict judge of paraphrases ("five days" vs "5 days").
  - A bigger or cloud model is one `.env` change away.
- **Judge = agent model** with a single local model. Self-preference is flagged, not eliminated.
- **Scores carry run-to-run variance.** Eval sets have about 20–24 generated cases, and both
  evalgen and the agent are sampled. A few points of difference is noise. The report says so and
  never states a bare 100%.
- **Prompt rules from the optimizer** can shift behaviour across many cases. That is why every
  change is re-evaluated per case and reverted on net regressions, so many iterations end
  "REVERTED".
- **Synonym gaps in the groundability guard.** Topics phrased with words absent from the docs (for
  example "fire-fighting equipment" vs "fire protection") can be judged partial or unsupported.
- **The API worker is an in-process thread.** A server restart loses running jobs; resume with
  `python -m forgeai run --run-id <id>`. The API has no authentication.
- **Scanned PDFs are skipped** (no OCR). Unsupported or broken files are listed in the inventory.
- **Demo optimizer runs were interrupted** at the submission cutoff. The per-iteration evidence is
  complete up to the last evaluated iteration, but no `final_agent_config.json` was written.
- **Committed run artifacts were path-normalised.** The runs recorded the generating machine's
  absolute paths (`docs_dir`, inventory folder). Before submission, these were rewritten to
  repo-relative paths (`demos/hr/docs`, `samples/coastal_ferry`). Only those path strings changed;
  no scores or results did.
- Stress-test findings and fixes are in `stress_test_report.md`.

## How to run at the review (cheat sheet)

```powershell
# 0. once: model + deps
ollama pull qwen2.5:3b
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\check_setup.py

# 1. the unseen brief + folder, fully unattended
.venv\Scripts\python -m forgeai run --brief-file C:\review\brief.txt --docs C:\review\docs --auto --run-id review

# 2. read the results
notepad runs\review\final_report.md
#    also: runs\review\requirements.md, groundability_report.md, agent_config.md, evals.md, iterations.md

# 3. talk to the agent it built
.venv\Scripts\python -m forgeai.runtime.chat --config runs\review\final_agent_config.json --debug

# if interrupted: the same command with the same --run-id resumes
# if short on time: add --max-iterations 1 or --max-minutes 45 (the report states what was cut)
```

The 9-requirement PASS/FAIL checklist with file evidence is in `REQUIREMENTS_CHECKLIST.md`. The
stress cases, and the bugs they found and fixed, are in `stress_test_report.md`.
