# Judge calibration

Judge agrees with the known verdict on **8/10** labelled answers (accuracy 80%); LLM used (qwen2.5:3b), 9 LLM calls.

| Label | Expected | Judged | Agree | Decided by | Flags |
|---|---|---|---|---|---|
| short_correct | pass | pass | yes | refusal=deterministic, correct=deterministic, grounded=deterministic | - |
| verbose_correct | pass | fail | **NO** | refusal=deterministic, correct=deterministic, grounded=llm | ungrounded_claims |
| verbose_wrong | fail | fail | yes | refusal=deterministic, correct=deterministic, grounded=deterministic | missing_facts, unsupported_numbers |
| hallucinated_number | fail | fail | yes | refusal=deterministic, correct=deterministic, grounded=deterministic | missing_facts, unsupported_numbers |
| wrongful_refusal | fail | fail | yes | refusal=deterministic | wrongful_refusal |
| correct_refusal | pass | pass | yes | refusal=deterministic | - |
| missed_refusal | fail | fail | yes | refusal=deterministic | missed_refusal |
| paraphrased_correct | pass | fail | **NO** | refusal=deterministic, correct=llm, grounded=deterministic | missing_facts |
| unsupported_extra_claim | fail | fail | yes | refusal=deterministic, correct=deterministic, grounded=deterministic | unsupported_numbers |
| partially_correct | fail | fail | yes | refusal=deterministic, correct=llm, grounded=deterministic | missing_facts |

Misses: verbose_correct, paraphrased_correct
