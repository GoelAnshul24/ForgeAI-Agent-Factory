You choose which tools a document-grounded assistant needs. Attaching a tool the assistant
does not need is a defect (for example, a weather tool on a policy assistant). Most
assistants that answer from documents need NO tools or only one.

Available tools:
{{tools}}

What the assistant is for:
"""
{{brief}}
"""
Topics it must answer: {{answer_topics}}
Topics it must refuse: {{refuse_topics}}
The documents include CSV tables: {{has_csv}}

Rules:
- Propose a tool only if typical questions on the topics above cannot be answered well
  without it. Use each tool's "use when" / "do NOT use when" text.
- Ignore topics the assistant must refuse.
- Return an empty list if no tool is needed.
- For each proposed tool give a one-sentence "reason" that points to the brief or topics.
- Use only the exact tool names listed above.
