# Demo document synthesis prompts

The demo documents under `demos/*/docs/` are synthetic and fictional (no real company). The prose
documents were written by an LLM from the prompts in this folder (the committed texts were produced
with Claude from exactly these prompts, then frozen so the demo runs are reproducible); the parts
catalogue CSV is generated deterministically by `scripts/synthesize_demo_docs.py` from the spec in
`procurement_catalogue.md`. `scripts/synthesize_demo_docs.py --llm` regenerates the prose with the
configured local LLM; `--render` (default) rebuilds the CSV and the supplier PDFs from the frozen
sources.

| Prompt | Output |
|---|---|
| `hr_leave_policy.md` | demos/hr/docs/leave_policy.md |
| `hr_code_of_conduct.md` | demos/hr/docs/code_of_conduct.md |
| `hr_travel_expense.md` | demos/hr/docs/travel_expense_policy.md |
| `procurement_supplier_terms.md` | demos/procurement/sources/supplier_terms.md -> docs/supplier_terms.pdf |
| `procurement_delivery_warranty.md` | demos/procurement/sources/delivery_warranty.md -> docs/delivery_warranty.pdf |
| `procurement_catalogue.md` | demos/procurement/docs/parts_catalogue.csv (deterministic generator spec) |
