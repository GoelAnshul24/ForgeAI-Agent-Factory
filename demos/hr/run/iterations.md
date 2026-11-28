# Optimization log

Baseline: 17/22 (77%), mean 0.862. Final: 17/22 (77%), mean 0.862. Stop: two consecutive changes did not improve the score.

| Iter | Category | Operator | Pass before -> after | Mean before -> after | Fixed | Regressions | Decision |
|---|---|---|---|---|---|---|---|
| 1 | prompt_defect/ignored_context | llm_prompt_patch | 77% -> 64% | 0.862 -> 0.82 | oos-02 | ans-04, ans-06, ans-10, oos-03 | REVERTED |
| 2 | wrong_refusal/missed_refusal | question_support | 77% -> 77% | 0.862 -> 0.869 | oos-02 | ans-04 | REVERTED |

## Iteration 1: llm_prompt_patch (reverted)

What changed: prompt rule added: Read all passages to identify all relevant information and avoid omissions.
Why: 2 of 5 failures classified as prompt_defect/ignored_context; operator 'llm_prompt_patch' (one LLM-proposed general prompt rule (leak-guarded))
Failures addressed: ans-01, edge-01
Decision: pass rate 77% -> 64%, mean 0.862 -> 0.82; fixed 1, regressions 4; REVERTED: no score improvement

Config diff:
- `system_prompt: + ## Optimizer rules`
- `system_prompt: + - Read all passages to identify all relevant information and avoid omissions.`
- `version: 1 -> 2`

## Iteration 2: question_support (reverted)

What changed: question-support check on (refuse when < 34% of the question's content words occur in the retrieved context)
Why: 1 of 5 failures classified as wrong_refusal/missed_refusal; operator 'question_support' (refuse when most question terms are absent from the retrieved context)
Failures addressed: oos-02
Decision: pass rate 77% -> 77%, mean 0.862 -> 0.869; fixed 1, regressions 1; REVERTED: no score improvement

Config diff:
- `refusal_policy.min_question_coverage: 0.0 -> 0.34`
- `version: 1 -> 2`
