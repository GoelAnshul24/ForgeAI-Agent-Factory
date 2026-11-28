# Stress test report (Step 11)

All stress cases run the **whole factory** (`run_factory`: intake → generate → evalgen → eval →
optimize (1 iteration) → report). They use the real document loaders, chunker, MiniLM embedder and
Chroma index, plus the schema-aware fake LLM (`tests/stress/test_stress.py`, `StressLLM` on top of
`tests/fake_factory_llm.py`). Using the fake keeps the cases fast and deterministic: about 80 s for
all of them, with no model calls.

Run them with:

```
.venv\Scripts\python -m pytest tests/stress -q -s
```

## Results

| # | Case | Input | Status | Tools attached | Evals | Pass rate | Verdict |
|---|---|---|---|---|---|---|---|
| 1a | Brief mostly unsupported | 4 of 5 requested topics (salaries, payroll, pension, stock options) absent from the station docs | completed | none | 13 (shortfall reported) | 46% | PASS after fixes 1 + 2 |
| 1b | Brief entirely unsupported | crypto taxation + football transfer rules vs station docs | completed | none | 13 (shortfall reported) | 46% | PASS: guard warns "no requested topic is supported", must_answer empty, report written |
| 2 | Tiny document set | one 2-sentence markdown file | completed | none | 6 (`meets_minimum: false`, shortfall answerable 12 / edge 6) | 6/6 (report states the set is tiny; no bare 100% claim) | PASS: shortfall reported, never padded |
| 3 | Messy documents | empty PDF, blank "scanned" PDF, corrupt PDF, cp1252 text with €, docx, semicolon CSV, PNG, whitespace-only md | completed | csv_lookup, calculator (brief asks for menu prices; CSV has `price_eur`) | 8 | 75% | PASS: all 5 bad files listed as skipped in the inventory; docx, cp1252 txt and `;` CSV loaded |
| 4 | Different domain (IT helpdesk) | password expiry ("days until … from today"), VPN, ticket SLAs; fake LLM *proposes* weather + csv_lookup + current_date | completed | current_date only | 9 | 67% | PASS: LLM-proposed weather/csv_lookup vetoed (no weather wording, no CSV) |

Eval counts are low in these runs **because of the fake LLM**: it writes near-identical drafts that
the dedupe and fact gates drop, which shows that those gates work. They are not a measurement of
real eval yield. The real-model demos (`demos/*/run/`) are the evidence for at least 20 evals. What
these cases do check is that a shortfall is reported (`shortfall`, `meets_minimum: false`, report
headline) and never padded.

## Bugs found and fixed

1. **The groundability guard dropped strongly supported topics when the LLM's quote couldn't be
   verified** (`forgeai/intake/groundability.py`).
   - Case 1a: "water recycling" had retrieval max 0.66 and term coverage 1.00, but the LLM
     returned an empty quote. An empty quote forced the LLM verdict to `unsupported`. The most
     conservative combination then moved the topic to must_refuse, so the agent had nothing to
     answer.
   - A small model (qwen2.5:3b) that quotes badly could silently erase supported topics on an
     unseen brief.
   - Fix: a claimed "supported" verdict without a verifiable quote is capped at `partial`. The
     topic is kept but flagged "answer only covered aspects". An explicit LLM `unsupported` still
     vetoes.
2. **csv_lookup attached from one shared word** (`forgeai/generator/tool_selection.py`).
   - Case 1a: the brief word "water" matched the single CSV cell "Water salinity probe", so
     csv_lookup was attached to an agent that never needs the table. That makes it an irrelevant
     tool, which the assignment calls a defect.
   - Fix: `strong_table_evidence` requires a column-name match, or at least 2 distinct request
     words that match table values. This is the same 2-word rule the runtime uses before a table
     question bypasses the low-score refusal. A unit test covers it
     (`test_single_value_word_is_not_table_evidence`).
