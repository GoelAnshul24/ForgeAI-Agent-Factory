# Optimization log

Baseline: 17/22 (77%), mean 0.862. Final: 17/22 (77%), mean 0.862. Stop: two consecutive changes did not improve the score.

Every eval ran with reproducible agent decoding (fixed temperature and seed). Cases whose verdict flipped were re-run under both configs; only flips that reproduced count as fixed / regressions, the rest are listed as unstable.

| Iter | Category | Operator | Pass before -> after | Mean before -> after | Fixed | Regressions | Unstable | Decision |
|---|---|---|---|---|---|---|---|---|
| 1 | prompt_defect/ignored_context | llm_prompt_patch | 77% -> 77% | 0.862 -> 0.848 | oos-02 | oos-03 | - | REVERTED |
| 2 | wrong_refusal/missed_refusal | question_support | 77% -> 77% | 0.862 -> 0.844 | - | - | - | REVERTED |

## Iteration 1: llm_prompt_patch (reverted)

What changed: prompt rule added: Ensure all relevant cases and scenarios are considered, including edge cases and variations.
Why: 2 of 5 failures classified as prompt_defect/ignored_context; operator 'llm_prompt_patch' (one LLM-proposed general prompt rule (leak-guarded))
Failures addressed: ans-01, edge-01
Decision: pass rate 77% -> 77% (confirmed 77%), mean 0.862 -> 0.848; fixed 1, regressions 1, unstable (did not reproduce on re-check) 0; REVERTED: no confirmed score improvement

Config diff:
- `system_prompt: + ## Optimizer rules`
- `system_prompt: + - Ensure all relevant cases and scenarios are considered, including edge cases and variations.`
- `version: 1 -> 2`

## Iteration 2: question_support (reverted)

What changed: question-support check on (refuse when < 34% of the question's content words occur in the retrieved context)
Why: 1 of 5 failures classified as wrong_refusal/missed_refusal; operator 'question_support' (refuse when most question terms are absent from the retrieved context)
Failures addressed: oos-02
Decision: pass rate 77% -> 77% (confirmed 77%), mean 0.862 -> 0.844; fixed 0, regressions 0; REVERTED: no confirmed score improvement

Config diff:
- `refusal_policy.min_question_coverage: 0.0 -> 0.34`
- `version: 1 -> 2`
