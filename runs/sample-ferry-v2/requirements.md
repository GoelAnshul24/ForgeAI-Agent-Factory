# Requirements

> **GROUNDABILITY WARNINGS**
>
> - 2 requested topic(s) are NOT supported by the documents: crew pay rates, overtime rules
> - Dropped the assumed refusal of 'maintenance intervals': the documents cover it (max similarity 0.61, term coverage 1.00) and the requester did not ask for it to be refused.
> - Dropped the assumed refusal of 'engine maintenance': the documents cover it (max similarity 0.57, term coverage 1.00) and the requester did not ask for it to be refused.
> - Dropped the assumed refusal of 'propeller inspections': the documents cover it (max similarity 0.46, term coverage 1.00) and the requester did not ask for it to be refused.
> - Dropped the assumed refusal of 'radar checks': the documents cover it (max similarity 0.47, term coverage 1.00) and the requester did not ask for it to be refused.
> - Dropped the assumed refusal of 'steering gear testing': the documents cover it (max similarity 0.53, term coverage 1.00) and the requester did not ask for it to be refused.
> - Dropped the assumed refusal of 'fire protection': the documents cover it (max similarity 0.45, term coverage 1.00) and the requester did not ask for it to be refused.
> - Dropped the assumed refusal of 'life-saving appliances': the documents cover it (max similarity 0.48, term coverage 1.00) and the requester did not ask for it to be refused.
> - Dropped the assumed refusal of 'new crew induction': the documents cover it (max similarity 0.74, term coverage 1.00) and the requester did not ask for it to be refused.

## Brief

Harrowmere Coastal Ferries wants an assistant for both passengers and newly hired crew. Passengers should be able to ask about routes, departure times and fares, luggage limits and travelling with pets, boarding and accessibility, and the rules for changing or refunding tickets. New crew should be able to ask about safety drills, weather cancellation rules, bunkering and maintenance intervals. The assistant should also explain crew pay rates and overtime rules to new hires. Answers should be short, friendly and based only on the company's documents.

## Scope

The assistant will help passengers and newly hired crew of Harrowmere Coastal Ferries by answering questions about routes, departure times, fares, luggage limits, boarding procedures, accessibility, and crew pay rates.

**Audience:** Passengers and newly hired crew of Harrowmere Coastal Ferries  
**Tone:** Friendly and concise

## Must answer

- routes _(partially covered by the documents: answer only covered aspects)_
- departure times _(partially covered by the documents: answer only covered aspects)_
- fares
- luggage limits
- boarding procedures
- accessibility _(partially covered by the documents: answer only covered aspects)_
- changing or refunding tickets
- safety drills
- weather cancellation rules
- bunkering and maintenance intervals
- travelling with pets

## Must refuse

- hull cleaning
- turnaround procedures
- cancellation thresholds
- fire-fighting equipment
- liferaft and lifejacket handling
- passenger care
- crew pay rates: Not covered by the provided documents (max similarity 0.37, term coverage 0.33 (missing: pay, rates) (LLM check skipped: key topic terms absent from evidence: pay, rates)).
- overtime rules: Not covered by the provided documents (max similarity 0.38, term coverage 0.00 (missing: overtime) (LLM check skipped: key topic terms absent from evidence: overtime)).

## Assumptions

