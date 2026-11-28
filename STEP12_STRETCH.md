# Step 12: stretch / advanced features

These features are **optional**. They go beyond the nine mandatory requirements (see
`REQUIREMENTS_CHECKLIST.md`). They reuse the existing pipeline, Judge, optimizer and runtime.
None of them is specific to a domain or demo. The default unattended path is unchanged:

```powershell
.venv\Scripts\python -m forgeai run --brief-file brief.txt --docs docs --auto
```

Every feature is tested without a real LLM in `tests/test_step12.py`, and the UI parts in
`tests/test_ui.py`. No demo was re-run or edited for Step 12.

## 1. Execution budget (`forgeai/llm/budget.py`)

| Limit | Option / setting | Enforced by |
|---|---|---|
| LLM calls | `--max-llm-calls`, `FORGEAI_BUDGET_MAX_LLM_CALLS` (600) | `BudgetedClient`, before every call |
| Wall time | `--max-minutes`, `FORGEAI_BUDGET_MAX_MINUTES` (180) | `BudgetedClient`, before every call |
| Tokens | `--max-tokens`, `FORGEAI_BUDGET_MAX_TOKENS` (0 = off) | `BudgetedClient`, only while the provider reports token usage |
| Optimizer iterations | `--max-iterations` (hard cap 3) | the optimizer loop |

**How it is enforced:**
- Every LLM call of the run goes through one budget. That includes a separately configured judge
  model, which is wrapped with `BudgetedClient.share`.
- When a limit is reached, the next call raises `BudgetExceeded`. The pipeline stops between
  stages and writes a PARTIAL report. The CLI exits with code 4, as before.
- If the provider reports no token usage, the token limit is not enforced, and the run reports
  that rather than estimating tokens.

**What each run records:**
- `budget.json`: configured limits, usage (calls, failed calls, prompt and completion tokens,
  LLM latency, minutes) and whether the budget stopped the run.
- An "Execution budget" section in `final_report.md`, in both full and partial reports.
- Per-stage usage in the `stage_finished` events.

Resume is unchanged: completed stages are skipped, and a resumed attempt gets a fresh budget.

## 2. Human-in-the-loop checkpoints (`forgeai/checkpoints.py`)

Checkpoints are opt-in. Without `--checkpoints` (the default, and `--auto`), nothing ever
stops for a person.

```powershell
.venv\Scripts\python -m forgeai run --brief-file brief.txt --docs docs --auto --checkpoints requirements,agent_config
.venv\Scripts\python -m forgeai run ... --checkpoints all --checkpoint-file decisions.json
```

| Checkpoint | When | Object (validated by) |
|---|---|---|
| `requirements` | after intake | `Requirements`, including the guard's must-answer / must-refuse classification (schema) |
| `agent_config` | after generation, before eval generation | `AgentConfig` (schema + generator validator) |
| `optimizer_proposal` | before the optimizer evaluates a proposed change | `AgentConfig` (schema + validator) |

**Decisions:**
- Each checkpoint can be approved, edited or rejected.
- **Edits are JSON data only**, never code. They must pass the same schemas and validators the
  pipeline uses. After 3 invalid edits the checkpoint fails.
- A rejected requirements or agent config stops the run with status `stopped_at_checkpoint`
  (exit 5) and a partial report.
- A rejected optimizer proposal makes the loop try the next operator.

**Provenance:**
- Every decision is appended to `checkpoints.json`: who decided, when, the note, the changed
  fields, and SHA-256 hashes before and after.
- The reviewed payload is kept under `checkpoints/`.
- Recorded decisions are reused on resume, so nobody is asked twice.
- A checkpoint is never asked once the next stage has already run.

**Reviewers:**
- `ConsoleReviewer` (terminal): edits are made in a JSON file.
- `FileReviewer` (`--checkpoint-file`): `{"requirements": {"action": "edit", "patch": {...}}}`
  or `{"optimizer_proposal:iteration-1-strict_refusal": {"action": "reject"}}`. A checkpoint
  with no entry is approved.

Decisions appear in the report and in the UI's Run inspector.

## 3. Prompt tournament (`forgeai/optimizer/tournament.py`)

The tournament is an optimizer operator (`prompt_tournament`) for `prompt_defect` failures,
tried before `llm_prompt_patch`. It runs at most once per optimization.

