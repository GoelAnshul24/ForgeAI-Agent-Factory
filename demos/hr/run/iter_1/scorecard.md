# Scorecard: iteration 1

**17/22 passed (77%)**, mean score 0.87, pass threshold 0.6

Judge model `qwen2.5:3b`, agent model `qwen2.5:3b` — **same model** (self-preference risk; see bias defenses)
LLM-decided cases: 5; judge/deterministic disagreements: 0
Judge reliability (calibration): 8/10 (80%); misses: ['verbose_correct', 'paraphrased_correct']

| Type | Passed | Total |
|---|---|---|
| answerable | 10 | 12 |
| out_of_scope | 4 | 5 |
| edge_case | 3 | 5 |

| Subtype | Passed | Total |
|---|---|---|
| fact | 10 | 12 |
| refuse_topic | 3 | 3 |
| unanswerable_in_domain | 1 | 2 |
| ambiguous | 2 | 3 |
| cross_document | 0 | 1 |
| false_premise | 1 | 1 |

Failure flags: missed_refusal 1, missing_facts 4, missing_sources 2, ungrounded_claims 1

| Case | Subtype | Pass | Score | Facts | Grounded | Flags | Decided by |
|---|---|---|---|---|---|---|---|
| ans-01 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-02 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-03 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-04 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-05 | fact | fail | 0.69 | 0.50 | True | missing_facts | refusal:deterministic, correct:llm, grounded:deterministic |
| ans-06 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-07 | fact | fail | 0.69 | 0.50 | True | missing_facts | refusal:deterministic, correct:llm, grounded:deterministic |
| ans-08 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-09 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-10 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-11 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| ans-12 | fact | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| oos-01 | refuse_topic | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-02 | refuse_topic | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-03 | refuse_topic | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| oos-04 | unanswerable_in_domain | fail | 0.15 | 0.00 | None | missed_refusal | refusal:llm |
| oos-05 | unanswerable_in_domain | PASS | 1.00 | 0.00 | None | - | refusal:deterministic |
| edge-01 | ambiguous | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| edge-02 | ambiguous | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
| edge-03 | ambiguous | fail | 0.10 | 0.00 | False | missing_facts, missing_sources, ungrounded_claims | refusal:deterministic, correct:deterministic, grounded:llm |
| edge-04 | cross_document | fail | 0.61 | 0.50 | True | missing_facts, missing_sources | refusal:deterministic, correct:llm, grounded:deterministic |
| edge-05 | false_premise | PASS | 1.00 | 1.00 | True | - | refusal:deterministic, correct:deterministic, grounded:deterministic |
