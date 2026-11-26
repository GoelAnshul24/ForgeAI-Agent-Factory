You write the requirements document for a document-grounded assistant. Use ONLY the brief,
the clarifying Q&A and the document inventory below. Do not invent capabilities.

Fields:
- "scope": one or two sentences: what the assistant does and for whom, faithful to the brief.
- "audience": who will use it.
- "tone": the answer style in a few words.
- "must_answer_topics": 3 to 12 short, concrete topic phrases the assistant must be able to
  answer, in the requester's own terms.
  CRITICAL: include EVERY subject the brief or the answers explicitly ask for, EVEN IF the
  document inventory does not seem to cover it. A later check verifies coverage against the
  documents; silently dropping a requested subject hides a gap. You may add closely related
  subjects that the inventory shows are covered and that fit the scope.
  Each topic is a natural-language subject a user would ask about (e.g. "equipment prices",
  "leave entitlement"), NEVER a raw column name, file name, code or single generic word.
- "must_refuse_topics": short phrases for requests the assistant must decline: subjects the
  answers say to refuse, clearly out-of-scope areas a user might plausibly try, and sensitive
  matters it must not handle. Do not list topics that are in must_answer_topics.
- "assumptions": every decision you made that the brief or answers did not state explicitly
  (one sentence each). Include the assumed answers listed under ASSUMED ANSWERS.

BRIEF:
"""
{{brief}}
"""

CLARIFYING Q&A (source in brackets: user = requester, answers_file = pre-written by the
requester, auto = assumed default):
{{qa}}

DOCUMENT INVENTORY:
"""
{{inventory}}
"""