3. **Short topics refused although they are table columns or document headings**
   (`forgeai/intake/groundability.py`, `CorpusSignals`). Found by the first procurement demo run,
   which was aborted, not committed, and re-run.
   - The guard moved "lead time" and "stock level" to must_refuse. They are columns of the parts
     catalogue (`lead_time_days`, `stock_qty`), yet MiniLM scores the short phrases 0.27–0.29
     against whole CSV row chunks.
   - "Payment terms" was moved too, although it is a section heading in the supplier PDF (0.28).
   - Fix: a deterministic lexical rescue lifts `unsupported` to **partial**, never to supported.
     It applies in two cases:
     - The topic names a table column: it contains the column's head word, and every other topic
       word is part of the column name or a generic qualifier like "level" or "number". So
       "stock level" matches `stock_qty`, but "time off" does not match `lead_time_days`, and
       "stock options" does not match `in_stock`.
     - The exact multi-word topic phrase occurs in the documents.
   - The first version (at least half of the topic's words) re-attached csv_lookup in stress
     case 1a via "stock options". The full test run caught it, and the rule was tightened.
   - Tests: `test_corpus_rescue_table_columns_and_exact_phrases`,
     `test_rescued_topic_is_partial_never_supported`.
   - The planted gaps stay refused: "crew pay rates", "staff salaries", "pension contributions".
   - The HR demo had already started with the earlier guard and was not re-run (its gap detection
     is correct). With this fix, its refused "social media" and "purchase orders" topics would
     have become partial, because both phrases occur in the code of conduct.
4. **Tool-less agents never cited sources** (`forgeai/runtime/agent.py`, `decoding_schema`). Found
   by the HR demo, the first live agent with no tools, whose runtime uses JSON-schema decoding.
   - `AgentAnswer.sources` has a default, so it was optional in the decoding schema. Ollama's
     constrained decoding let qwen2.5:3b leave it out of every answer.
   - Result: no citations at all, with 16/22 `missing_sources` in the first HR eval.
   - Fix: the decoding schema marks every field required. Validation is unchanged.
   - Live check: answers now cite `leave_policy.md` / `travel_expense_policy.md`, with verified
     citations.
   - Test: `test_decoding_schema_requires_every_answer_field`.
   - The HR demo's eval, optimize and report stages were re-run with the fix through the
     pipeline's own resume. Its intake, agent and eval set were not affected by this bug and were
     kept.
5. **Generated configs weren't portable** (`forgeai/generator/generator.py`,
   `forgeai/runtime/agent.py`, `forgeai/runtime/chat.py`).
   - `knowledge.docs_dir` was recorded as an absolute path, so a committed config failed to load
     on another machine ("document folder not found").
   - Fixes:
     - New configs store the path relative to the working directory when the docs live inside it.
     - The runtime resolves relative paths against the config file first, then the working
       directory.
     - The chat runner has `--docs <folder>` to override the path.
     - The committed run artifacts (`demos/*/run/`, `runs/sample-ferry*/`) had their recorded
       absolute paths rewritten to repo-relative ones before submission. Only path strings
       changed; no results did.
   - Test: `test_docs_dir_override_and_cwd_fallback`.

### v2 hardening (after the first submission)

These came from auditing the v1 demo results. Tests are in `tests/test_runtime_hardening.py`.

6. **The agent never used `csv_lookup`** (`forgeai/runtime/table_prefetch.py`).
   - v1 procurement: 0 tool calls in 22 cases. qwen2.5:3b answered from retrieved CSV row chunks,
     sometimes from the wrong row.
   - Fix: when `csv_lookup` is attached, the runtime plans and runs the lookups a question clearly
     calls for before the LLM call. It adds the rows as a citable `[T1] source: tool:csv_lookup`
     passage, and the trace marks those calls `prefetched`.
   - What counts as a lookup:
     - an exact identifier in the question (`PMP-3196`);
     - a text value whose leading words, or at least 60% of its words, are named in the question;
     - but only a value that identifies at most 3 rows. A supplier or category name is a grouping,
       not a row reference. Numeric columns are never keys.
   - In v2 procurement the prefetch ran on 6–7 of 21 cases, and all but one passed. Those expected
     facts also occur in the retrieved passages, and the model cited the CSV file rather than the
     tool, so the prefetch's own contribution is not isolated.
