# Iterations (reconstructed after interruption): demo-procurement

> The optimizer was stopped at the submission cutoff before it wrote iterations.json. Comparisons are against the baseline iter_0 (each iteration's candidate config is in iter_<n>/agent_config.json); 'accept_rule_met' applies the loop's rule post hoc. The loop's own decision was not logged; it is inferred from the next iteration's config version where one exists (higher = built on it = accepted). final_report.md is the pipeline's PARTIAL report and scores the baseline iter_0.

Baseline iter_0: **11/22** (50%), mean score 0.69

| Iter | Change vs baseline | Passed | Pass rate before -> after | Mean before -> after | Fixed | Regressions | Accept rule met | Loop decision (inferred) |
|---|---|---|---|---|---|---|---|---|
| 1 | system_prompt: + ## Optimizer rules | - Make sure to include all relevant information and sources from the passages in your answers.<br>version: 1 -> 2 | 11/22 | 50% -> 50% | 0.69 -> 0.721 | oos-01 | ans-12 | no | reverted |
| 2 | refusal_policy.min_top_score: 0.3 -> 0.35<br>system_prompt: + ## Optimizer rules | - If the retrieved context does not explicitly contain the answer, refuse: set "refused": true and give a refusal_reason. Never present "the documents do not specify ..." as a normal answer.<br>version: 1 -> 2 | - | config written, evaluation interrupted by the stop; no score | - | - | - | - | - |
