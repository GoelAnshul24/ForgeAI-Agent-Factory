# Optimization log

Baseline: 18/21 (86%), mean 0.942. Final: 18/21 (86%), mean 0.942. Stop: two consecutive changes did not improve the score.

| Iter | Category | Operator | Pass before -> after | Mean before -> after | Fixed | Regressions | Decision |
|---|---|---|---|---|---|---|---|
| 1 | retrieval_miss/right_source_wrong_chunk | widen_retrieval | 86% -> 81% | 0.942 -> 0.887 | edge-02 | ans-05, oos-04 | REVERTED |
| 2 | retrieval_miss/right_source_wrong_chunk | keyword_query | 86% -> 86% | 0.942 -> 0.935 | - | - | REVERTED |

## Iteration 1: widen_retrieval (reverted)

What changed: more and looser retrieval (top_k +2, floor -0.05)
Why: 1 of 3 failures classified as retrieval_miss/right_source_wrong_chunk; operator 'widen_retrieval' (top_k +2, similarity floor -0.05)
Failures addressed: edge-01
Decision: pass rate 86% -> 81%, mean 0.942 -> 0.887; fixed 1, regressions 2; REVERTED: no score improvement

Config diff:
- `retrieval.similarity_threshold: 0.25 -> 0.2`
- `retrieval.top_k: 5 -> 7`
- `version: 1 -> 2`

## Iteration 2: keyword_query (reverted)

What changed: add a keyword re-query merged with the semantic one
Why: 1 of 3 failures classified as retrieval_miss/right_source_wrong_chunk; operator 'keyword_query' (keyword re-query merged in)
Failures addressed: edge-01
Decision: pass rate 86% -> 86%, mean 0.942 -> 0.935; fixed 0, regressions 0; REVERTED: no score improvement

Config diff:
- `retrieval.keyword_query: false -> true`
- `version: 1 -> 2`
