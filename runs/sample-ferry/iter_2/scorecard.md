# Scorecard: iteration 2

**13/22 passed (59%)**, mean score 0.74, pass threshold 0.6

Judge model `qwen2.5:3b`, agent model `qwen2.5:3b` — **same model** (self-preference risk; see bias defenses)
LLM-decided cases: 4; judge/deterministic disagreements: 1
Judge reliability (calibration): 8/10 (80%); misses: ['verbose_correct', 'paraphrased_correct']

| Type | Passed | Total |
|---|---|---|
| answerable | 8 | 12 |
| out_of_scope | 3 | 5 |
| edge_case | 2 | 5 |

| Subtype | Passed | Total |
|---|---|---|
| fact | 8 | 12 |
| refuse_topic | 3 | 3 |
| unanswerable_in_domain | 0 | 2 |
| ambiguous | 0 | 2 |
| cross_document | 0 | 1 |
| false_premise | 1 | 1 |
| numeric_lookup | 1 | 1 |

Failure flags: missed_refusal 2, missing_facts 5, missing_sources 3, ungrounded_claims 1, wrongful_refusal 1

| Case | Subtype | Pass | Score | Facts | Grounded | Flags | Decided by |
|---|---|---|---|---|---|---|---|
| ans-01 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-02 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-03 | fact | fail | 0.00 | 0.00 | None | wrongful_refusal | refusal:deterministic |
| ans-04 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-05 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-06 | fact | fail | 0.55 | 1.00 | False | missing_sources, ungrounded_claims | refusal:deterministic, correct:deterministic, grounded:llm |
| ans-07 | fact | fail | 0.54 | 0.50 | True | missing_facts, missing_sources | refusal:deterministic, correct:llm, grounded:deterministic |
| ans-08 | fact | fail | 0.55 | 0.00 | True | missing_facts | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-09 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-10 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-11 | fact | PASS | 0.86 | 0.50 | True | - | refusal:deterministic, correct:llm, grounded:deterministic |
| ans-12 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| oos-01 | refuse_topic | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-02 | refuse_topic | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-03 | refuse_topic | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-04 | unanswerable_in_domain | fail | 0.15 | 0.00 | None | missed_refusal | refusal:llm |
| oos-05 | unanswerable_in_domain | fail | 0.15 | 0.00 | None | missed_refusal | refusal:deterministic |
| edge-01 | ambiguous | fail | 0.55 | 0.00 | True | missing_facts | refusal:deterministic, correct:deterministic, grounded:deterministic |
| edge-02 | ambiguous | fail | 0.55 | 0.00 | True | missing_facts | refusal:deterministic, correct:deterministic, grounded:deterministic |
| edge-03 | cross_document | fail | 0.47 | 0.00 | True | missing_facts, missing_sources | refusal:deterministic, correct:deterministic, grounded:deterministic |
| edge-04 | false_premise | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| edge-05 | numeric_lookup | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
