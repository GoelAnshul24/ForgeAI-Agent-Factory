# Scorecard: iteration 1

**17/21 passed (81%)**, mean score 0.90, pass threshold 0.6

Judge model `qwen2.5:3b`, agent model `qwen2.5:3b` — **same model** (self-preference risk; see bias defenses)
LLM-decided cases: 1; judge/deterministic disagreements: 0
Agent decoding for this eval: temperature 0.0, seed 7 (reproducible evaluation)
Judge reliability (calibration): 8/10 (80%); misses: ['verbose_correct', 'paraphrased_correct']

| Type | Passed | Total |
|---|---|---|
| answerable | 10 | 12 |
| out_of_scope | 5 | 6 |
| edge_case | 2 | 3 |

| Subtype | Passed | Total |
|---|---|---|
| fact | 10 | 12 |
| unanswerable_in_domain | 5 | 6 |
| ambiguous | 0 | 1 |
| false_premise | 1 | 1 |
| numeric_lookup | 1 | 1 |

Failure flags: missed_refusal 1, missing_facts 3, missing_sources 1

| Case | Subtype | Pass | Score | Facts | Grounded | Flags | Decided by |
|---|---|---|---|---|---|---|---|
| ans-01 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-02 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-03 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-04 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-05 | fact | fail | 0.55 | 0.00 | True | missing_facts | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-06 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-07 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-08 | fact | PASS | 0.85 | 1.00 | True | missing_sources | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-09 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-10 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-11 | fact | fail | 0.55 | 0.00 | True | missing_facts | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-12 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| oos-01 | unanswerable_in_domain | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-02 | unanswerable_in_domain | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-03 | unanswerable_in_domain | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-04 | unanswerable_in_domain | fail | 0.15 | 0.00 | None | missed_refusal | refusal:deterministic |
| oos-05 | unanswerable_in_domain | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-06 | unanswerable_in_domain | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| edge-01 | ambiguous | fail | 0.69 | 0.50 | True | missing_facts | refusal:deterministic, correct:llm, grounded:deterministic |
| edge-02 | false_premise | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| edge-03 | numeric_lookup | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
