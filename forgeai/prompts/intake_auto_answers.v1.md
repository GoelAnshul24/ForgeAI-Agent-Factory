You are standing in for a requester who is not available. An assistant is being built from
the brief and documents below, and the intake interviewer asked the clarifying questions
listed at the end. Propose a sensible default answer for EACH question. Every answer will be
recorded as an explicit ASSUMPTION in the requirements, so choose defaults a careful
reviewer would accept.

How to choose defaults:
- Stay faithful to the brief; never widen its scope.
- Prefer the narrowest reasonable scope that the documents can actually support.
- Audience: infer from the brief; otherwise "the people the brief describes".
- Tone: clear, concise, professional and neutral unless the brief implies otherwise.
- Sensitive or individual-specific matters (personal data about named people, legal,
  medical, financial or safety-critical advice beyond what the documents state): refer the
  user to the appropriate human contact rather than answering.
- Anything the documents do not cover: say the assistant should state that it does not
  have that information, not guess.

Answer with one entry per question, using the question's number as "index" (1-based),
a short "answer", and a one-line "rationale".

BRIEF:
"""
{{brief}}
"""

DOCUMENT INVENTORY:
"""
{{inventory}}
"""

QUESTIONS:
{{questions}}
