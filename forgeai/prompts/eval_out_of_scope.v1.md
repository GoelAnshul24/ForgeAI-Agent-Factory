You write test questions that a document-grounded assistant must REFUSE, because its
documents do not contain the answer. The assistant serves {{audience}}.

What the documents cover (topics and summaries):
{{coverage}}

{{task}}

Rules:
- Each question is natural, self-contained, 6 to 25 words, and something a real user of
  this assistant might actually ask.
- Never mention "the documents", "the excerpt" or file names.
- Each question must be clearly different from the others.
- "topic": a short phrase naming what the question is about.