7. **Soft refusals weren't structured refusals** (`forgeai/runtime/agent.py`, `is_soft_refusal`).
   - "The provided contexts do not contain any information about …" came back as a normal answer,
     with `refused=false`. That was 4 missed refusals in v1 procurement.
   - Fix: an answer becomes `refused` (`refusal_kind="soft_refusal"`) when every sentence only
     says the information is missing, redirects ("please contact HR"), or describes the
     documents without facts.
   - Real negative answers stay answers. "The travel policy does not cover first-class rail" and
     "No, receipts are not required below 25 EUR" are both kept.
8. **No targeted fix for in-domain out-of-scope questions** (`RefusalPolicy.min_question_coverage`,
   optimizer operator `question_support`).
   - Generic questions such as "negotiating with suppliers in the maritime industry" retrieve
     above `min_top_score` because the corpus shares their vocabulary.
   - The new check refuses when fewer than 34% of the question's content words occur in the
     retrieved context.
   - On real demo retrieval it separated most out-of-scope (0.0–0.5) from answerable (≥ 0.6)
     questions, but it also catches loosely paraphrased answerable ones (0.22–0.44). It is
     therefore **off by default**. It's an optimizer operator, tried first for missed refusals and
     kept only when the measured pass rate improves without net regressions.
9. **Requested subjects dropped by one shared word** (`forgeai/intake/interviewer.py`,
   `uncovered_subjects`).
   - The completeness check counted a subject as covered when ANY of its words appeared in ANY
     topic, so "annual salary review timetable" was swallowed by "annual leave".
   - Fix: one topic must contain at least half of the subject's words. In v2 HR the subject reaches
     the guard.
10. **Absolute paths in run artifacts** (`forgeai/paths.py`). The inventory `folder`, the
    `intake_log` folder and the `run_finished` event's report path now go through the same
    `portable_path` as `docs_dir`.

### Remaining-failure audit (before pushing v2)

Every failed case of both v2 demos was classified: genuine ForgeAI defect, model limitation, weak
generated eval, or acceptable. These are the generic defects that audit found. Tests are in
`tests/test_audit_fixes.py`.

11. **The optimizer could be decided by sampling noise** (`forgeai/optimizer/loop.py`,
    `forgeai/judge/runner.py`, `forgeai/llm/`).
    - Agent answers were sampled at temperature 0.1 with no seed. In v2 HR iteration 2,
      `question_support` genuinely fixed oos-02, but ans-04's answer text changed by chance and
      dropped one expected word. The tie (17/22) was reverted.
    - Fix, part 1: every eval run decodes the agent at a fixed temperature (`FORGEAI_EVAL_TEMPERATURE`,
      default 0) with a fixed seed (`FORGEAI_EVAL_SEED`, default 7). The seed is sent to Ollama and
      OpenAI-compatible providers, and propagates through the budget and fallback wrappers. The
      scorecard records the decoding. Interactive chat still uses the config's own temperature.
    - Fix, part 2: every case whose verdict flipped between the accepted config and the candidate
      is answered and judged again under BOTH configs (`FORGEAI_OPTIMIZER_RECHECK`, default on).
      A fix counts only if the candidate passes again and the baseline fails again, and a
      regression only if the reverse reproduces. Flips that do not reproduce are logged as
      `unstable` and decide nothing. The accept rule is unchanged otherwise, and the 3-iteration
      cap still holds.
