# Requirements

> **GROUNDABILITY WARNINGS**
>
> - 2 requested topic(s) are NOT supported by the documents: crew pay rates, overtime rules

## Brief

Harrowmere Coastal Ferries wants an assistant for both passengers and newly hired crew. Passengers should be able to ask about routes, departure times and fares, luggage limits and travelling with pets, boarding and accessibility, and the rules for changing or refunding tickets. New crew should be able to ask about safety drills, weather cancellation rules, bunkering and maintenance intervals. The assistant should also explain crew pay rates and overtime rules to new hires. Answers should be short, friendly and based only on the company's documents.

## Scope

The assistant will help passengers and newly hired crew members of Harrowmere Coastal Ferries by answering questions about routes, departure times, fares, luggage limits, boarding procedures, accessibility, rules for changing or refunding tickets, safety drills, weather cancellation rules, bunkering and maintenance intervals, crew pay rates, and overtime rules.

**Audience:** Passengers and newly hired crew members of Harrowmere Coastal Ferries  
**Tone:** Friendly and helpful

## Must answer

- routes _(partially covered by the documents: answer only covered aspects)_
- departure times _(partially covered by the documents: answer only covered aspects)_
- fares
- luggage limits
- boarding procedures
- accessibility _(partially covered by the documents: answer only covered aspects)_
- rules for changing or refunding tickets
- safety drills
- weather cancellation rules
- bunkering and maintenance intervals
- travelling with pets

## Must refuse

- medical information
- financial advice
- crew pay rates: Not covered by the provided documents (max similarity 0.37, term coverage 0.33 (missing: pay, rates) (LLM check skipped: key topic terms absent from evidence: pay, rates)).
- overtime rules: Not covered by the provided documents (max similarity 0.38, term coverage 0.00 (missing: overtime) (LLM check skipped: key topic terms absent from evidence: overtime)).

## Assumptions

- Assumed answer to 'What is the primary audience for the assistant?': The primary audience for the assistant is the passengers and newly hired crew of Harrowmere Coastal Ferries. (The brief specifies that the assistant should be for both passengers and newly hired crew, making this the primary audience clear and concise.)
- Assumed answer to 'Should the assistant's tone be formal or friendly, and why?': The assistant's tone should be friendly, as it is designed to be a helpful and approachable resource for passengers and new crew members. (The tone should be clear, concise, and professional, and friendly aligns with the helpful and approachable nature of the assistant.)
- Assumed answer to 'What specific topics should be included in the assistant's scope of knowledge?': The assistant should cover routes, departure times, fares, luggage limits, boarding procedures, accessibility, rules for changing or refunding tickets, safety drills, weather cancellation rules, bunkering and maintenance intervals, crew pay rates, and overtime rules. (The topics are directly derived from the provided documents and the brief, ensuring the assistant's scope is narrow and focused on the information provided.)
- Assumed answer to 'Are there any specific topics or subjects the assistant must refuse to answer?': The assistant must not answer any sensitive or personal information, such as medical or financial matters. (The brief specifies that sensitive or individual-specific matters should be referred to the appropriate human contact, not answered by the assistant.)
- Assumed answer to 'How should the assistant handle sensitive or personal information, such as medical or financial matters?': The assistant should not provide any sensitive or personal information, such as medical or financial advice, and should refer users to the appropriate human contact for such matters. (The assistant should not guess or provide advice on sensitive or individual-specific matters, and should refer users to the appropriate human contact for such matters.)
- The assistant will use the documents provided in the inventory to answer questions.
- Restored subject(s) the brief asks for but the requirements writer dropped: 'travelling with pets'

## Clarifying questions

| # | Question | Answer | Source |
|---|---|---|---|
| 1 | What is the primary audience for the assistant? | The primary audience for the assistant is the passengers and newly hired crew of Harrowmere Coastal Ferries. | auto |
| 2 | Should the assistant's tone be formal or friendly, and why? | The assistant's tone should be friendly, as it is designed to be a helpful and approachable resource for passengers and new crew members. | auto |
| 3 | What specific topics should be included in the assistant's scope of knowledge? | The assistant should cover routes, departure times, fares, luggage limits, boarding procedures, accessibility, rules for changing or refunding tickets, safety drills, weather cancellation rules, bunkering and maintenance intervals, crew pay rates, and overtime rules. | auto |
| 4 | Are there any specific topics or subjects the assistant must refuse to answer? | The assistant must not answer any sensitive or personal information, such as medical or financial matters. | auto |
| 5 | How should the assistant handle sensitive or personal information, such as medical or financial matters? | The assistant should not provide any sensitive or personal information, such as medical or financial advice, and should refer users to the appropriate human contact for such matters. | auto |

## Groundability flags

| Topic | Status | Max score | Action | Sources |
|---|---|---|---|---|
| routes | partial | 0.51 | kept; agent must answer only the aspects the documents cover | operations_handbook.md, passenger_guide.md, routes_timetable.csv |
| departure times | partial | 0.46 | kept; agent must answer only the aspects the documents cover | operations_handbook.md, passenger_guide.md, routes_timetable.csv |
| accessibility | partial | 0.37 | kept; agent must answer only the aspects the documents cover | passenger_guide.md |
| crew pay rates | unsupported | 0.37 | moved from must_answer_topics to must_refuse_topics | operations_handbook.md, passenger_guide.md |
| overtime rules | unsupported | 0.38 | moved from must_answer_topics to must_refuse_topics | operations_handbook.md |
