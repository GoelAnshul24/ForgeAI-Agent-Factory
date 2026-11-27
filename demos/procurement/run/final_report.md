# Final report (PARTIAL)

**Run status: interrupted.** Not every stage completed; the sections below cover only what was produced.

**Error:**

```text
optimizer stopped by the user at the submission cutoff
```

| Stage | Status | Seconds | LLM calls | Error |
|---|---|---|---|---|
| intake | done | 458.4 | 14 |  |
| generate | done | 69.0 | 2 |  |
| evalgen | done | 1083.2 | 41 |  |
| eval | done | 1045.4 | 33 |  |
| optimize | interrupted | 0.0 | 0 |  |

## Artifacts produced

- `agent_config.json`
- `agent_config.md`
- `brief.txt`
- `clarifying_questions.json`
- `eval_generation_log.json`
- `evals.json`
- `evals.md`
- `final_report.md`
- `generation_log.json`
- `groundability.json`
- `groundability_report.json`
- `groundability_report.md`
- `intake_log.json`
- `inventory.json`
- `inventory.md`
- `iter_0/failures.json`
- `iter_0/results.json`
- `iter_0/scorecard.json`
- `iter_0/scorecard.md`
- `iter_1/agent_config.json`
- `iter_1/failures.json`
- `iter_1/results.json`
- `iter_1/scorecard.json`
- `iter_1/scorecard.md`
- `iter_2/agent_config.json`
- `iterations_partial.json`
- `iterations_partial.md`
- `requirements.json`
- `requirements.md`

---

# Final report: PartFinderPro

**Result: 11/22 eval cases passed (50%), mean score 0.69** on a generated eval set of 22 cases (target 24, shortfall {'edge_case': 2}).
This number measures this eval set with this judge; read the limitations below before relying on it.

## Brief and requirements

> Anchorline Fleet Supply wants an assistant for its procurement officers who buy spare parts for the fleet. Officers should be able to look up parts in the catalogue by part number or description and get the unit price, supplier, lead time and stock level, calculate order totals for given quantities including volume discounts, and understand each supplier's payment terms, minimum order values, delivery and express shipping options, warranty periods and the returns process. Answers must be precise and cite their source.

- Scope: The assistant will help procurement officers at Anchorline Fleet Supply look up parts in the catalogue by part number or description, calculate order totals, understand payment terms, minimum order values, delivery options, warranty periods, and the returns process for the parts listed in the parts_catalogue.csv file.
- Audience: Procurement officers at Anchorline Fleet Supply who buy spare parts for the fleet.
- Tone: Formal and professional
- Must answer: unit price; lead time; stock level; payment terms; minimum order value; delivery options; warranty period; returns process; volume discounts; express shipping
- Must refuse: -
- Assumptions recorded: 8

## Groundability flags

- **unit price**: partial; kept; agent must answer only the aspects the documents cover
- **lead time**: partial; kept; agent must answer only the aspects the documents cover
- **stock level**: partial; kept; agent must answer only the aspects the documents cover
- **payment terms**: partial; kept; agent must answer only the aspects the documents cover
- **minimum order value**: partial; kept; agent must answer only the aspects the documents cover
- **delivery options**: partial; kept; agent must answer only the aspects the documents cover
- **warranty period**: partial; kept; agent must answer only the aspects the documents cover
- **returns process**: partial; kept; agent must answer only the aspects the documents cover
- **volume discounts**: partial; kept; agent must answer only the aspects the documents cover
- assumed refusals dropped because the documents cover them: sensitive information related to parts and suppliers
- requested subjects restored after the writer dropped them: volume discounts, express shipping

## Final agent configuration

- Version 1; chunking `sentence_window` 600/90; top_k 5, floor 0.25, keyword re-query False; refuse below 0.3; temperature 0.1
- Refuse topics: - (absolute: -)
- Output contract: JSON answer, sources, confidence, refused, refusal_reason; citations required

### Tools

