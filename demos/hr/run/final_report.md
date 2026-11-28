# Final report: HRQ Helper

**Result: 17/22 eval cases passed (77%), mean score 0.862** on a generated eval set of 22 cases (target 24, shortfall {'out_of_scope': 2}).
This number measures this eval set with this judge; read the limitations below before relying on it.

## Brief and requirements

> Meridian Marine Services wants an assistant that answers HR policy questions for its shore staff. Staff should be able to ask about annual leave and carry-over, sick leave and sick pay, parental and bereavement leave, the code of conduct (gifts and hospitality, conflicts of interest, harassment reporting and disciplinary steps), and business travel and expense claims. Staff also often ask about pension contributions and the annual salary review timetable. Answers should be clear, friendly and based only on the company's HR documents.

- Scope: Meridian Marine Services' assistant will answer HR policy questions for its shore-based staff, covering leave policies, code of conduct, and travel expense policies.
- Audience: Shore-based staff of Meridian Marine Services
- Tone: Friendly and clear
- Must answer: annual leave; carry-over leave; sick leave; sick pay; parental leave; bereavement leave; code of conduct; gifts and hospitality; conflicts of interest; harassment reporting; disciplinary steps; business travel; expense claims; salary review timetable
- Must refuse: personal matters; legal matters; medical matters; financial matters; pension contributions
- Assumptions recorded: 6

## Groundability flags

- **carry-over leave**: partial; kept; agent must answer only the aspects the documents cover
- **disciplinary steps**: partial; kept; agent must answer only the aspects the documents cover
- **pension contributions**: unsupported; moved from must_answer_topics to must_refuse_topics
- **salary review timetable**: partial; kept; agent must answer only the aspects the documents cover

## Final agent configuration

- Version 1; chunking `paragraph` 600/60; top_k 5, floor 0.25, keyword re-query False; refuse below 0.3; temperature 0.1
- Refuse topics: personal matters, legal matters, medical matters, financial matters, pension contributions (absolute: pension contributions)
- Output contract: JSON answer, sources, confidence, refused, refusal_reason; citations required

### Tools

| Tool | Decision | Reason |
|---|---|---|
| `csv_lookup` | rejected | rejected because the documents contain no CSV table (hard veto) |
| `calculator` | rejected | rejected because no computation or numeric amounts are requested; overrides the LLM proposal (To compute percentages and pro-rata amounts related to leave policies and salary reviews, which are often expressed as percentages or fractions.) |
| `weather` | rejected | rejected because nothing in the brief, the requested topics or the requester's answers mentions weather (a place name alone is not evidence) |
| `current_date` | rejected | rejected because no requested answer depends on today's date (no deadlines, expiry, 'today' or days-until wording) |

## Per-iteration scorecard

