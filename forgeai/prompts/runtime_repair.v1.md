An assistant replied to the question below, but its reply was not a valid answer object.
Rewrite it as the required JSON answer object.

Rules:
- Keep the meaning of the reply; do not add facts that are not in the reply or the context.
- "sources" may only contain source names that appear in the context headers below
  (or "tool:<name>" for a tool the assistant used).
- If the reply does not actually answer the question from the context, set "refused": true
  with a short "refusal_reason".

Context:
{{context}}

Question: {{question}}

Reply that could not be parsed:
"""
{{reply}}
"""