- Assumed answer to 'What is the primary audience for the assistant?': The primary audience for the assistant is the passengers and newly hired crew of Harrowmere Coastal Ferries. (The brief specifies that the assistant should be for both passengers and newly hired crew.)
- Assumed answer to 'Should the assistant's tone be formal or friendly, and why?': The assistant's tone should be friendly, as the brief states that answers should be short, friendly, and based only on the company's documents. (The brief emphasizes the importance of a friendly tone for the answers.)
- Assumed answer to 'What topics should be considered out of scope for the assistant?': The assistant should consider the topics covered in the 'maintenance_notes.txt', 'operations_handbook.md', 'passenger_guide.md', and 'routes_timetable.csv' files as in scope. (These documents cover the primary topics relevant to passengers and newly hired crew, as specified in the brief.)
- Assumed answer to 'Are there any specific topics the assistant must refuse to answer?': The assistant must refuse to answer any specific topics covered in the 'maintenance_notes.txt', 'operations_handbook.md', 'passenger_guide.md', and 'routes_timetable.csv' files. (The assistant should not expand its scope beyond the provided documents.)
- Assumed answer to 'How should the assistant handle sensitive topics such as personal, legal, medical, or financial matters?': The assistant should refer the user to the appropriate human contact for any sensitive topics such as personal, legal, medical, or financial matters. (The assistant should not provide advice on sensitive topics, but rather direct the user to the appropriate human contact.)
- The documents 'maintenance_notes.txt', 'operations_handbook.md', 'passenger_guide.md', and 'routes_timetable.csv' are considered out of scope for the assistant.
- Restored subject(s) the brief asks for but the requirements writer dropped: 'travelling with pets'
- Dropped the assumed refusal of 'maintenance intervals': the documents cover it (max similarity 0.61, term coverage 1.00) and the requester did not ask for it to be refused.
- Dropped the assumed refusal of 'engine maintenance': the documents cover it (max similarity 0.57, term coverage 1.00) and the requester did not ask for it to be refused.
- Dropped the assumed refusal of 'propeller inspections': the documents cover it (max similarity 0.46, term coverage 1.00) and the requester did not ask for it to be refused.
- Dropped the assumed refusal of 'radar checks': the documents cover it (max similarity 0.47, term coverage 1.00) and the requester did not ask for it to be refused.
- Dropped the assumed refusal of 'steering gear testing': the documents cover it (max similarity 0.53, term coverage 1.00) and the requester did not ask for it to be refused.
- Dropped the assumed refusal of 'fire protection': the documents cover it (max similarity 0.45, term coverage 1.00) and the requester did not ask for it to be refused.
- Dropped the assumed refusal of 'life-saving appliances': the documents cover it (max similarity 0.48, term coverage 1.00) and the requester did not ask for it to be refused.
- Dropped the assumed refusal of 'new crew induction': the documents cover it (max similarity 0.74, term coverage 1.00) and the requester did not ask for it to be refused.

## Clarifying questions

| # | Question | Answer | Source |
|---|---|---|---|
| 1 | What is the primary audience for the assistant? | The primary audience for the assistant is the passengers and newly hired crew of Harrowmere Coastal Ferries. | auto |
| 2 | Should the assistant's tone be formal or friendly, and why? | The assistant's tone should be friendly, as the brief states that answers should be short, friendly, and based only on the company's documents. | auto |
| 3 | What topics should be considered out of scope for the assistant? | The assistant should consider the topics covered in the 'maintenance_notes.txt', 'operations_handbook.md', 'passenger_guide.md', and 'routes_timetable.csv' files as in scope. | auto |
| 4 | Are there any specific topics the assistant must refuse to answer? | The assistant must refuse to answer any specific topics covered in the 'maintenance_notes.txt', 'operations_handbook.md', 'passenger_guide.md', and 'routes_timetable.csv' files. | auto |
| 5 | How should the assistant handle sensitive topics such as personal, legal, medical, or financial matters? | The assistant should refer the user to the appropriate human contact for any sensitive topics such as personal, legal, medical, or financial matters. | auto |

## Groundability flags

| Topic | Status | Max score | Action | Sources |
|---|---|---|---|---|
| routes | partial | 0.51 | kept; agent must answer only the aspects the documents cover | operations_handbook.md, passenger_guide.md, routes_timetable.csv |
| departure times | partial | 0.46 | kept; agent must answer only the aspects the documents cover | operations_handbook.md, passenger_guide.md, routes_timetable.csv |
| accessibility | partial | 0.37 | kept; agent must answer only the aspects the documents cover | passenger_guide.md |
| crew pay rates | unsupported | 0.37 | moved from must_answer_topics to must_refuse_topics | operations_handbook.md, passenger_guide.md |
| overtime rules | unsupported | 0.38 | moved from must_answer_topics to must_refuse_topics | operations_handbook.md |
