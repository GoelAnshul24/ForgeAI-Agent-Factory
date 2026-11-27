# Final report: FerryGuide

**Result: 15/22 eval cases passed (68%), mean score 0.828** on a generated eval set of 22 cases (target 24, shortfall {'edge_case': 1, 'out_of_scope': 1}).
This number measures this eval set with this judge; read the limitations below before relying on it.

## Brief and requirements

> Harrowmere Coastal Ferries wants an assistant for both passengers and newly hired crew. Passengers should be able to ask about routes, departure times and fares, luggage limits and travelling with pets, boarding and accessibility, and the rules for changing or refunding tickets. New crew should be able to ask about safety drills, weather cancellation rules, bunkering and maintenance intervals. The assistant should also explain crew pay rates and overtime rules to new hires. Answers should be short, friendly and based only on the company's documents.

- Scope: The assistant will help passengers and newly hired crew members of Harrowmere Coastal Ferries with various queries and provide necessary information.
- Audience: Passengers and newly hired crew members of Harrowmere Coastal Ferries
- Tone: Friendly and professional
- Must answer: routes; departure times; fares; luggage limits; boarding procedures; accessibility; changing or refunding tickets; safety drills; weather cancellation rules; bunkering and maintenance intervals
- Must refuse: maintenance intervals and procedures for coastal ferry vessels; fire-fighting equipment; liferaft and lifejacket handling; passenger care; crew pay rates; overtime rules
- Assumptions recorded: 6

## Groundability flags

- **routes**: partial; kept; agent must answer only the aspects the documents cover
- **departure times**: partial; kept; agent must answer only the aspects the documents cover
- **accessibility**: partial; kept; agent must answer only the aspects the documents cover
- **crew pay rates**: unsupported; moved from must_answer_topics to must_refuse_topics
- **overtime rules**: unsupported; moved from must_answer_topics to must_refuse_topics

## Final agent configuration

- Version 1; chunking `paragraph` 800/80; top_k 5, floor 0.25, keyword re-query False; refuse below 0.3; temperature 0.1
- Refuse topics: maintenance intervals and procedures for coastal ferry vessels, fire-fighting equipment, liferaft and lifejacket handling, passenger care, crew pay rates, overtime rules (absolute: crew pay rates, overtime rules)
- Output contract: JSON answer, sources, confidence, refused, refusal_reason; citations required

### Tools

| Tool | Decision | Reason |
|---|---|---|
| `csv_lookup` | attached | attached because requested topic(s) 'routes', 'departure times', 'fares' are answered from CSV data (routes_timetable.csv); the LLM also proposed it |
| `calculator` | rejected | rejected because no computation or numeric amounts are requested |
| `weather` | attached | attached because the request explicitly involves weather ('weather'); added by the validator although the LLM did not propose it |
| `current_date` | rejected | rejected because no requested answer depends on today's date (no deadlines, expiry, 'today' or days-until wording) |

## Per-iteration scorecard

| Iteration | Change | Pass rate | Mean score | Fixed | Regressions | Decision |
|---|---|---|---|---|---|---|
| 0 (baseline) | - | 68% (15/22) | 0.828 | - | - | - |
| 1 | llm_prompt_patch: prompt rule added: Carefully review all provided passages to ensure al | 68% -> 64% | 0.828 -> 0.772 | 0 | 1 | REVERTED |
| 2 | strict_refusal: stricter refusal (min_top_score 0.3 -> 0.35) + rule | 68% -> 59% | 0.828 -> 0.744 | 1 | 3 | REVERTED |

Loop stopped: two consecutive changes did not improve the score.

Final by type: answerable 10/12, out_of_scope 4/5, edge_case 1/5.

## What still fails, and why

### prompt_defect (6)

Why: the right passages were in context but the answer missed, misread or only partly used them (or broke the citation/format contract).

- `ans-07` (fact): "How many days do I have to claim a refund for a cancelled sailing?"
  - answer: "You have 30 days to claim a refund for a cancelled sailing on the same route."
  - missing facts: within 7 working days; flags: missing_facts, missing_sources
  - evidence: best retrieval score 0.6586, expected source retrieved: True; no stored passage texts; source was retrieved -> prompt_defect (fallback)
- `ans-08` (fact): "What are the daily maintenance tasks?"
  - answer: "The daily maintenance tasks include checking the engine oil level, coolant level, raw-water strainers, and bilge levels by the engineer on duty before the first sailing and recording them in the engin"
  - missing facts: Radar and electronic chart displays, Navigation lights, Every evening before sunset; flags: missing_facts
  - evidence: best retrieval score 0.6167, expected source retrieved: True; no stored passage texts; source was retrieved -> prompt_defect (fallback)
- … and 4 more (edge-01, edge-02, edge-03, edge-05)

### wrong_refusal (1)

Why: the refusal decision was wrong: it declined a question its documents answer, or answered one it should have declined.

- `oos-04` (unanswerable_in_domain): "How often do ferries make stops at the fishing villages?"
  - answer: "The provided data does not specify the frequency of ferry stops at fishing villages. It only lists routes and their departure times."
  - missing facts: -; flags: missed_refusal
  - evidence: best retrieval score 0.4608, expected source retrieved: None; case must be refused; the agent answered

## How reliable is the judge?

- Calibration: the judge agreed with the known verdict on 8/10 labelled answers (80%); misses: verbose_correct, paraphrased_correct.
- Judge model `qwen2.5:3b`, agent model `qwen2.5:3b`: **the same model** (self-preference risk).
- 3 final cases were decided by the LLM judge (gray zones); 1 judge/deterministic disagreements were logged.

## Limitations

- Small local model (agent, generator and judge): answers and judgements vary between runs; scores move by a case or two on re-runs.
- Eval set size: 22 generated cases; each case is 5% of the pass rate. Some generated cases are weak (contrived edge cases), which can both depress and inflate the score.
- Judge noise: deterministic checks decide most cases, but gray zones depend on a 3B model; calibration accuracy above is the best estimate of that error.
- The optimizer tries one targeted change per iteration (max 3) and keeps it only if it improves the score without net regressions; it does not explore combinations.
- The failure classification above used a FALLBACK: these results were produced before passage texts were stored, so cases whose source was retrieved are grouped as prompt_defect without checking whether the passages held the answer. Re-run with `--fresh-baseline` for the precise split.

## What I would do next

- Use a larger or different judge model than the agent (removes the self-preference caveat) and re-run calibration with more labelled items.
- Grow the eval set (more cases per subtype, several seeds) and report confidence intervals instead of a single pass rate.
- Route table questions to csv_lookup deterministically (row retrieval is the weakest point of embedding search on CSV data).
- Add a hybrid lexical+semantic retriever and a reranker before trying further prompt rules.
- Let the optimizer combine two compatible fixes per iteration once single fixes stall.
