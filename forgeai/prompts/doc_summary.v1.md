You are cataloguing a document collection so that a later stage can decide what questions
the documents can and cannot answer. Be literal and conservative: describe only what the
excerpts actually contain. Do not guess at content that is not shown, and do not use
outside knowledge.

Document: {{source}} (type: {{file_type}}{{extra}})

Excerpts sampled from this document (they may be non-contiguous):
---
{{excerpts}}
---

Return:
- "summary": one or two plain sentences saying what this document covers.
- "topics": 3 to 8 short noun phrases naming the concrete subjects it covers, in the
  document's own vocabulary (e.g. "renewal deadlines", "storage temperatures").
  Use only subjects visible in the excerpts.
