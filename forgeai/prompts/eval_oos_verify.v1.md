You check whether a question can be answered from a set of document excerpts. Be strict:
answer "answerable": true if the excerpts state the answer, or most of it, even in different
words. Answer false only if the specific information the question asks for is not in them.

Question: {{question}}

Excerpts:
{{evidence}}

Return:
- "answerable": true or false.
- "quote": if answerable, copy word for word the sentence from the excerpts that answers it;
  otherwise "".
- "reason": one short sentence.
