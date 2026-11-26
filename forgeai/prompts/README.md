# ForgeAI prompts

Every prompt ForgeAI sends to an LLM lives in this folder as a versioned file. The
assignment requires these generation prompts to be committed, so pipeline code never
embeds prompt text inline: it loads it from here.

## Conventions
- One file per prompt: `<stage>_<purpose>.v<N>.md`, e.g. `intake_questions.v1.md`,
  `eval_generate_answerable.v1.md`, `judge_facts.v1.md`.
- Never edit a published version in place. Bump to `.v2.md` and keep the old file, so
  committed run artifacts stay reproducible. Each run records the prompt versions it used.
- Placeholders use `{{double_braces}}` and are filled by a small loader (added in Step 3).
- Prompts must be **domain-agnostic**: no HR, procurement or other demo-specific wording.
  Examples inside prompts must use neutral, invented domains.
- Output format instructions belong in the prompt, but the schema itself is injected by
  `LLMClient.generate_json`, so it stays in sync with the Pydantic model.

## Index
_(empty: prompts are added from Step 3 onward)_
