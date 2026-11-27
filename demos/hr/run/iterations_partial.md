# Iterations (reconstructed after interruption): demo-hr

> The optimizer was stopped at the submission cutoff before it wrote iterations.json. Comparisons are against the baseline iter_0 (each iteration's candidate config is in iter_<n>/agent_config.json); 'accept_rule_met' applies the loop's rule post hoc. The loop's own decision was not logged; it is inferred from the next iteration's config version where one exists (higher = built on it = accepted). final_report.md is the pipeline's PARTIAL report and scores the baseline iter_0.

Baseline iter_0: **17/22** (77%), mean score 0.87

| Iter | Change vs baseline | Passed | Pass rate before -> after | Mean before -> after | Fixed | Regressions | Accept rule met | Loop decision (inferred) |
|---|---|---|---|---|---|---|---|---|
| 1 | refusal_policy.min_top_score: 0.3 -> 0.35<br>system_prompt: + ## Optimizer rules | - If the retrieved context does not explicitly contain the answer, refuse: set "refused": true and give a refusal_reason. Never present "the documents do not specify ..." as a normal answer.<br>version: 1 -> 2 | 17/22 | 77% -> 77% | 0.87 -> 0.874 | - | - | no | reverted |
| 2 | refusal_policy.min_top_score: 0.3 -> 0.25<br>system_prompt: + ## Optimizer rules | - If the retrieved context contains information that answers the question, even only part of it, answer from that information and cite it. Refuse only when the context has nothing relevant to the question.<br>version: 1 -> 2 | 18/22 | 77% -> 82% | 0.87 -> 0.887 | edge-04 | - | yes | accepted |
| 3 | refusal_policy.min_top_score: 0.3 -> 0.25<br>retrieval.similarity_threshold: 0.25 -> 0.2<br>retrieval.top_k: 5 -> 7<br>system_prompt: + ## Optimizer rules | - If the retrieved context contains information that answers the question, even only part of it, answer from that information and cite it. Refuse only when the context has nothing relevant to the question.<br>version: 1 -> 3 | - | config written, evaluation interrupted by the stop; no score | - | - | - | - | - |
