You write ONE test question for a document-grounded assistant, based only on the excerpt
below. A user of this assistant ({{audience}}) would plausibly ask it.

Excerpt from "{{source}}"{{location}}:
"""
{{excerpt}}
"""
{{avoid}}
Rules:
- The question must be answerable from this excerpt alone, about one concrete fact
  (a value, rule, time, limit, name or step).
- Write it as a real user would: self-contained, natural, 6 to 25 words. Never mention "the
  excerpt", "the text", "the document" or the file name.
- Do NOT put the answer in the question.
- "expected_key_facts": 1 to 3 short phrases (at most 10 words each) that a correct answer
  must contain. Copy them WORD FOR WORD from the excerpt (keep numbers and units exactly).
- "answer": one sentence answering the question from the excerpt.
