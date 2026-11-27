# Requirements

> **GROUNDABILITY WARNINGS**
>
> - 3 requested topic(s) are NOT supported by the documents: social media, purchase orders, pension contributions

## Brief

Meridian Marine Services wants an assistant that answers HR policy questions for its shore staff. Staff should be able to ask about annual leave and carry-over, sick leave and sick pay, parental and bereavement leave, the code of conduct (gifts and hospitality, conflicts of interest, harassment reporting and disciplinary steps), and business travel and expense claims. Staff also often ask about pension contributions and the annual salary review timetable. Answers should be clear, friendly and based only on the company's HR documents.

## Scope

Meridian Marine Services' assistant will answer HR policy questions for its shore-based employees, covering topics such as leave, the code of conduct, and business travel and expense claims.

**Audience:** Shore-based employees of Meridian Marine Services  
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
- whistleblowing
- confidentiality _(partially covered by the documents: answer only covered aspects)_
- contracts _(partially covered by the documents: answer only covered aspects)_
- vessel positions _(partially covered by the documents: answer only covered aspects)_
- harassment reporting and disciplinary steps
- business travel and expense claims

## Must refuse

- sensitive cases
- personal matters
- social media: Not covered by the provided documents (max similarity 0.26, term coverage 1.00 (LLM check skipped: retrieval evidence below threshold)).
- purchase orders: Not covered by the provided documents (max similarity 0.32, term coverage 0.00 (missing: purchase, orders) (LLM check skipped: key topic terms absent from evidence: purchase, orders)).
- pension contributions: Not covered by the provided documents (max similarity 0.25, term coverage 0.50 (missing: contributions) (LLM check skipped: retrieval evidence below threshold)).

## Assumptions

- Assumed answer to 'Who will primarily use this assistant?': The shore-based employees of Meridian Marine Services. (The primary users are the shore staff who will be using the assistant to answer their HR policy questions.)
- Assumed answer to 'Should the assistant's tone be formal or friendly, and why?': Friendly, to ensure the interaction is clear and approachable. (A friendly tone will make the assistant more accessible and user-friendly for the shore staff.)
- Assumed answer to 'What aspects of the code of conduct should be included in the assistant's responses?': Conflicts of Interest, Whistleblowing, Confidentiality and Social Media, Purchase Orders, Contracts, Vessel Positions, and Data Protection. (These are the main topics covered in the code of conduct document, which should be included to provide comprehensive and accurate information.)
- Assumed answer to 'What should the assistant refuse to answer regarding sensitive cases?': Refuse to answer sensitive cases and refer the user to the appropriate human contact. (Sensitive cases should not be answered by the assistant to avoid potential legal or privacy issues.)
- Assumed answer to 'How should the assistant handle questions about personal matters, such as parental leave?': State that the assistant does not have information on personal matters and refer the user to the appropriate human contact. (Personal matters such as parental leave should be handled by referring the user to the appropriate human contact to maintain privacy and confidentiality.)
- The assistant will not have information on personal matters and will refer users to the appropriate human contact.
- The assistant will not handle sensitive cases and will refer users to the appropriate human contact.
- Restored subject(s) the brief asks for but the requirements writer dropped: 'harassment reporting and disciplinary steps', 'business travel and expense claims', 'pension contributions'

## Clarifying questions

| # | Question | Answer | Source |
|---|---|---|---|
| 1 | Who will primarily use this assistant? | The shore-based employees of Meridian Marine Services. | auto |
| 2 | Should the assistant's tone be formal or friendly, and why? | Friendly, to ensure the interaction is clear and approachable. | auto |
| 3 | What aspects of the code of conduct should be included in the assistant's responses? | Conflicts of Interest, Whistleblowing, Confidentiality and Social Media, Purchase Orders, Contracts, Vessel Positions, and Data Protection. | auto |
| 4 | What should the assistant refuse to answer regarding sensitive cases? | Refuse to answer sensitive cases and refer the user to the appropriate human contact. | auto |
| 5 | How should the assistant handle questions about personal matters, such as parental leave? | State that the assistant does not have information on personal matters and refer the user to the appropriate human contact. | auto |

## Groundability flags

| Topic | Status | Max score | Action | Sources |
|---|---|---|---|---|
| carry-over leave | partial | 0.39 | kept; agent must answer only the aspects the documents cover | leave_policy.md |
| confidentiality | partial | 0.38 | kept; agent must answer only the aspects the documents cover | code_of_conduct.md |
| social media | unsupported | 0.26 | moved from must_answer_topics to must_refuse_topics | - |
| purchase orders | unsupported | 0.32 | moved from must_answer_topics to must_refuse_topics | code_of_conduct.md, travel_expense_policy.md |
| contracts | partial | 0.33 | kept; agent must answer only the aspects the documents cover | code_of_conduct.md |
| vessel positions | partial | 0.30 | kept; agent must answer only the aspects the documents cover | code_of_conduct.md |
| pension contributions | unsupported | 0.25 | moved from must_answer_topics to must_refuse_topics | - |