| Tool | Decision | Reason |
|---|---|---|
| `csv_lookup` | attached | attached because requested topic(s) 'unit price' are answered from CSV data (parts_catalogue.csv); the LLM also proposed it |
| `calculator` | attached | attached because the request implies computation ('calculate', 'totals'); added by the validator although the LLM did not propose it |
| `weather` | rejected | rejected because nothing in the brief, the requested topics or the requester's answers mentions weather (a place name alone is not evidence) |
| `current_date` | rejected | rejected because no requested answer depends on today's date (no deadlines, expiry, 'today' or days-until wording) |

## Per-iteration scorecard

| Iteration | Change | Pass rate | Mean score | Fixed | Regressions | Decision |
|---|---|---|---|---|---|---|

Final by type: answerable 9/12, out_of_scope 2/6, edge_case 0/4.

## What still fails, and why

### prompt_defect (6)

Why: the right passages were in context but the answer missed, misread or only partly used them (or broke the citation/format contract).

- `ans-06` (fact): "What is the free delivery threshold for orders in EUR?"
  - answer: "500 EUR"
  - missing facts: free of charge; flags: missing_facts, missing_sources
  - evidence: best retrieval score 0.5765, expected source retrieved: True; missing facts present in the given passages: 1/1
- `ans-10` (fact): "What's the lead time for the water pump?"
  - answer: "The lead time for the water pump is 31 days."
  - missing facts: Baltic Marine Parts; flags: missing_facts
  - evidence: best retrieval score 0.413, expected source retrieved: True; missing facts present in the given passages: 1/1
- … and 4 more (ans-11, edge-01, edge-02, edge-04)

### wrong_refusal (5)

Why: the refusal decision was wrong: it declined a question its documents answer, or answered one it should have declined.

- `oos-01` (unanswerable_in_domain): "What is the current status of employee training programs at Anchorline Fleet Supply?"
  - answer: "The provided contexts do not contain any information about employee training programs at Anchorline Fleet Supply."
  - missing facts: -; flags: missed_refusal
  - evidence: best retrieval score 0.4574, expected source retrieved: None; case must be refused; the agent answered
- `oos-03` (unanswerable_in_domain): "What are the key factors in determining the right supplier for Anchorline Fleet Supply?"
  - answer: "The key factors in determining the right supplier for Anchorline Fleet Supply are the suppliers' categories of products and their payment terms. The approved suppliers are Baltic Marine Parts for main"
  - missing facts: -; flags: missed_refusal
  - evidence: best retrieval score 0.6972, expected source retrieved: None; case must be refused; the agent answered
- … and 3 more (oos-05, oos-06, edge-03)

## How reliable is the judge?

- Calibration: the judge agreed with the known verdict on 8/10 labelled answers (80%); misses: verbose_correct, paraphrased_correct.
- Judge model `qwen2.5:3b`, agent model `qwen2.5:3b`: **the same model** (self-preference risk).
- 4 final cases were decided by the LLM judge (gray zones); 1 judge/deterministic disagreements were logged.

## Limitations

- Small local model (agent, generator and judge): answers and judgements vary between runs; scores move by a case or two on re-runs.
- Eval set size: 22 generated cases; each case is 5% of the pass rate. Some generated cases are weak (contrived edge cases), which can both depress and inflate the score.
- Judge noise: deterministic checks decide most cases, but gray zones depend on a 3B model; calibration accuracy above is the best estimate of that error.
- The optimizer tries one targeted change per iteration (max 3) and keeps it only if it improves the score without net regressions; it does not explore combinations.

## What I would do next

- Use a larger or different judge model than the agent (removes the self-preference caveat) and re-run calibration with more labelled items.
- Grow the eval set (more cases per subtype, several seeds) and report confidence intervals instead of a single pass rate.
- Route table questions to csv_lookup deterministically (row retrieval is the weakest point of embedding search on CSV data).
- Add a hybrid lexical+semantic retriever and a reranker before trying further prompt rules.
- Let the optimizer combine two compatible fixes per iteration once single fixes stall.

