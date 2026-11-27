# Final report (PARTIAL)

**Run status: interrupted.** Not every stage completed; the sections below cover only what was produced.

**Error:**

```text
optimizer stopped by the user at the submission cutoff
```

| Stage | Status | Seconds | LLM calls | Error |
|---|---|---|---|---|
| intake | done | 592.6 | 22 |  |
| generate | done | 54.5 | 2 |  |
| evalgen | done | 970.7 | 36 |  |
| eval | done | 897.0 | 27 |  |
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
- `iter_2/failures.json`
- `iter_2/results.json`
- `iter_2/scorecard.json`
- `iter_2/scorecard.md`
- `iter_3/agent_config.json`
- `iterations_partial.json`
- `iterations_partial.md`
- `requirements.json`
- `requirements.md`

---

# Final report: HRQ Helper

**Result: 17/22 eval cases passed (77%), mean score 0.87** on a generated eval set of 22 cases (target 24, shortfall {'edge_case': 1, 'out_of_scope': 1}).
This number measures this eval set with this judge; read the limitations below before relying on it.

## Brief and requirements

> Meridian Marine Services wants an assistant that answers HR policy questions for its shore staff. Staff should be able to ask about annual leave and carry-over, sick leave and sick pay, parental and bereavement leave, the code of conduct (gifts and hospitality, conflicts of interest, harassment reporting and disciplinary steps), and business travel and expense claims. Staff also often ask about pension contributions and the annual salary review timetable. Answers should be clear, friendly and based only on the company's HR documents.

- Scope: Meridian Marine Services' assistant will answer HR policy questions for its shore-based employees, covering topics such as leave, the code of conduct, and business travel and expense claims.
- Audience: Shore-based employees of Meridian Marine Services
- Tone: Friendly and clear
- Must answer: annual leave; carry-over leave; sick leave; sick pay; parental leave; bereavement leave; code of conduct; gifts and hospitality; conflicts of interest; whistleblowing; confidentiality; contracts; vessel positions; harassment reporting and disciplinary steps; business travel and expense claims
- Must refuse: sensitive cases; personal matters; social media; purchase orders; pension contributions
- Assumptions recorded: 8

## Groundability flags

- **carry-over leave**: partial; kept; agent must answer only the aspects the documents cover
- **confidentiality**: partial; kept; agent must answer only the aspects the documents cover
- **social media**: unsupported; moved from must_answer_topics to must_refuse_topics
- **purchase orders**: unsupported; moved from must_answer_topics to must_refuse_topics
- **contracts**: partial; kept; agent must answer only the aspects the documents cover
- **vessel positions**: partial; kept; agent must answer only the aspects the documents cover
- **pension contributions**: unsupported; moved from must_answer_topics to must_refuse_topics
- requested subjects restored after the writer dropped them: harassment reporting and disciplinary steps, business travel and expense claims, pension contributions

## Final agent configuration

- Version 1; chunking `paragraph` 600/60; top_k 5, floor 0.25, keyword re-query False; refuse below 0.3; temperature 0.1
- Refuse topics: sensitive cases, personal matters, social media, purchase orders, pension contributions (absolute: social media, purchase orders, pension contributions)
- Output contract: JSON answer, sources, confidence, refused, refusal_reason; citations required

### Tools

| Tool | Decision | Reason |
|---|---|---|
| `csv_lookup` | rejected | rejected because the documents contain no CSV table (hard veto) |
| `calculator` | rejected | rejected because no computation or numeric amounts are requested; overrides the LLM proposal (To compute percentages and ratios related to leave and salary, which are often expressed as percentages or fractions in HR policies.) |
| `weather` | rejected | rejected because nothing in the brief, the requested topics or the requester's answers mentions weather (a place name alone is not evidence) |
| `current_date` | rejected | rejected because no requested answer depends on today's date (no deadlines, expiry, 'today' or days-until wording) |

## Per-iteration scorecard

| Iteration | Change | Pass rate | Mean score | Fixed | Regressions | Decision |
|---|---|---|---|---|---|---|

Final by type: answerable 10/12, out_of_scope 4/5, edge_case 3/5.

## What still fails, and why

### prompt_defect (2)

Why: the right passages were in context but the answer missed, misread or only partly used them (or broke the citation/format contract).

- `ans-05` (fact): "Who runs the Speak Up line?"
  - answer: "The Speak Up line is run by an independent provider."
  - missing facts: 24 hours a day; flags: missing_facts
  - evidence: best retrieval score 0.3822, expected source retrieved: True; missing facts present in the given passages: 1/1
- `edge-04` (cross_document): "What document covers vessel attendance for Meridian Marine Services shore staff, and when did the leave policy version 4.2 take effect?"
  - answer: "The leave policy version 4.2 took effect on 1 January. The leave policy covers vessel attendance for Meridian Marine Services shore staff."
  - missing facts: Business Travel and Expense Policy; flags: missing_facts, missing_sources
  - evidence: best retrieval score 0.7984, expected source retrieved: True; missing facts present in the given passages: 1/1

### wrong_refusal (2)

Why: the refusal decision was wrong: it declined a question its documents answer, or answered one it should have declined.

- `oos-04` (unanswerable_in_domain): "What are the most common reasons for employee absences?"
  - answer: "The most common reasons for employee absences mentioned in the provided policy are illness and personal reasons. The policy states that employees who are ill must inform their line manager before 09:3"
  - missing facts: -; flags: missed_refusal
  - evidence: best retrieval score 0.4457, expected source retrieved: None; case must be refused; the agent answered
- `edge-03` (ambiguous): "How long can I keep my work stuff before I have to return it?"
  - answer: "There is no specific information provided in the given documents about how long you can keep your work stuff before you have to return it. The documents do not cover this topic."
  - missing facts: disciplinary action up to and including dismissal; flags: wrongful_refusal
  - evidence: best retrieval score 0.5181, expected source retrieved: True; relevant passages were retrieved, yet the agent refused

### retrieval_miss (1)

Why: the passages the agent received did not contain the needed facts, so a grounded agent could not answer (chunking/top_k/query wording or a table row that embeds poorly).

- `ans-07` (fact): "What's the deadline for declaring personal interests?"
  - answer: "The deadline for declaring personal interests is 10 working days of becoming aware of it."
  - missing facts: become aware of it; flags: missing_facts
  - evidence: best retrieval score 0.3692, expected source retrieved: True; missing facts present in the given passages: 0/1

## How reliable is the judge?

- Calibration: the judge agreed with the known verdict on 8/10 labelled answers (80%); misses: verbose_correct, paraphrased_correct.
- Judge model `qwen2.5:3b`, agent model `qwen2.5:3b`: **the same model** (self-preference risk).
- 3 final cases were decided by the LLM judge (gray zones); 0 judge/deterministic disagreements were logged.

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

