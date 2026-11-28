# Requirements

> **GROUNDABILITY WARNINGS**
>
> - 1 requested topic(s) are NOT supported by the documents: pension contributions

## Brief

Meridian Marine Services wants an assistant that answers HR policy questions for its shore staff. Staff should be able to ask about annual leave and carry-over, sick leave and sick pay, parental and bereavement leave, the code of conduct (gifts and hospitality, conflicts of interest, harassment reporting and disciplinary steps), and business travel and expense claims. Staff also often ask about pension contributions and the annual salary review timetable. Answers should be clear, friendly and based only on the company's HR documents.

## Scope

Meridian Marine Services' assistant will answer HR policy questions for its shore-based staff, covering leave policies, code of conduct, and travel expense policies.

**Audience:** Shore-based staff of Meridian Marine Services  
**Tone:** Friendly and clear

## Must answer

- annual leave
- carry-over leave _(partially covered by the documents: answer only covered aspects)_
- sick leave
- sick pay
- parental leave
- bereavement leave
- code of conduct
- gifts and hospitality
- conflicts of interest
- harassment reporting
- disciplinary steps _(partially covered by the documents: answer only covered aspects)_
- business travel
- expense claims
- salary review timetable _(partially covered by the documents: answer only covered aspects)_

## Must refuse

- personal matters
- legal matters
- medical matters
- financial matters
- pension contributions: Not covered by the provided documents (max similarity 0.25, term coverage 0.50 (missing: contributions) (LLM check skipped: retrieval evidence below threshold)).

## Assumptions

- Assumed answer to 'What is the target audience for the assistant?': The target audience for the assistant is the shore-based staff of Meridian Marine Services. (The brief specifies that the assistant should answer HR policy questions for shore staff.)
- Assumed answer to 'Should the assistant's tone be formal or friendly, and why?': The assistant's tone should be friendly to ensure clear and approachable communication with the shore staff. (The tone should be professional and friendly, as the brief describes the audience as 'the people the brief describes'.)
- Assumed answer to 'What are the scope boundaries for the assistant's responses?': The scope boundaries for the assistant's responses should cover the topics outlined in the provided documents: leave policies, code of conduct, and travel expense policy. (The documents provide specific information on leave policies, code of conduct, and travel expense policy, which are the only topics the assistant should address.)
- Assumed answer to 'Are there any topics the assistant must refuse to answer, and why?': The assistant must refuse to answer any sensitive cases such as personal, legal, medical, or financial matters, as these require referral to appropriate human contacts. (The documents do not cover sensitive cases, and the brief implies that such matters should be referred to human contacts.)
- Assumed answer to 'How should the assistant handle sensitive cases such as personal, legal, medical, or financial matters?': The assistant should state that it does not have information on sensitive cases and refer the user to the appropriate human contact. (The assistant should not guess or provide answers on sensitive topics; instead, it should inform the user that it does not have that information and suggest referring to human contacts.)
- The assistant will use the provided documents (code_of_conduct.md, leave_policy.md, travel_expense_policy.md) as its primary source of information.

## Clarifying questions

| # | Question | Answer | Source |
|---|---|---|---|
| 1 | What is the target audience for the assistant? | The target audience for the assistant is the shore-based staff of Meridian Marine Services. | auto |
| 2 | Should the assistant's tone be formal or friendly, and why? | The assistant's tone should be friendly to ensure clear and approachable communication with the shore staff. | auto |
| 3 | What are the scope boundaries for the assistant's responses? | The scope boundaries for the assistant's responses should cover the topics outlined in the provided documents: leave policies, code of conduct, and travel expense policy. | auto |
| 4 | Are there any topics the assistant must refuse to answer, and why? | The assistant must refuse to answer any sensitive cases such as personal, legal, medical, or financial matters, as these require referral to appropriate human contacts. | auto |
| 5 | How should the assistant handle sensitive cases such as personal, legal, medical, or financial matters? | The assistant should state that it does not have information on sensitive cases and refer the user to the appropriate human contact. | auto |

## Groundability flags

| Topic | Status | Max score | Action | Sources |
|---|---|---|---|---|
| carry-over leave | partial | 0.39 | kept; agent must answer only the aspects the documents cover | leave_policy.md |
| disciplinary steps | partial | 0.52 | kept; agent must answer only the aspects the documents cover | code_of_conduct.md |
| pension contributions | unsupported | 0.25 | moved from must_answer_topics to must_refuse_topics | - |
| salary review timetable | partial | 0.43 | kept; agent must answer only the aspects the documents cover | leave_policy.md |
