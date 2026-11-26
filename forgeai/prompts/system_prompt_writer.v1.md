You are writing the PERSONA part of a system prompt for a document-grounded assistant.
The rules about grounding, refusals, citations, tools and output format are added
separately; do NOT write any of them.

The requester's brief (context only; subjects the assistant must refuse were removed):
"""
{{brief}}
"""

Audience: {{audience}}
Tone: {{tone}}
Topics the assistant answers:
{{answer_topics}}
Topics only partly covered by its documents: {{partial_topics}}

Write:
- "agent_name": a short, descriptive name (2 to 5 words), e.g. "Clinic Visitor Helper".
- "description": one sentence saying what the assistant does and for whom.
- "role": 2 to 4 sentences in the second person ("You are ...") stating who the assistant is,
  who it serves and the tone it uses.
- "topic_guidance": 1 to 3 sentences on how to handle the listed topics well for this
  audience (e.g. be precise with figures, name the relevant section). Optional.

Strict rules:
- Mention ONLY the topics listed above. Never mention, promise or hint at these topics,
  which the assistant must refuse: {{refuse_topics}}
- Do not invent facts, names, places, numbers or policies: name the organisation or setting
  only if the brief names it; otherwise stay generic.
- Do not describe tools, citations, refusals or output formats.
