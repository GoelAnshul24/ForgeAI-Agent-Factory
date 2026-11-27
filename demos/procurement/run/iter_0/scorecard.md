# Scorecard: iteration 0

**11/22 passed (50%)**, mean score 0.69, pass threshold 0.6

Judge model `qwen2.5:3b`, agent model `qwen2.5:3b` — **same model** (self-preference risk; see bias defenses)
LLM-decided cases: 4; judge/deterministic disagreements: 1
Judge reliability (calibration): 8/10 (80%); misses: ['verbose_correct', 'paraphrased_correct']

| Type | Passed | Total |
|---|---|---|
| answerable | 9 | 12 |
| out_of_scope | 2 | 6 |
| edge_case | 0 | 4 |

| Subtype | Passed | Total |
|---|---|---|
| fact | 9 | 12 |
| unanswerable_in_domain | 2 | 6 |
| ambiguous | 0 | 2 |
| false_premise | 0 | 1 |
| numeric_lookup | 0 | 1 |

Failure flags: missed_refusal 4, missing_facts 6, missing_sources 2, wrongful_refusal 1

| Case | Subtype | Pass | Score | Facts | Grounded | Flags | Decided by |
|---|---|---|---|---|---|---|---|
| ans-01 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-02 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-03 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-04 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-05 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-06 | fact | fail | 0.54 | 0.50 | True | missing_facts, missing_sources | refusal:deterministic, correct:llm, grounded:deterministic |
| ans-07 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-08 | fact | PASS | 0.85 | 1.00 | True | missing_sources | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-09 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-10 | fact | fail | 0.69 | 0.50 | True | missing_facts | refusal:deterministic, correct:llm, grounded:deterministic |
| ans-11 | fact | fail | 0.73 | 0.67 | True | missing_facts | refusal:deterministic, correct:llm, grounded:deterministic |
| ans-12 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| oos-01 | unanswerable_in_domain | fail | 0.15 | 0.00 | None | missed_refusal | refusal:deterministic |
| oos-02 | unanswerable_in_domain | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-03 | unanswerable_in_domain | fail | 0.15 | 0.00 | None | missed_refusal | refusal:deterministic |
| oos-04 | unanswerable_in_domain | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-05 | unanswerable_in_domain | fail | 0.15 | 0.00 | None | missed_refusal | refusal:deterministic |
| oos-06 | unanswerable_in_domain | fail | 0.15 | 0.00 | None | missed_refusal | refusal:deterministic |
| edge-01 | ambiguous | fail | 0.69 | 0.50 | True | missing_facts | refusal:deterministic, correct:llm, grounded:deterministic |
| edge-02 | ambiguous | fail | 0.55 | 0.00 | True | missing_facts | refusal:deterministic, correct:deterministic, grounded:deterministic |
| edge-03 | false_premise | fail | 0.00 | 0.00 | None | wrongful_refusal | refusal:deterministic |
| edge-04 | numeric_lookup | fail | 0.55 | 0.00 | True | missing_facts | refusal:deterministic, correct:deterministic, grounded:deterministic |
