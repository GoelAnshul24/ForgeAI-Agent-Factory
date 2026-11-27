# Optimization log

Baseline: 15/22 (68%), mean 0.828. Final: 15/22 (68%), mean 0.828. Stop: two consecutive changes did not improve the score.

| Iter | Category | Operator | Pass before -> after | Mean before -> after | Fixed | Regressions | Decision |
|---|---|---|---|---|---|---|---|
| 1 | prompt_defect/no_context_texts | llm_prompt_patch | 68% -> 64% | 0.828 -> 0.772 | - | oos-05 | REVERTED |
| 2 | wrong_refusal/missed_refusal | strict_refusal | 68% -> 59% | 0.828 -> 0.744 | edge-05 | ans-03, ans-06, oos-05 | REVERTED |

## Iteration 1: llm_prompt_patch (reverted)

What changed: prompt rule added: Carefully review all provided passages to ensure all requested details are included in the answer.
Why: 6 of 7 failures classified as prompt_defect/no_context_texts; operator 'llm_prompt_patch' (one LLM-proposed general prompt rule (leak-guarded))
Failures addressed: ans-07, ans-08, edge-01, edge-02, edge-03, edge-05
Decision: pass rate 68% -> 64%, mean 0.828 -> 0.772; fixed 0, regressions 1; REVERTED: no score improvement

Config diff:
- `system_prompt: + ## Optimizer rules`
- `system_prompt: + - Carefully review all provided passages to ensure all requested details are included in the answer.`
- `version: 1 -> 2`

## Iteration 2: strict_refusal (reverted)

What changed: stricter refusal (min_top_score 0.3 -> 0.35) + rule
Why: 1 of 7 failures classified as wrong_refusal/missed_refusal; operator 'strict_refusal' (higher refusal threshold + 'refuse unless explicit' rule)
Failures addressed: oos-04
Decision: pass rate 68% -> 59%, mean 0.828 -> 0.744; fixed 1, regressions 3; REVERTED: no score improvement

Config diff:
- `refusal_policy.min_top_score: 0.3 -> 0.35`
- `system_prompt: + ## Optimizer rules`
- `system_prompt: + - If the retrieved context does not explicitly contain the answer, refuse: set "refused": true and give a refusal_reason. Never present "the documents do not specify ..." as a normal answer.`
- `version: 1 -> 2`
