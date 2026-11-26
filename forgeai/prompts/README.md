# ForgeAI prompts

Every prompt ForgeAI sends to an LLM lives in this folder as a versioned file. The
assignment requires these generation prompts to be committed, so pipeline code never
embeds prompt text inline: it loads it from here.

## Conventions
- One file per prompt: `<stage>_<purpose>.v<N>.md`, e.g. `intake_questions.v1.md`,
  `eval_generate_answerable.v1.md`, `judge_facts.v1.md`.
- Never edit a published version in place. Bump to `.v2.md` and keep the old file, so
  committed run artifacts stay reproducible. Each run records the prompt versions it used.
- Placeholders use `{{double_braces}}`, filled by `forgeai.prompts.load_prompt(name, **values)`
  (latest version unless `version=` is given; a missing value raises `PromptError`).
- Prompts must be **domain-agnostic**: no HR, procurement or other demo-specific wording.
  Examples inside prompts must use neutral, invented domains.
- Output format instructions belong in the prompt, but the schema itself is injected by
  `LLMClient.generate_json`, so it stays in sync with the Pydantic model.

## Index
| Prompt | Stage | Output schema |
|---|---|---|
| `doc_summary.v1.md` | Document inventory (Step 2): per-file summary + topics from sampled chunks | `docproc.inventory.TopicSummary` |
