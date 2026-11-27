An assistant answered a question wrongly or incompletely. Decide the MAIN cause.

Question: {{question}}

Facts a correct answer needed:
{{facts}}

Passages the assistant was given (its only information):
"""
{{context}}
"""

Assistant's answer:
"""
{{answer}}
"""

Choose "category":
- "retrieval_miss": the passages do not contain most of the needed facts, so the assistant
  could not have answered correctly.
- "prompt_defect": the passages contain the needed facts, but the assistant ignored, misread or
  only partly used them.
Give a one-sentence "reason".
