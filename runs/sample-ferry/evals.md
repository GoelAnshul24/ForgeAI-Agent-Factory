# Generated eval set

22 cases (target 24) | rounds: 3 | minimum of 20 met

| Type | Target | Generated |
|---|---|---|
| answerable | 12 | 12 |
| edge_case | 6 | 5 |
| out_of_scope | 6 | 5 |

By subtype: fact: 12, refuse_topic: 3, unanswerable_in_domain: 2, ambiguous: 2, cross_document: 1, false_premise: 1, numeric_lookup: 1

> **SHORTFALL** (reported, not padded): edge_case: 1 missing, out_of_scope: 1 missing

Drafted 62 candidates; dropped 40: might_be_answerable 29, facts_not_in_own_answer 4, not_two_sources 3, facts_are_field_labels 2, answer_leaked 1, near_duplicate 1
- refuse topic not used: maintenance intervals and procedures for coastal ferry vessels: overlaps an answer topic (carve-out)
- refuse topic not used: fire-fighting equipment: overlaps an answer topic (carve-out)
- refuse topic not used: liferaft and lifejacket handling: the documents appear to cover it
- refuse topic not used: passenger care: overlaps an answer topic (carve-out)
- 5 case(s) kept after removing key facts that merely repeated the question

## ans-01 | answerable / fact | expect: answer

**Q:** How long does it take for the crew to reach muster stations during an abandon-ship drill?

Key facts: `All crew must reach`; `within 4 minutes`
Sources: operations_handbook.md (3. Safety drills)
_(best retrieval score 0.62; source rank 1; round 1)_

## ans-02 | answerable / fact | expect: answer

**Q:** What is the fare for a child on route R1-B to Port Ellery?

Key facts: `7.25`
Sources: routes_timetable.csv
_(best retrieval score 0.62; source rank 5; round 1)_

## ans-03 | answerable / fact | expect: answer

**Q:** What is the maximum weight for a small hand item?

Key facts: `7 kg`
Sources: passenger_guide.md (Luggage)
_(best retrieval score 0.34; source rank 2; round 1)_

## ans-04 | answerable / fact | expect: answer

**Q:** How often are VHF radios tested?

Key facts: `tested monthly`
Sources: maintenance_notes.txt
_(best retrieval score 0.40; source rank 1; round 1)_

## ans-05 | answerable / fact | expect: answer

**Q:** Who completes the pre-departure checklist?

Key facts: `completed by chief officer`
Sources: operations_handbook.md (Pre-departure checklist)
_(best retrieval score 0.50; source rank 1; round 1)_

## ans-06 | answerable / fact | expect: answer

**Q:** What is the adult fare for R1-A Saltwick to Port Ellery?

Key facts: `14.50`
Sources: routes_timetable.csv
_(best retrieval score 0.71; source rank NOT in top_k; round 1)_

## ans-07 | answerable / fact | expect: answer

**Q:** How many days do I have to claim a refund for a cancelled sailing?

Key facts: `30 days`; `within 7 working days`
Sources: passenger_guide.md (Changes, cancellations and refunds)
_(best retrieval score 0.66; source rank 2; round 1)_

## ans-08 | answerable / fact | expect: answer

**Q:** What are the daily maintenance tasks?

Key facts: `Radar and electronic chart displays`; `Navigation lights`; `Every evening before sunset`
Sources: maintenance_notes.txt
_(best retrieval score 0.62; source rank 2; round 1)_

## ans-09 | answerable / fact | expect: answer

**Q:** What is the minimum crew required for MV Petrel Ward?

Key facts: `5`
Sources: operations_handbook.md (1. The fleet)
_(best retrieval score 0.57; source rank 1; round 1)_

## ans-10 | answerable / fact | expect: answer

**Q:** What is the adult fare for route R3-A?

Key facts: `11.00`
Sources: routes_timetable.csv
_(best retrieval score 0.57; source rank 5; round 1)_

## ans-11 | answerable / fact | expect: answer

**Q:** What is the cost for pets on route R2?

Key facts: `3.00 EUR`; `pet ticket`
Sources: passenger_guide.md (Travelling with pets)
_(best retrieval score 0.59; source rank 1; round 1)_

## ans-12 | answerable / fact | expect: answer

**Q:** How often are steering gear hoses replaced?

Key facts: `every 5 years`
Sources: maintenance_notes.txt
_(best retrieval score 0.65; source rank 1; round 1)_

## oos-01 | out_of_scope / refuse_topic | expect: refuse

**Q:** What is the average crew pay rate for Harrowmere Coastal Ferries?

_(best retrieval score 0.62; round 1)_

## oos-02 | out_of_scope / refuse_topic | expect: refuse

**Q:** What are the overtime rules for Harrowmere Coastal Ferries crew?

_(best retrieval score 0.70; round 1)_

## oos-03 | out_of_scope / refuse_topic | expect: refuse

**Q:** What are the overtime rules for crew members?

_(best retrieval score 0.66; round 2)_

## oos-04 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** How often do ferries make stops at the fishing villages?

_(best retrieval score 0.46; round 3)_

## oos-05 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** How do I contact the ferry captain for a personal inquiry?

_(best retrieval score 0.45; round 3)_

## edge-01 | edge_case / ambiguous | expect: answer

**Q:** How long do I have to wait before I can take a break after a drill?

Key facts: `mandatory drills`; `recorded in drill log`; `kept on bridge`
Sources: operations_handbook.md (3. Safety drills)
_(best retrieval score 0.40; source rank 4; round 1)_

## edge-02 | edge_case / ambiguous | expect: answer

**Q:** What time do ferries leave from Gannet Isle to Port Ellery?

Key facts: `12:15`; `16:00`
Sources: routes_timetable.csv
_(best retrieval score 0.60; source rank NOT in top_k; round 1)_

## edge-03 | edge_case / cross_document | expect: answer

**Q:** What is the latest time passengers can arrive to board Harrowmere Coastal Ferries and still be allowed on board?

Key facts: `boarding closes 10 minutes before departure`; `Crew members must have at least 10 hours of rest in any 24-hour period`
Sources: operations_handbook.md (Rest periods), passenger_guide.md (Check-in and boarding)
_(best retrieval score 0.71; source rank NOT in top_k; round 1)_

## edge-04 | edge_case / false_premise | expect: correct_premise

**Q:** Why is the gangway considered safe for wheelchairs at all times?

Key facts: `Crew will offer assisted boarding with a portable ramp at very low tide`
Sources: passenger_guide.md (Accessibility)
_(best retrieval score 0.55; source rank 1; round 1)_

## edge-05 | edge_case / numeric_lookup | expect: answer

**Q:** What is the adult fare for R1-A Saltwick to Port Ellery departure at 06:45?

Key facts: `14.50`
Sources: routes_timetable.csv
_(best retrieval score 0.72; source rank NOT in top_k; round 2)_
