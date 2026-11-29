# ForgeAI

**The Agent That Builds Agents.** ForgeAI takes a one-paragraph brief and a folder of documents
and builds a grounded retrieval agent, unattended. It then generates the agent's own evaluation
set, judges every answer, improves the agent with a regression-safe critic–optimizer, and writes
an honest report of what still fails.

### 🌐 [Live demo: forgeai-anshul.streamlit.app](https://forgeai-anshul.streamlit.app)
### 🎥 [Watch the 4–5 minute project walkthrough](https://drive.google.com/file/d/1_NUhCcO8w51ljDQrV8TX0-KSdJAeHa3V/view?usp=sharing)

📖 [Quick start](#quick-start) · [How it works](#how-it-works) ·
[Demo results](#demos-core-requirement-9) · [Requirements checklist](docs/REQUIREMENTS_CHECKLIST.md) ·
[Advanced features](docs/STEP12_STRETCH.md) ·
[Source on GitHub](https://github.com/GoelAnshul24/ForgeAI-Agent-Factory)

## Project status

| | |
|---|---|
| Core requirements | **9/9 PASS** ([checklist with evidence](docs/REQUIREMENTS_CHECKLIST.md)) |
| Automated tests | **525 passing** (`pytest`, mocked LLM, no network) |
| Real demos | **2 completed** unattended end-to-end runs: HR and ship-spares procurement |
| Public showcase | **Live**, read-only: [forgeai-anshul.streamlit.app](https://forgeai-anshul.streamlit.app) |
| Local full runtime | Ollama (`qwen2.5:3b`), or an OpenAI-compatible cloud model |

The demo pass rates are measured on ForgeAI's own generated eval sets (22 and 21 cases):
- **HR:** 17/22 final.
- **Procurement:** 19/21 final.

A small local 3B model is both the agent and the judge, so these are honest measurements of these
runs, not a claim of general accuracy. Every remaining failure is explained in the reports.

## How it works

```text
Brief + Documents
  → Intake          up to 5 clarifying questions → structured requirements
  → Groundability   which requested topics can the documents actually support?
  → Agent generation  declarative config: prompt, retrieval, only the tools it needs, output contract
  → Eval generation   20+ cases: answerable, out-of-scope refusals, edge cases
  → Judge           deterministic checks first, bias-hardened LLM judge for gray zones
  → Critic/Optimizer  classify failures → one targeted fix → re-evaluate → keep or revert (max 3)
  → Final agent + honest report
```

**Design principles:**
- Agents are validated JSON configurations run by one shared runtime. ForgeAI never generates
  executable code.
- Every LLM output that feeds the pipeline is schema-validated.
- Every prompt is a versioned file.
- Every change the optimizer keeps has to survive a per-case regression check.

The detailed component diagram is under [Architecture](#architecture).

## Features

**The agent factory (the 9 core requirements):**
- **Unattended generation:** one command from brief + documents to a tested agent, resumable and
  budgeted.
- **Groundability guard:** flags requested topics the documents can't support and turns them into
  refusals, before anything is built.
- **Declarative agent configs:** prompt, chunking/retrieval parameters, an output contract, and
  tools from a 4-tool registry. The two tool-selection layers attach only the tools the evidence
  supports.
- **Automatic eval generation:** 20+ cases with verified key facts and sources. Shortfalls are
  reported, never padded.
- **Deterministic + LLM judge:** defended against position, verbosity and self-preference bias,
  calibrated on labelled answers. Tool outputs count as evidence.
- **Regression-safe critic–optimizer:** reproducible decoding, flipped cases re-checked under both
  configs, and changes kept only on a confirmed gain.

**Engineering extras:**
- Hard execution budgets: calls, minutes, tokens and optimizer iterations.
- Optional human checkpoints with a provenance log.
- A bounded prompt tournament.
- A `regress` command for comparing agents.
- A reviewer package.
- Per-run observability.

**Interfaces:**
- A CLI, a REST API, a professional Streamlit UI, and a public read-only showcase.

## Live demo (public showcase)

**[forgeai-anshul.streamlit.app](https://forgeai-anshul.streamlit.app)** is the same Streamlit UI
in read-only showcase mode. It is built from the real, committed demo runs, and it needs no
model. Reviewers can explore:
- **Overview:** the pipeline and each core capability with the artifact that proves it.
- **Demo results:** the HR and procurement runs with requirements, groundability verdicts, agent
  configuration, baseline vs final scores, every optimizer decision, remaining failures and the
  final reports.
- **Run inspector:** pipeline stages, the telemetry panel (LLM calls, tokens, judge and tool calls)
  and observability.
- **Compare runs:** side-by-side metrics and configuration differences. Per-case changes appear
  only when the eval sets match.
- **Artifact explorer:** every text artifact of a run, path-restricted.
- **Chat:** answers the agents actually gave during their evaluation, labelled as recorded.
- **System status:** shows the mode and what is disabled.

**What's disabled in the showcase, and why:**
- Running the Agent factory (45–90 minutes of model time per agent) and live chat both need a model
  provider and would accept public input.
- So in the showcase they're shown but disabled, enforced in code.
- Both are fully available when you run ForgeAI locally with a configured model. See
  [Public showcase / deployment](#public-showcase--deployment).

### Video walkthrough

**[Watch the 4–5 minute walkthrough](https://drive.google.com/file/d/1_NUhCcO8w51ljDQrV8TX0-KSdJAeHa3V/view?usp=sharing)** (Google Drive). It covers:
- the ForgeAI architecture and pipeline;
- the HR and Procurement demo results;
- the Agent factory;
- the recorded, grounded agent examples;
- run comparison and the evaluation capabilities;
- the public showcase.

## Quick start

### Local full mode: factory, live chat, everything

Requirements: Python 3.11+ and [Ollama](https://ollama.com/download). Full details are in
[Setup](#setup-windows--powershell).

```powershell
ollama pull qwen2.5:3b
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env

# build an agent from a brief and a document folder (unattended)
.venv\Scripts\python -m forgeai run --brief-file brief.txt --docs path\to\docs --auto

# talk to the agent it built
.venv\Scripts\python -m forgeai.runtime.chat --config runs\<run_id>\final_agent_config.json

# or use the web UI (factory, inspector, live chat, comparison)
.venv\Scripts\python -m streamlit run forgeai/ui/app.py --server.address localhost
```

### Public showcase mode: read-only, no model needed

- Hosted: [forgeai-anshul.streamlit.app](https://forgeai-anshul.streamlit.app)
- Locally:
  `.venv\Scripts\python -m streamlit run showcase/streamlit_app.py --server.address localhost`
  (it sets `FORGEAI_SHOWCASE_MODE=true`). The showcase alone only needs
  `showcase/requirements.txt`.

## Interface

Screenshots of the live public showcase,
**[forgeai-anshul.streamlit.app](https://forgeai-anshul.streamlit.app)**.

### Overview

The ForgeAI pipeline at a glance: the core-requirement status (9/9), the test suite, the completed
demo runs, and each capability with the artifact that proves it.

![ForgeAI overview: pipeline, 9/9 core requirements, test status and completed demo runs](docs/images/forgeai-overview.png)

### Real demo results

The real, committed evaluation results of each demo. Tabs cover the requirements and groundability
verdicts, the agent configuration and tool decisions, the evaluation history (baseline and every
optimizer decision) and the final reports.

![ForgeAI demo results: HR demo with eval cases, pass rate, baseline, mean score and iterations](docs/images/forgeai-demo-results.png)

### Recorded agent examples

Answers the agents actually gave during their committed evaluation runs, with the judge's verdict,
confidence and supporting sources (and tool calls, for procurement). No live model is called in
the public showcase. Live chat is available in local full mode.

![ForgeAI recorded agent examples: recorded answers with judge verdict, confidence and sources](docs/images/forgeai-agent-examples.png)

The UI also includes the Agent factory (local full mode), Run inspector (stages, telemetry,
checkpoints), Compare runs, Artifact explorer and System status.

## Repository structure

```text
forgeai/            the factory: intake, generator, evals, judge, optimizer, runtime,
                    tools, reporting, pipeline, CLI (__main__), REST API (api/), web UI (ui/)
  prompts/          every LLM prompt as a versioned file
demos/              the two committed demos: brief, documents, complete run artifacts
showcase/           public showcase entry point + lightweight requirements
tests/              525 tests (mocked LLM), incl. stress, UI and showcase tests
scripts/            stage-by-stage utilities (setup check, eval, optimize, report, ...)
docs/               requirements checklist, Step 12 design, stress-test report, design
                    overview, assignment PDF, README screenshots (images/)
runs/               local runs (gitignored), plus the judge calibration and early sample runs
```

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
| 6 | Critic–optimizer loop | `forgeai/optimizer/` (`classifier`, 9 fix operators in `fixes` incl. the prompt tournament, `loop`) | `iter_<n>/agent_config.json`, `iterations.{json,md}`, `final_agent_config.json` |
| 7 | Honest reporting | `forgeai/reporting/report.py` | `final_report.md` |
| 8 | Runnable product | `forgeai/runtime/agent.py` + `chat.py` (loads any config), `forgeai/__main__.py`, `forgeai/api/app.py`, Streamlit UI `forgeai/ui/` | — |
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
| `--max-llm-calls N --max-minutes M --max-tokens T` | execution budget (tokens enforced when the provider reports usage) |
| `--checkpoints ... --checkpoint-file F` | optional human checkpoints (see [docs/STEP12_STRETCH.md](docs/STEP12_STRETCH.md)) |
| `--skip-optimize` | stop after the baseline eval |

**Exit codes:** 0 completed, 2 failed (a partial report is written), 3 blocked by the groundability
guard, 4 budget exhausted, 5 stopped at a human checkpoint.

On CPU with `qwen2.5:3b`, a full default run takes about 45–90 minutes.

## Chat with a generated agent

```powershell
.venv\Scripts\python -m forgeai.runtime.chat --config demos\procurement\run\final_agent_config.json
.venv\Scripts\python -m forgeai.runtime.chat --config demos\hr\run\final_agent_config.json
```

Run these from the repository root. Configs store `docs_dir` relative to it (for example
`demos/hr/docs`). `--docs <folder>` overrides the path when a config is used from somewhere else.

The runtime loads ANY `AgentConfig`:
- It rebuilds the index if needed.
- It instantiates only the listed tools.
- It enforces refusal thresholds and must-refuse topics in code.
- **Table prefetch:** when `csv_lookup` is attached, rows a question clearly names (an identifier
  like `PMP-3196`, or a row-identifying description) are looked up deterministically. They are
  added as a citable `tool:csv_lookup` passage, so table answers don't depend on the model
  remembering to call the tool.
- **Soft refusals:** an answer that only says the documents lack the information becomes a
  structured refusal (`refused: true`).
- It verifies citations. Claimed sources must be passages it saw or tools it actually ran.

Usage:
- `--debug` shows retrieved chunks with scores, tool calls and the decision path.
- `-q "question"` (repeatable) asks non-interactively.
- In the chat, `/reset` clears the conversation and `/quit` exits.

## Web UI (Streamlit)

A dashboard on top of the same factory, runtime and artifacts. It does not re-implement any stage:
results are read from the run folders, the Factory page starts the existing pipeline, and Chat uses
the generic runtime.

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run forgeai/ui/app.py --server.address localhost
```

The app opens at http://localhost:8501. It binds to localhost only, and Streamlit's usage
statistics are turned off (`.streamlit/config.toml`).

| Page | What it shows |
|---|---|
| **Overview** | What ForgeAI does, the pipeline, and each core capability with the artifact that proves it (checked on disk in both demos) |
| **Demo results** | The committed HR and procurement runs: metrics, requirements and groundability, agent config and tool decisions, baseline and every optimizer iteration (accepted or reverted), remaining failed cases with their failure category, and the rendered reports |
| **Agent factory** | Brief + document upload + optional settings (eval target, max iterations, LLM-call and time budgets) → **Build Agent** runs the real pipeline in a background thread, with live stage progress |
| **Run inspector** | The same results view for any run picked in the sidebar (demo or local `runs/<id>`) |
| **Chat with an agent** | Loads the run's `final_agent_config.json` (or `agent_config.json`) into the runtime; shows the answer, sources, confidence and refusals. Optional retrieval details: passages, scores, tool calls, decision steps |
| **Artifact explorer** | Every text artifact of the selected run, rendered or downloadable. Access is confined to that run folder |
| **System status** | Provider, model, whether the local Ollama model is available, eval decoding. No credential values are shown |

**Without running anything:** pick *HR demo* or *Procurement demo* to see their requirements,
configuration, scores, optimizer history and final reports. All numbers are read from
`demos/<name>/run/`. Demo results need no model; Chat needs Ollama with `qwen2.5:3b`.

**Factory:**
- Runs unattended (`--auto`): clarifying questions are answered with recorded assumptions.
- A full run takes roughly 45–90 minutes on CPU with the 3B model.
- The worker lives in the Streamlit process. If the app restarts, resume the run with
  `python -m forgeai run --run-id <id> --auto`.

**Chat:** select a run in the sidebar, then ask questions. The first message builds or loads the
document index, so it is slower.

## Public showcase / deployment

**Deployed at [forgeai-anshul.streamlit.app](https://forgeai-anshul.streamlit.app)** (Streamlit Community Cloud, entry point `showcase/streamlit_app.py`).

The same Streamlit UI runs in two modes, chosen with one environment variable. No source change
is needed, and no second app exists.

| | **Full mode** (default, local) | **Public showcase** (`FORGEAI_SHOWCASE_MODE=true`) |
|---|---|---|
| Purpose | build, evaluate and chat with agents | let reviewers explore real ForgeAI results safely |
| Model needed | Ollama `qwen2.5:3b` (or a cloud model) | none |
| Dependencies | `requirements.txt` | `showcase/requirements.txt` (no torch, chromadb or sentence-transformers) |
| Runs listed | committed demos + local `runs/` | committed demos only |
| Agent factory | builds agents (background run) | shown read-only: steps, inputs, settings; **Build Agent disabled, no uploads accepted** |
| Chat | live answers through the runtime | **live chat disabled**; recorded answers from the committed evaluation, labelled as recorded |
| Overview, Demo results, Run inspector, Compare runs, Artifact explorer | ✓ | ✓ (read-only, path-restricted) |
| System status | provider, Ollama and model checks | mode, "model runtime: not required", factory/chat disabled, demos available (no network probes) |

**Why things are disabled:**
- A public host has no local model.
- A factory run takes 45–90 minutes of model time and writes files.
- There is no authentication.

So the showcase never calls a model, never runs the pipeline, never accepts uploads and never
writes into the committed demos. The guards are in the backend (`ShowcaseDisabled`), not only
hidden buttons.

**Test the showcase locally** (same thing the host runs):

```powershell
.venv\Scripts\python -m streamlit run showcase/streamlit_app.py --server.address localhost
```

`showcase/streamlit_app.py` sets `FORGEAI_SHOWCASE_MODE=true` unless the environment already sets
it. Equivalent: `$env:FORGEAI_SHOWCASE_MODE="true"` and then the normal
`streamlit run forgeai/ui/app.py`.

**Deploy on Streamlit Community Cloud:**
1. Push the repository to GitHub (public, or private with Community Cloud access).
2. On share.streamlit.io choose **Create app** → deploy from GitHub → pick this repository and
   branch `main`.
3. Set the **main file path** to `showcase/streamlit_app.py`. Community Cloud then installs
   `showcase/requirements.txt` (the dependency file next to the entry point wins over the root
   one) and reads the root `.streamlit/config.toml`.
4. Under **Advanced settings**, choose Python 3.12. No secrets are needed. Optionally add
   `FORGEAI_SHOWCASE_MODE = "true"` as a secret; the entry point already sets it.
5. Deploy, then open the app URL and check Overview, Demo results (HR and Procurement), Chat
   (recorded answers) and System status (Mode: Showcase).

Community Cloud forces Streamlit's own usage statistics on (`browser.gatherUsageStats`). The
local setting turns them off.

**Optional container** (any Docker host; no secrets inside, runs as a non-root user):

```powershell
docker build -t forgeai-showcase .
docker run --rm -p 8501:8501 forgeai-showcase
```

**Restore full functionality:** run locally without the variable, using the normal setup above
(`ollama pull qwen2.5:3b`, `pip install -r requirements.txt`, then
`.venv\Scripts\python -m streamlit run forgeai/ui/app.py --server.address localhost`). A
hosted full version would additionally need authentication, a hosted model provider
(`FORGEAI_LLM_PROVIDER=cloud` with a secret key and budgets) and a separate worker for factory
runs. None of that is part of the showcase.

## Stretch / advanced features (optional, Step 12)

These go beyond the nine mandatory requirements; the unattended `run ... --auto` path above is
unchanged. Details, design and limits: [docs/STEP12_STRETCH.md](docs/STEP12_STRETCH.md).

| Feature | How to use | Output |
|---|---|---|
| **Execution budget** (calls, minutes, tokens, optimizer iterations; enforced on every LLM call) | `run ... --max-llm-calls 300 --max-minutes 60 --max-tokens 500000 --max-iterations 2` | `budget.json`, "Execution budget" in `final_report.md`; exit 4 when exhausted |
| **Human checkpoints** (opt-in: requirements, agent config, optimizer proposals) | `run ... --checkpoints requirements,agent_config` (terminal) or `--checkpoint-file decisions.json` | `checkpoints.json` with provenance; exit 5 when rejected |
| **Prompt tournament** (≤ 3 candidates on a fixed case subset, budget-aware) | automatic optimizer operator for prompt defects; or `python -m forgeai tournament runs\<id>` | `iter_<n>/tournament/tournament.{json,md}` |
| **Regression command** | `python -m forgeai regress --baseline <run/iter/results/config> --candidate <...> [--evals E]` | `regression.{json,md}`; exit 0 accept, 6 reject, 2 not comparable |
| **Run comparison** | Web UI → *Compare runs* | side-by-side metrics, config diff, per-case changes (same eval set only) |
| **Review package** | `python -m forgeai package <run> [--zip]` | curated `review/` folder (+ reproducible zip), no secrets, caches or vector store |
| **Observability summary** | automatic at the end of each run; `python -m forgeai observe <run>` | `observability.{json,md}`; *Run telemetry* panel in the Run inspector |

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
| `scripts/summarize_interrupted_run.py runs/<id>` | for a run stopped mid-optimizer: reconstruct the iteration log and write a PARTIAL report (no LLM) |

## Demos (core requirement 9)

Two very different briefs and document sets, each run end to end by the real pipeline with
qwen2.5:3b. Every output is committed under `demos/<name>/run/`.

The documents are fictional, synthesized from the committed prompts in
`forgeai/prompts/demo_synthesis/` (see the README there).

```powershell
.venv\Scripts\python -m forgeai run --brief-file demos\hr\brief.txt --docs demos\hr\docs --auto --run-id hr-v2 --target 0.95
.venv\Scripts\python -m forgeai run --brief-file demos\procurement\brief.txt --docs demos\procurement\docs --auto --run-id procurement-v2 --target 0.95
```

`--target 0.95` raises the optimizer's stop target above the 0.85 default. Procurement's baseline
(90%) already met 0.85, so with the default the loop would have stopped without trying a fix. The
iteration cap stays at 3, and every change is still accepted or reverted on measured results.

| Demo | Documents | Planted test | Tools chosen |
|---|---|---|---|
| **HR, shore staff** (`demos/hr/`) | 3 markdown policies: leave, code of conduct, travel & expenses | brief also asks for pension contributions and the salary review timetable, which the docs do not cover | none: no table, no date or weather need; all 4 tools rejected with reasons |
| **Ship-spares procurement** (`demos/procurement/`) | 160-row parts catalogue CSV + 2 supplier PDFs (terms & pricing; delivery, warranty, returns) | lookups by part or description; order totals with volume discounts | `csv_lookup` + `calculator`; weather and current_date rejected with reasons |

### Results

These are real single runs. qwen2.5:3b is both the agent and the judge, and `same_model` is
flagged. Every eval ran with reproducible agent decoding (temperature 0, seed 7). Every case whose
verdict flipped between two configs was re-run under both configs, and only reproduced flips
counted.

| Demo | Eval cases (target 24) | Baseline `iter_0` | Iteration 1 | Iteration 2 | Final accepted |
|---|---|---|---|---|---|
| HR | **22**: 12 answerable, 4 out-of-scope, 6 edge (3 ambiguous, 2 cross-document, 1 false premise); shortfall out-of-scope 2 | **17/22 (77%)**, mean 0.86 | `llm_prompt_patch` ("consider all relevant cases and scenarios…"): 17/22, fixed oos-02, broke oos-03 (both reproduced) → **reverted** | `question_support` (refuse below 34% question-term coverage): 17/22, no case changed → **reverted** | **17/22 (77%)** = baseline config |
| Procurement | **21**: 12 answerable, 6 out-of-scope, 3 edge (ambiguous, false premise, numeric lookup); shortfall edge 3 | **19/21 (90%)**, mean 0.96 | `widen_retrieval` (top_k 5→7, floor 0.25→0.20): 17/21, broke ans-05 and oos-04 (both reproduced) → **reverted** | `keyword_query`: 19/21, no case changed → **reverted** | **19/21 (90%)** = baseline config |

How to read this table:
- **Both loops stopped after two consecutive reverts**, which is the designed stop rule. Neither
  reached a third iteration.
- No proposed change was a net improvement, so each final config (`final_agent_config.json`) is the
  generated agent, unchanged.
- No flip was "unstable" in these runs. With reproducible decoding, the re-check reproduced every
  flip, so each decision rests on behaviour that repeats, not on one sampled answer.
- `iterations.md` lists every change: what, why, failures addressed, config diff, pass rate and
  mean before/after, cases fixed, regressed and unstable, and the decision.
- Procurement's 90% is above the report's 85% inflation threshold, so its `final_report.md`
  explains why the number may be inflated.

### Before and after the audit fixes

The eval and optimize stages were re-run after the remaining-failure audit (fixes 11–14 in
[docs/stress_test_report.md](docs/stress_test_report.md)). Intake, agents and eval sets were kept unchanged: the eval sets were not
regenerated to improve scores.

| Demo | Previous v2 baseline → final | After audit fixes: baseline → final |
|---|---|---|
| HR | 17/22 → 17/22 | 17/22 → 17/22 (same 5 failures) |
| Procurement | 18/21 → 18/21 | 19/21 → 19/21 (edge-02 now passes) |

- **Procurement edge-02** now passes, but the result needs a caveat.
  - Reproducible decoding produced a slightly different answer.
  - The tool rows now reach the judge as readable evidence, so every number in the answer was
    verified against them.
  - The answer's last clause is still muddled ("…but not exceeding the min_order_qty").
    Word-overlap grounding cannot catch a logic error like that, so this pass is partly lenient.
- **HR's previous iteration-2 "fix" of oos-02 was noise.** It was not a pre-LLM refusal: the
  sampled answer was worded slightly differently and the judge accepted it. With reproducible
  decoding, `question_support` changes no case.

### What still fails, and why

The full evidence for each failure is in `final_report.md`. Category letters are from the audit:
A = ForgeAI defect, B = small-model limitation, C = weak generated eval case, D = acceptable.

**HR (5): none is a ForgeAI defect.**
- ans-01 **(C)**: "minimum notice for leave requests". The agent gave the correct 3-working-day
  rule, but the expected answer covers only the other notice rule.
- oos-02 **(C)**: "employee benefits not covered in the documents" asks about the documents
  themselves. The agent listed its refused topics. The new eval-gen gate (fix 13) rejects such
  questions.
- edge-01 **(B)**: the model put grandparents, in-laws, aunts and uncles in the 5-day
  bereavement tier, contradicting the passage it had.
- edge-03 **(C)**: "How long can I keep stuff before I gotta give it back?" expects unrelated
  disciplinary facts, and its source is not retrievable for the question. Fix 14 drops such drafts.
- edge-04 **(C, with B)**: asks for a "total time frame" that does not exist. The agent also gave
  travel approval a wrong "30 days".

**Procurement (2):**
- ans-11 **(B)**: the "procurement officers, up to 15,000 EUR" sentence was in the top passage, but
  the answer gave only the other two approval tiers.
- edge-01 **(C, with B)**: "How long does it take to get a part from Kestrel?" has no single
  answer, because lead time varies by part. The expected "13" is one row's value; the agent gave
  another Kestrel part's 5 days as if general.

**Model limits, not pipeline defects:**
- The model still never *initiates* a tool call, and it does arithmetic itself rather than calling
  the calculator.
- The runtime's deterministic `csv_lookup` prefetch ran on 6 procurement cases, and all 6 passed.
  Its contribution is not isolated, though:
  - each expected fact also occurs somewhere in the retrieved passages;
  - several expected facts are single small numbers ("1", "5") that many rows share;
  - the model cited `parts_catalogue.csv`, not the tool.
- Soft-refusal detection turned 2 hedged non-answers into structured refusals, both on
  out-of-scope cases (procurement oos-01, HR oos-04).
- The judge is the same 3B model. It agrees with labelled calibration answers 8 times out of 10,
  unchanged after the evidence fix.

### Groundability in the demos

- **HR:** "pension contributions" was flagged unsupported and refused, as planned. "Salary review
  timetable" was judged *partial*, not unsupported:
  - "basic salary" and "reviewed individually" both appear in the Sick Leave section.
  - The guard's scattered-word limitation is described in [docs/stress_test_report.md](docs/stress_test_report.md).
  - At runtime, "When is the annual salary review?" is still refused (checked live, as
    `soft_refusal`).
- **Procurement:** all 11 requested topics were kept. Lead time, stock level and payment terms were
  kept through the table-column / exact-phrase rescue, and nothing was refused wrongly.

### Run history

- **v1** (commit `e3609f1`): the original submission. Its optimizer runs were cut short by
  the submission deadline.
  - v1 procurement scored 11/22 on a different eval set, with a different agent.
- **v2** (commit `fdc6f06`): fresh runs after the v2 hardening (fixes 6–10 in
  [docs/stress_test_report.md](docs/stress_test_report.md)). Procurement reached 18/21.
  - That is **not** a controlled comparison with v1: the eval set was regenerated, intake and the
    agent were new, and the runtime changed.
  - Replaying the v2 runtime fixes on v1's 11 failures shows what they can explain:
    - soft refusals would turn 1 failure into a pass;
    - the prefetch supplies the expected rows for 3 more;
    - nothing in v2 addresses the other 7.
  - So, measured on the v1 questions, the fixes account for at most about 15/22. Most of the
    v1 → v2 jump comes from the new eval set and agent.
- **v2 + audit fixes** (these artifacts): eval, optimize and report were re-run through the
  pipeline's resume after fixes 11–14. Intake, generation and eval generation were not re-run.
  - `logs/console_part1_*` (intake → evalgen), `console_part2_*` (first v2 eval → report) and
    `console_part3_*` (this re-run) cover the three parts.
- **No results were hand-edited.** The only change was rewriting absolute machine paths in a few
  files written before the path fix (fix 10) to repo-relative ones.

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
  - `qwen2.5:3b` writes some contrived ambiguous or cross-document eval questions (four of HR's
    five remaining failures are weak generated cases; fixes 13–14 now reject two of those kinds).
  - It is a strict judge of paraphrases ("five days" vs "5 days").
  - A bigger or cloud model is one `.env` change away.
- **Judge = agent model** with a single local model. Self-preference is flagged, not eliminated.
- **Scores carry run-to-run variance.** Eval sets have about 20–24 generated cases, and evalgen
  is sampled. Evals decode the agent reproducibly (temperature 0, fixed seed), and the optimizer
  re-checks every flipped case. Still, a different eval set or model version moves scores by a
  case or two. The report says so and never states a bare 100%.
- **Prompt rules from the optimizer** can shift behaviour across many cases. That is why every
  change is re-evaluated per case and reverted on net regressions, so many iterations end
  "REVERTED".
- **Synonym gaps in the groundability guard.** Topics phrased with words absent from the docs (for
  example "fire-fighting equipment" vs "fire protection") can be judged partial or unsupported.
- **The API worker is an in-process thread.** A server restart loses running jobs; resume with
  `python -m forgeai run --run-id <id>`. The API has no authentication.
- **Scanned PDFs are skipped** (no OCR). Unsupported or broken files are listed in the inventory.
- **The model never initiates tool calls.** Table rows reach it through the runtime prefetch, and
  it does arithmetic (order totals, discounts) itself instead of calling the calculator. The judge
  flags any resulting number that isn't in the passages or tool outputs.
- **Scattered-word false positives in the guard.** A topic whose words appear in unrelated
  sentences can be judged partial instead of unsupported (HR "salary review timetable"). Runtime
  refusal still catches the questions.
- **The question-support check is off by default.** It separates most out-of-scope questions but
  would also refuse loosely paraphrased ones, so only the optimizer turns it on, when measured to
  help. In both demos it changed no case, and it was reverted.
- Stress-test findings and fixes are in [docs/stress_test_report.md](docs/stress_test_report.md).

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

# 4. or explore everything (including runs\review) in the web UI
.venv\Scripts\python -m streamlit run forgeai/ui/app.py --server.address localhost

# if interrupted: the same command with the same --run-id resumes
# if short on time: add --max-iterations 1 or --max-minutes 45 (the report states what was cut)
```

The 9-requirement PASS/FAIL checklist with file evidence is in [docs/REQUIREMENTS_CHECKLIST.md](docs/REQUIREMENTS_CHECKLIST.md). The
stress cases, and the bugs they found and fixed, are in [docs/stress_test_report.md](docs/stress_test_report.md).
