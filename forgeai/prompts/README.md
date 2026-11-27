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
| `intake_questions.v1.md` | Intake (Step 4): ≤5 clarifying questions from brief + inventory | `intake.interviewer.QuestionList` |
| `intake_auto_answers.v1.md` | Intake, unattended mode: default answers recorded as assumptions | `intake.interviewer.AutoAnswers` |
| `requirements_writer.v1.md` | Intake: brief + Q&A + inventory → requirements draft | `intake.interviewer.RequirementsDraft` |
| `requirements_coverage.v1.md` | Intake: extract the brief's requested subjects (verified in code) to restore dropped topics | `intake.interviewer.SubjectList` |
| `groundability_check.v1.md` | Groundability guard: does retrieved evidence support a topic? (quote required) | `intake.groundability.GroundabilityCheck` |
| `tool_selection.v1.md` | Generator (Step 5), layer 1: advisory tool proposal (layer 2 rules decide) | `generator.tool_selection.ToolProposal` |
| `system_prompt_writer.v1.md` | Generator: persona part of the system prompt (rules are fixed templates) | `generator.system_prompt.PersonaDraft` |
| `runtime_user_turn.v1.md` | Runtime (Step 6): retrieved context + question for each turn | `schemas.agent_config.AgentAnswer` (or a tool call) |
| `runtime_tool_result.v1.md` | Runtime: feeds a tool result back, with calls remaining | AgentAnswer or tool call |
| `runtime_tool_limit.v1.md` | Runtime: tool-call limit (3) reached, answer now | AgentAnswer |
| `runtime_repair.v1.md` | Runtime: rewrite an unparseable reply as an answer object (via `generate_json`) | AgentAnswer |
| `eval_answerable.v1.md` | Eval generator (Step 7): one fact question + verbatim key facts from one chunk | `evals.generator.QADraft` |
| `eval_edge_cases.v1.md` | Eval generator: one edge-case question from 1–2 chunks; kind block inserted | `evals.generator.QADraft` |
| `eval_edge_ambiguous.v1.md`, `eval_edge_cross_document.v1.md`, `eval_edge_false_premise.v1.md`, `eval_edge_numeric_lookup.v1.md` | Instruction blocks per edge-case kind | (inserted into `eval_edge_cases`) |
| `eval_out_of_scope.v1.md` | Eval generator: batch of must-refuse questions | `evals.generator.OOSDraft` |
| `eval_oos_refuse_topic.v1.md`, `eval_oos_in_domain.v1.md` | Task blocks: refuse-topic vs in-domain unanswerable questions | (inserted into `eval_out_of_scope`) |
| `eval_oos_verify.v1.md` | Eval generator: veto check for relaxed-band out-of-scope candidates (answerable → dropped) | `evals.generator.AnswerabilityCheck` |
| `judge_rubric.v1.md` | Judge (Step 8): one criterion, one answer, reference facts/context; ignore length | `schemas.judge.JudgeVerdict` |
| `judge_criterion_{correct,grounded,refusal}.v1.md` | Criterion blocks inserted into the rubric | (inserted) |
| `failure_tiebreak.v1.md` | Optimizer (Step 9): retrieval_miss vs prompt_defect when only some facts were in context | `optimizer.classifier.TieBreak` |
| `prompt_patch.v1.md` | Optimizer: one general prompt rule from failing cases (leak-guarded) | `optimizer.fixes.PromptPatch` |
| `optimizer_rule_{clarify_refusal,strict_refusal,strict_grounding,answer_all_parts}.v1.md` | Fixed rule texts appended by fix operators under `## Optimizer rules` | (appended to agent prompts) |
