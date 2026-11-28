# Optimization log

Baseline: 19/21 (90%), mean 0.956. Final: 19/21 (90%), mean 0.956. Stop: two consecutive changes did not improve the score.

Every eval ran with reproducible agent decoding (fixed temperature and seed). Cases whose verdict flipped were re-run under both configs; only flips that reproduced count as fixed / regressions, the rest are listed as unstable.

| Iter | Category | Operator | Pass before -> after | Mean before -> after | Fixed | Regressions | Unstable | Decision |
|---|---|---|---|---|---|---|---|---|
| 1 | retrieval_miss/right_source_wrong_chunk | widen_retrieval | 90% -> 81% | 0.956 -> 0.895 | - | ans-05, oos-04 | - | REVERTED |
| 2 | retrieval_miss/right_source_wrong_chunk | keyword_query | 90% -> 90% | 0.956 -> 0.956 | - | - | - | REVERTED |

## Iteration 1: widen_retrieval (reverted)

What changed: more and looser retrieval (top_k +2, floor -0.05)
Why: 1 of 2 failures classified as retrieval_miss/right_source_wrong_chunk; operator 'widen_retrieval' (top_k +2, similarity floor -0.05)
Failures addressed: edge-01
Decision: pass rate 90% -> 81% (confirmed 81%), mean 0.956 -> 0.895; fixed 0, regressions 2, unstable (did not reproduce on re-check) 0; REVERTED: no confirmed score improvement

Config diff:
- `retrieval.similarity_threshold: 0.25 -> 0.2`
- `retrieval.top_k: 5 -> 7`
- `version: 1 -> 2`

## Iteration 2: keyword_query (reverted)

What changed: add a keyword re-query merged with the semantic one
Why: 1 of 2 failures classified as retrieval_miss/right_source_wrong_chunk; operator 'keyword_query' (keyword re-query merged in)
Failures addressed: edge-01
Decision: pass rate 90% -> 90% (confirmed 90%), mean 0.956 -> 0.956; fixed 0, regressions 0; REVERTED: no confirmed score improvement

Config diff:
- `retrieval.keyword_query: false -> true`
- `version: 1 -> 2`
