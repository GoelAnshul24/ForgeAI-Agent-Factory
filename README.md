# ForgeAI: The Agent That Builds Agents

ForgeAI turns a one-paragraph brief plus a folder of documents into a working, tested
retrieval agent. It interviews the requester, checks which topics the documents can
support, generates a declarative agent definition and an eval set, then judges and
optimizes the agent (max 3 iterations) and writes an honest quality report.

> Status: **Step 9 of 11**. Foundation, document processing + retrieval index, tool registry,
> intake interviewer + groundability guard, agent generator, generic runtime + chat runner,
> eval generator, judge, critic-optimizer loop + final report.

## Setup (Windows / PowerShell)

1. Install Python 3.11+ and [Ollama](https://ollama.com/download).
2. Pull a small local model:
   ```powershell
   ollama pull qwen2.5:3b
   ```
   (`llama3.2` also works; set `FORGEAI_OLLAMA_MODEL` accordingly.)
3. Create the environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   copy .env.example .env
   ```
4. Verify:
   ```powershell
   .venv\Scripts\python scripts\check_setup.py
   .venv\Scripts\python -m pytest -q
   ```

To use a cloud model instead, set `FORGEAI_LLM_PROVIDER=cloud` plus
`FORGEAI_CLOUD_BASE_URL`, `FORGEAI_CLOUD_API_KEY` and `FORGEAI_CLOUD_MODEL` in `.env`.
Failed cloud calls fall back to Ollama automatically.

## Inspect and query a document folder

```powershell
.venv\Scripts\python scripts\index_folder.py "C:\path\to\your\docs"
```
Prints an inventory (file types, pages, chunks, CSV columns, LLM topic summaries), indexes
the folder into ChromaDB, then opens a `query>` prompt that returns the top-k chunks with
similarity scores. Useful options: `--no-llm`, `--strategy fixed|paragraph|sentence_window`,
`--chunk-size 800`, `--overlap 120`, `--top-k 5`, `--min-score 0.3`, `-q "question"` (repeatable,
non-interactive). Supported files: .pdf, .md, .txt, .csv, .docx (others are listed as skipped).

## Run intake (requirements + groundability guard)

```powershell
.venv\Scripts\python scripts\run_intake.py "C:\path\to\docs" --brief-file brief.txt --auto
```
`--auto` runs unattended (the LLM proposes answers to its own clarifying questions and records
them as assumptions). Use `--answers-file answers.json` for pre-written answers, or omit both for
an interactive dialogue. `--policy block|downgrade_to_refuse|warn` controls what happens to topics
the documents cannot support (default: move them to must-refuse). Artifacts land in
`runs/<run_id>/` (`requirements.md`, `groundability_report.md`, ...). Exit code 3 = blocked.

## Generate the agent

```powershell
.venv\Scripts\python scripts\run_generate.py runs\<run_id>
```
Reads the intake artifacts of a run and writes `agent_config.json` (the declarative agent),
`agent_config.md` (readable: tool decisions with reasons, parameters with rationale, full system
prompt) and `generation_log.json`, then indexes the documents with the chosen chunking
(`--no-index` to skip).

## Generate the eval set

```powershell
.venv\Scripts\python scripts\run_evalgen.py runs\<run_id> --target 24
```
Writes `evals.json`, `evals.md` and `eval_generation_log.json`. Cases are generated from the
documents (answerable facts, must-refuse questions, ambiguous / two-document / false-premise /
numeric edge cases) and must pass deterministic gates (key facts found in the source chunk, no
answer leaks, no near-duplicates, out-of-scope questions really unanswerable). Dropped cases are
logged with a reason; a shortfall is reported, never padded.

## Judge the agent

```powershell
.venv\Scripts\python scripts\calibrate_judge.py
.venv\Scripts\python scripts\run_eval.py runs\<run_id> --iteration 0
```
Calibration measures the judge on labelled answers (`runs/judge_calibration.md`); `run_eval`
answers every eval case and writes `iter_<n>/scorecard.md` (deterministic checks first, an LLM judge
only for gray zones, bias defenses documented in `forgeai/judge/llm_judge.py`).

## Optimize and report

```powershell
.venv\Scripts\python scripts\run_optimize.py runs\<run_id>
```
Classifies every failure (retrieval miss / wrong refusal / hallucination / prompt defect),
applies one targeted config change per iteration (max 3), keeps it only if the score improves
without net regressions, logs everything to `iterations.md`, and writes `final_report.md`.

## Chat with a generated agent

```powershell
.venv\Scripts\python -m forgeai.runtime.chat --config runs\<run_id>\agent_config.json
```
The same runtime loads any agent config. Add `--debug` to see retrieved chunks with scores, tool
calls and the decision path; `-q "question"` (repeatable) asks non-interactively. In the chat,
`/reset` clears the conversation and `/quit` exits. Example configs that work without running the
factory: `tests\fixtures\agents\station_agent.json`, `tests\fixtures\agents\library_agent.json`.

## Layout
See `CLAUDE.md` for the architecture, conventions and progress log.