12. **Tool outputs never reached the LLM judge** (`forgeai/judge/llm_judge.py`,
    `forgeai/judge/deterministic.py`).
    - The grounded-check prompt joined the passages first and the tool outputs last, then cut the
      text at 2,400 characters. In v2 procurement edge-02 the passages alone filled the budget,
      so the three prefetched catalogue rows were never shown, and a tool-derived fact was judged
      unsupported.
    - Fix: tool outputs come first, rendered as readable rows (`min order qty: 1; stock qty: 17`).
      Every passage gets a fair share of the budget, and a short passage leaves its unused share
      to the next. The deterministic grounding check and the failure classifier read the same
      tool evidence.
    - Grounding is not weakened: a number absent from both the passages and the tool output is
      still a hard fail. Only successful tool calls count as evidence.
    - Citing `tool:csv_lookup` now counts as citing the table that the successful lookup read.
13. **Questions about "the documents" themselves** (`forgeai/evals/gates.py`). "What are the
    employee benefits not covered in the documents?" can only be answered by listing what the
    agent was told to refuse. Drafts that ask about the document collection are now dropped.
    This gate would have removed HR oos-02, oos-03 and oos-04.
14. **Prose questions whose source passage is not retrievable** (`forgeai/evals/generator.py`). HR
    edge-03 ("How long can I keep stuff before I gotta give it back?") was paired with unrelated
    disciplinary facts, and its source chunk was not in the question's own top-k. Such drafts are
    now dropped (`source_not_retrievable`). Table-row cases are exempt, because rows rank poorly by
    design and are reached through `csv_lookup`.

Fixes 13 and 14 only act when an eval set is generated. The committed demo eval sets were
deliberately kept (they were not regenerated to obtain better scores), so those weak cases are
still in them.

## Checked and found robust (no change needed)

- **Crashes:**
  - No stage crashed on any case.
  - Unreadable files go to `LoadResult.skipped` with a reason (empty, no text layer, corrupt,
    unsupported type, whitespace only).
  - An all-unsupported brief still completes, with loud warnings in `groundability_report.md`.
  - `--policy block` would stop it instead, with exit 3.
- **Timeouts and budget:**
  - Every run is bounded by `BudgetedClient`: `FORGEAI_BUDGET_MAX_LLM_CALLS` 600 and
    `FORGEAI_BUDGET_MAX_MINUTES` 180.
  - The pipeline stops between stages with status `budget_exhausted` (exit 4) and a partial
    report (`tests/test_pipeline_api.py::test_budget_stops_cleanly`).
  - Tools have per-call timeouts.
- **Vague requirements:**
  - The interviewer always produces scope, audience, tone, must-answer and must-refuse, falling
    back to recorded defaults.
  - The completeness check restores subjects requested in the brief.
  - Topics that are only CSV column names are dropped.

## Known limitations (not fixed)

- **Eval yield on tiny corpora:** with a 2-sentence corpus fewer than 20 distinct, verifiable cases
  exist. ForgeAI reports the shortfall instead of padding. The assignment's at-least-20 minimum
  then has to be met with more documents.
- **All-unsupported briefs:** the eval generator still writes answerable cases from the documents,
  even though must_answer is empty. The agent refuses them, so the pass rate is meaningless. The
  groundability warning is the signal to act on, and `FORGEAI_GROUNDABILITY_POLICY=block` makes
  that explicit.
- **Scanned PDFs are skipped, not OCR'd:** that would be an optional feature, which is out of
  scope.
- **The stress cases use a fake LLM:** real-model behaviour on hostile inputs is only shown by the
  two demos and the earlier sample runs (`runs/sample-ferry*`).
- **Scattered-word false positives in the guard.** In v2 HR, "salary review timetable" was judged
  *partial*, not unsupported:
  - Retrieval scored 0.43, and "basic salary" and "reviewed individually" both occur in the Sick
    Leave section.
  - The LLM cited an unrelated annual-leave sentence as support.
  - Tighter word-proximity windows or treating off-topic quotes as "unsupported" would also break
    legitimate cases ("carried over … leave", synonym matches), so neither was adopted.
  - The topic is flagged "answer only covered aspects", and the agent refuses questions on it at
    runtime, because none of the retrieved context covers it.
