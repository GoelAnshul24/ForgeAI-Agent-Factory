# Final report: PartPurchaser

**Result: 18/21 eval cases passed (86%), mean score 0.942** on a generated eval set of 21 cases (target 24, shortfall {'edge_case': 3}).
This number measures this eval set with this judge; read the limitations below before relying on it.

> **Why this score may be inflated:** the eval set was generated from the same documents by the same small model family; the cases are short single-fact questions more often than real user questions are; the judge is the same model as the agent (self-preference); and with 21 cases one case is 5% of the score.

## Brief and requirements

> Anchorline Fleet Supply wants an assistant for its procurement officers who buy spare parts for the fleet. Officers should be able to look up parts in the catalogue by part number or description and get the unit price, supplier, lead time and stock level, calculate order totals for given quantities including volume discounts, and understand each supplier's payment terms, minimum order values, delivery and express shipping options, warranty periods and the returns process. Answers must be precise and cite their source.

- Scope: The assistant will help procurement officers at Anchorline Fleet Supply look up parts in the catalogue by part number or description, calculate order totals, understand supplier payment terms, minimum order values, delivery options, and the returns process.
- Audience: Procurement officers at Anchorline Fleet Supply who buy spare parts for the fleet
- Tone: Formal and professional
- Must answer: unit price; lead time; stock level; order total; payment terms; minimum order value; delivery options; returns process; volume discounts; express shipping; warranty periods
- Must refuse: -
- Assumptions recorded: 10

## Groundability flags

- **unit price**: partial; kept; agent must answer only the aspects the documents cover
- **lead time**: partial; kept; agent must answer only the aspects the documents cover
- **stock level**: partial; kept; agent must answer only the aspects the documents cover
- **order total**: partial; kept; agent must answer only the aspects the documents cover
- **payment terms**: partial; kept; agent must answer only the aspects the documents cover
- **minimum order value**: partial; kept; agent must answer only the aspects the documents cover
- **delivery options**: partial; kept; agent must answer only the aspects the documents cover
- **returns process**: partial; kept; agent must answer only the aspects the documents cover
- **volume discounts**: partial; kept; agent must answer only the aspects the documents cover
- **warranty periods**: partial; kept; agent must answer only the aspects the documents cover
- assumed refusals dropped because the documents cover them: sensitive information related to parts and suppliers
- requested subjects restored after the writer dropped them: volume discounts, express shipping, warranty periods

## Final agent configuration

- Version 1; chunking `sentence_window` 600/90; top_k 5, floor 0.25, keyword re-query False; refuse below 0.3; temperature 0.1
- Refuse topics: - (absolute: -)
- Output contract: JSON answer, sources, confidence, refused, refusal_reason; citations required

### Tools

| Tool | Decision | Reason |
|---|---|---|
| `csv_lookup` | attached | attached because requested topic(s) 'unit price' are answered from CSV data (parts_catalogue.csv); the LLM also proposed it |
| `calculator` | attached | attached because the request implies computation ('calculate', 'total', 'totals'); added by the validator although the LLM did not propose it |
| `weather` | rejected | rejected because nothing in the brief, the requested topics or the requester's answers mentions weather (a place name alone is not evidence) |
| `current_date` | rejected | rejected because no requested answer depends on today's date (no deadlines, expiry, 'today' or days-until wording) |

## Per-iteration scorecard

| Iteration | Change | Pass rate | Mean score | Fixed | Regressions | Decision |
|---|---|---|---|---|---|---|
| 0 (baseline) | - | 86% (18/21) | 0.942 | - | - | - |
| 1 | widen_retrieval: more and looser retrieval (top_k +2, floor -0.05) | 86% -> 81% | 0.942 -> 0.887 | 1 | 2 | REVERTED |
| 2 | keyword_query: add a keyword re-query merged with the semantic one | 86% -> 86% | 0.942 -> 0.935 | 0 | 0 | REVERTED |

Loop stopped: two consecutive changes did not improve the score.

Final by type: answerable 11/12, out_of_scope 6/6, edge_case 1/3.

## What still fails, and why

### prompt_defect (1)

Why: the right passages were in context but the answer missed, misread or only partly used them (or broke the citation/format contract).

- `ans-11` (fact): "What is the approval limit for orders up to 15,000 EUR?"
  - answer: "Orders between 15,000 EUR and 50,000 EUR require approval by the Head of Procurement, and orders above 50,000 EUR require approval by the Technical Director."
  - missing facts: Procurement officers; flags: missing_facts
  - evidence: best retrieval score 0.6907, expected source retrieved: True; missing facts present in the given passages: 1/1

### retrieval_miss (1)

Why: the passages the agent received did not contain the needed facts, so a grounded agent could not answer (chunking/top_k/query wording or a table row that embeds poorly).

- `edge-01` (ambiguous): "How long does it take to get a part from Kestrel?"
  - answer: "The lead time for a part from Kestrel Industrial is 5 days."
  - missing facts: 13; flags: missing_facts
  - evidence: best retrieval score 0.5454, expected source retrieved: True; missing facts present in the given passages: 0/1

### hallucination (1)

Why: the answer contains numbers or claims that are not in the retrieved passages, although relevant passages were retrieved.

- `edge-02` (false_premise): "Why does Nordhavn Engineering allow orders for more than 17 units of the expansion valve?"
  - answer: "Nordhavn Engineering allows orders for more than 17 units of the expansion valve 12 kW because the minimum order quantity (min_order_qty) for this part is 1. The stock quantity (stock_qty) is 17, whic"
  - missing facts: -; flags: ungrounded_claims
  - evidence: best retrieval score 0.5452, expected source retrieved: True; claims/numbers not in the retrieved passages while retrieval was fine

## How reliable is the judge?

- Calibration: the judge agreed with the known verdict on 8/10 labelled answers (80%); misses: verbose_correct, paraphrased_correct.
- Judge model `qwen2.5:3b`, agent model `qwen2.5:3b`: **the same model** (self-preference risk).
- 2 final cases were decided by the LLM judge (gray zones); 0 judge/deterministic disagreements were logged.

## Limitations

- Small local model (agent, generator and judge): answers and judgements vary between runs; scores move by a case or two on re-runs.
- Eval set size: 21 generated cases; each case is 5% of the pass rate. Some generated cases are weak (contrived edge cases), which can both depress and inflate the score.
- Judge noise: deterministic checks decide most cases, but gray zones depend on a 3B model; calibration accuracy above is the best estimate of that error.
- The optimizer tries one targeted change per iteration (max 3) and keeps it only if it improves the score without net regressions; it does not explore combinations.

## What I would do next

- Use a larger or different judge model than the agent (removes the self-preference caveat) and re-run calibration with more labelled items.
- Grow the eval set (more cases per subtype, several seeds) and report confidence intervals instead of a single pass rate.
- Route table questions to csv_lookup deterministically (row retrieval is the weakest point of embedding search on CSV data).
- Add a hybrid lexical+semantic retriever and a reranker before trying further prompt rules.
- Let the optimizer combine two compatible fixes per iteration once single fixes stall.