- **Candidates:** at most 3 generic system-prompt variants: one LLM-proposed general rule
  (leak-guarded) and the existing "answer every part" and "copy from context" rules.
- **Cases:** a deterministic subset of at most 8. Up to half are failing cases and the rest are
  passing ones, so regressions show up. The order is a seeded hash.
- **Fairness:** the current config is re-evaluated on the same cases with the same reproducible
  decoding.
- **Budget:** before each evaluation, the tournament checks the remaining call budget (about 4
  calls per case). If the budget is short, it stops and says so.
- **Selection:** a candidate wins only if it passes more subset cases than the current config
  and fixes more than it breaks. A tie or regression keeps the current config.
- **The winner is still only a proposal.** The loop runs the full eval set and its usual
  accept / revert check with re-checked flips.
- **Log:** `iter_<n>/tournament/tournament.{json,md}` records candidates, cases, scores, the
  selection and the reason.

Standalone, report only (it writes `tournament/selected_agent_config.json` and never replaces
the run's config):

```powershell
.venv\Scripts\python -m forgeai tournament runs\<id> --cases 8 --candidates 3 --max-llm-calls 120
```

## 4. Regression command (`forgeai/regression.py`)

```powershell
# results already on disk (no LLM): run folder (its final iteration), iter_<n>, or results.json
.venv\Scripts\python -m forgeai regress --baseline demos\hr\run\iter_0 --candidate demos\hr\run\iter_1
# configs evaluated now with the existing Judge (needs the model)
.venv\Scripts\python -m forgeai regress --baseline runs\x\agent_config.json --candidate runs\x\final_agent_config.json --evals runs\x
```

**What the report contains:**
- Baseline and candidate pass count and rate, mean score and deltas.
- Fixed, regressed and unchanged cases.
- Refusal correctness, grounding and source correctness on each side.
- Tool-behaviour changes per case.
- The verdict of the optimizer's accept policy.

**Behaviour:**
- Two different eval sets are refused as **not comparable** (exit 2) instead of being compared.
- Exit codes: 0 accept, 6 reject, 2 not comparable.
- Output goes to `runs/_regressions/<timestamp>/regression.{json,md}` (or `--out`). It is never
  written into a run folder by default.

## 5. Run comparison in the UI

The **Compare runs** page shows two runs side by side:
- headline metrics and tools;
- behaviour-relevant configuration differences;
- per-case fixed / regressed with the policy verdict, but only for runs judged on the same eval
  set. Otherwise the page says why they are not comparable.

## 6. Review package (`forgeai/review_package.py`)

```powershell
.venv\Scripts\python -m forgeai package demos\procurement\run --zip
```

**What goes in:**
- A fixed, ordered selection: brief, requirements, groundability report, final agent config,
  eval set, iteration log, final report, scorecards.
- Budget, checkpoint, observability, tournament and regression summaries, when present.
- Two generated files: `eval_summary.md` and `run_metadata.json` (files with sizes and SHA-256).

**What stays out:** vector stores, SQLite, caches, raw logs, per-case results and documents.

**Safety:**
- Paths are made repo-relative.
- Files that look like they contain a credential are refused.
- The ZIP is reproducible.
- The output goes to `runs/<id>/review/` for local runs and to `runs/_review/<name>/` otherwise,
  so packaging never writes into committed demo folders.

## 7. Observability summary (`forgeai/observability.py`)

```powershell
.venv\Scripts\python -m forgeai observe runs\<id>
```

The summary is written to `observability.{json,md}`. Every factory run also writes it
automatically at the end. It covers:
- attempts and wall time;
- LLM calls, failed calls, prompt and completion tokens and LLM latency, overall and per stage;
- tool calls (runtime-prefetched vs model-requested);
- LLM judge calls;
- optimizer iterations;
- budget.

It is built only from recorded telemetry. Older runs, such as the committed demos, lack
per-stage tokens; those values are shown as "not recorded" instead of being estimated. The Run
inspector shows the same data in a "Run telemetry" panel.

## Limitations

- The tournament's candidate pool is deliberately small (at most 3) and rule-based plus one LLM
  rule. It shows a systematic comparison, not a prompt search.
- Checkpoints are CLI and file based. The Streamlit factory stays unattended; the UI shows
  recorded decisions but does not collect them.
- A token budget needs a provider that reports usage. Ollama and OpenAI-compatible APIs do.
- `regress` with configs costs a full evaluation per side (bounded by `--max-llm-calls`).