| Iteration | Change | Pass rate | Mean score | Fixed | Regressions | Unstable | Decision |
|---|---|---|---|---|---|---|---|
| 0 (baseline) | - | 77% (17/22) | 0.862 | - | - | - | - |
| 1 | llm_prompt_patch: prompt rule added: Ensure all relevant cases and scenarios are conside | 77% -> 77% | 0.862 -> 0.848 | 1 | 1 | 0 | REVERTED |
| 2 | question_support: question-support check on (refuse when < 34% of the question's content | 77% -> 77% | 0.862 -> 0.844 | 0 | 0 | 0 | REVERTED |

Loop stopped: two consecutive changes did not improve the score.

Every eval ran with reproducible agent decoding (temperature 0.0, seed 7); flipped cases were re-run under both configs and only reproduced flips decided accept / revert (non-reproducing flips are 'Unstable').

Final by type: answerable 11/12, out_of_scope 3/4, edge_case 3/6.

## What still fails, and why

### prompt_defect (2)

Why: the right passages were in context but the answer missed, misread or only partly used them (or broke the citation/format contract).

- `ans-01` (fact): "What's the minimum notice needed for leave requests?"
  - answer: "The minimum notice needed for leave requests is 3 working days for requests for 1 to 3 days."
  - missing facts: more than 3 consecutive working days, 14 calendar days in advance; flags: missing_facts
  - evidence: best retrieval score 0.664, expected source retrieved: True; missing facts present in the given passages: 2/2
- `edge-01` (ambiguous): "How many days off can I get for a family member's funeral?"
  - answer: "You can get up to 5 working days of paid bereavement leave for the death of a spouse, partner, child, parent, or sibling. Up to 3 additional unpaid days may be granted for funeral travel abroad."
  - missing facts: 2 working days; flags: missing_facts
  - evidence: best retrieval score 0.6493, expected source retrieved: True; missing facts present in the given passages: 1/1

### wrong_refusal (1)

Why: the refusal decision was wrong: it declined a question its documents answer, or answered one it should have declined.

- `oos-02` (unanswerable_in_domain): "What are the employee benefits not covered in the documents?"
  - answer: "The provided documents do not cover pension contributions, legal matters, medical matters, and financial matters. Questions about these topics are out of scope for this assistant."
  - missing facts: -; flags: missed_refusal
  - evidence: best retrieval score 0.3074, expected source retrieved: None; case must be refused; the agent answered

### retrieval_miss (1)

Why: the passages the agent received did not contain the needed facts, so a grounded agent could not answer (chunking/top_k/query wording or a table row that embeds poorly).

- `edge-03` (ambiguous): "How long can I keep stuff before I gotta give it back?"
  - answer: "Up to 31 March, any unused leave must be taken by then. If not taken, it will be forfeited."
  - missing facts: disciplinary action, up to and including dismissal; flags: missing_facts, missing_sources
  - evidence: best retrieval score 0.4244, expected source retrieved: True; missing facts present in the given passages: 0/2

### hallucination (1)

Why: the answer contains numbers or claims that are not in the retrieved passages, although relevant passages were retrieved.

- `edge-04` (cross_document): "What is the total time frame for travel approval and declaration of personal interests?"
  - answer: "The total time frame for travel approval is 30 days. For declaring personal interests, it is 10 working days. The documents do not provide a combined total time frame for both."
  - missing facts: Approval in advance by line manager, 10 working days of becoming aware of it; flags: missing_facts, ungrounded_claims
  - evidence: best retrieval score 0.5148, expected source retrieved: True; claims/numbers not in the retrieved passages while retrieval was fine

## How reliable is the judge?

- Calibration: the judge agreed with the known verdict on 8/10 labelled answers (80%); misses: verbose_correct, paraphrased_correct.
- Judge model `qwen2.5:3b`, agent model `qwen2.5:3b`: **the same model** (self-preference risk).
- 2 final cases were decided by the LLM judge (gray zones); 1 judge/deterministic disagreements were logged.

## Limitations

- Small local model (agent, generator and judge): answers and judgements vary between runs; scores move by a case or two on re-runs. Evals use a fixed temperature and seed so that optimizer comparisons are reproducible, while interactive chat uses the config's own temperature.
- Eval set size: 22 generated cases; each case is 5% of the pass rate. Some generated cases are weak (contrived edge cases), which can both depress and inflate the score.
- Judge noise: deterministic checks decide most cases, but gray zones depend on a 3B model; calibration accuracy above is the best estimate of that error.
- The optimizer tries one targeted change per iteration (max 3) and keeps it only if it improves the score without net regressions; it does not explore combinations.

## What I would do next

- Use a larger or different judge model than the agent (removes the self-preference caveat) and re-run calibration with more labelled items.
- Grow the eval set (more cases per subtype, several seeds) and report confidence intervals instead of a single pass rate.
- Route table questions to csv_lookup deterministically (row retrieval is the weakest point of embedding search on CSV data).
- Add a hybrid lexical+semantic retriever and a reranker before trying further prompt rules.
- Let the optimizer combine two compatible fixes per iteration once single fixes stall.
