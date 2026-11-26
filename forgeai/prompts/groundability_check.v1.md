You check whether a document collection gives an assistant real facts about a topic, so
that it can answer from the documents instead of inventing answers.

Assistant scope: {{scope}}
Topic to check: "{{topic}}"

These excerpts were retrieved from the documents for this topic. They are the ONLY
information the assistant will have.

{{evidence}}

Steps:
1. "quote": copy, word for word, the ONE sentence (or table line) from the excerpts that
   gives the most concrete fact about "{{topic}}". Use "" if no sentence is about this topic.
2. "example_question": a question a user might ask about "{{topic}}" that this quote
   answers. Use "" if there is no quote.
3. "verdict":
   - "supported": the excerpts state concrete facts about the topic itself (rules, values,
     steps, schedules, descriptions). Documents rarely cover every aspect of a topic; do
     NOT demand completeness.
   - "partial": the topic is broad and the excerpts cover only a small, specific piece of
     it, so most questions about it would not be answered.
   - "unsupported": no sentence is about this topic. Excerpts about a different subject,
     or that merely share a word with the topic, are NOT support.
4. "reason": one sentence naming what is present or missing.

Excerpts from CSV tables (a "Table ... Columns: ..." line or "column: value" rows) show only
part of a table the assistant can query in full: if the table's columns hold the information
the topic needs, that is support.

Use only the excerpts, not outside knowledge.
