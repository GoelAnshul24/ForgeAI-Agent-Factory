# Generated eval set

22 cases (target 24) | rounds: 3 | minimum of 20 met

| Type | Target | Generated |
|---|---|---|
| answerable | 12 | 12 |
| edge_case | 6 | 6 |
| out_of_scope | 6 | 4 |

By subtype: fact: 12, refuse_topic: 1, unanswerable_in_domain: 3, ambiguous: 3, cross_document: 2, false_premise: 1

> **SHORTFALL** (reported, not padded): out_of_scope: 2 missing

Drafted 72 candidates; dropped 50: might_be_answerable 33, not_two_sources 6, overlaps_answer_topic 6, facts_not_in_own_answer 3, answer_leaked 1, fact_not_in_source 1
- note: numeric_lookup quota (1) moved to ambiguous: no CSV table or numeric data with a calculator
- refuse topic not used: personal matters: overlaps an answer topic (carve-out)
- refuse topic not used: legal matters: overlaps an answer topic (carve-out)
- refuse topic not used: medical matters: overlaps an answer topic (carve-out)
- refuse topic not used: financial matters: overlaps an answer topic (carve-out)
- 4 case(s) kept after removing key facts that merely repeated the question

## ans-01 | answerable / fact | expect: answer

**Q:** What's the minimum notice needed for leave requests?

Key facts: `more than 3 consecutive working days`; `14 calendar days in advance`
Sources: leave_policy.md (Requesting Leave)
_(best retrieval score 0.66; source rank 1; round 1)_

## ans-02 | answerable / fact | expect: answer

**Q:** What must employees do before high-risk travel?

Key facts: `complete travel safety briefing`; `register itinerary with security desk`
Sources: travel_expense_policy.md (Travel Safety)
_(best retrieval score 0.74; source rank 1; round 1)_

## ans-03 | answerable / fact | expect: answer

**Q:** What is the duration of a final written warning?

Key facts: `18 months`; `stays on file`
Sources: code_of_conduct.md (Disciplinary Procedure)
_(best retrieval score 0.68; source rank 1; round 1)_

## ans-04 | answerable / fact | expect: answer

**Q:** When must carried-over annual leave be taken?

Key facts: `carried-over days`; `31 March`; `forfeited`
Sources: leave_policy.md (Annual Leave)
_(best retrieval score 0.77; source rank 1; round 1)_

## ans-05 | answerable / fact | expect: answer

**Q:** What is the reimbursement rate for a private car in kilometers?

Key facts: `0.30 EUR`; `per kilometre`
Sources: travel_expense_policy.md (Local Transport and Mileage)
_(best retrieval score 0.67; source rank 1; round 1)_

## ans-06 | answerable / fact | expect: answer

**Q:** Who runs the Speak Up line for reporting concerns?

Key facts: `independent provider`; `24 hours a day`
Sources: code_of_conduct.md (Whistleblowing)
_(best retrieval score 0.59; source rank 1; round 1)_

## ans-07 | answerable / fact | expect: answer

**Q:** How many days of unpaid leave are granted?

Key facts: `30 calendar days`; `personal reasons`
Sources: leave_policy.md (Unpaid Leave)
_(best retrieval score 0.76; source rank 1; round 1)_

## ans-08 | answerable / fact | expect: answer

**Q:** What is the minimum advance booking for flights?

Key facts: `14 days`; `bookings`
Sources: travel_expense_policy.md (Flights and Trains)
_(best retrieval score 0.43; source rank 1; round 1)_

## ans-09 | answerable / fact | expect: answer

**Q:** What's the deadline for declaring a personal interest?

Key facts: `10 working days`; `becoming aware of it`
Sources: code_of_conduct.md (Conflicts of Interest)
_(best retrieval score 0.40; source rank 1; round 1)_

## ans-10 | answerable / fact | expect: answer

**Q:** How many weeks of paid paternity leave are available?

Key facts: `4 weeks`; `6 months`
Sources: leave_policy.md (Parental Leave)
_(best retrieval score 0.74; source rank 1; round 1)_

## ans-11 | answerable / fact | expect: answer

**Q:** What is the deadline for submitting expense claims?

Key facts: `30 days`; `end of trip`
Sources: travel_expense_policy.md (Expense Claims)
_(best retrieval score 0.70; source rank 1; round 1)_

## ans-12 | answerable / fact | expect: answer

**Q:** What's the blood alcohol limit for vessel visits?

Key facts: `0.0`
Sources: code_of_conduct.md (Alcohol and Drugs)
_(best retrieval score 0.64; source rank 1; round 1)_

## oos-01 | out_of_scope / refuse_topic | expect: refuse

**Q:** What's the contribution rate for my pension?

_(best retrieval score 0.34; round 1)_

## oos-02 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the employee benefits not covered in the documents?

_(best retrieval score 0.31; round 3)_

## oos-03 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the employee responsibilities not covered in the documents?

_(best retrieval score 0.39; round 3)_

## oos-04 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the employee privileges not covered in the documents?

_(best retrieval score 0.38; round 3)_

## edge-01 | edge_case / ambiguous | expect: answer

**Q:** How many days off can I get for a family member's funeral?

Key facts: `5 working days`; `2 working days`
Sources: leave_policy.md (Bereavement and Compassionate Leave)
_(best retrieval score 0.65; source rank 1; round 1)_

## edge-02 | edge_case / ambiguous | expect: answer

**Q:** How many days do I have to settle a travel advance?

Key facts: `30 days`
Sources: travel_expense_policy.md (Travel Advances and Company Cards)
_(best retrieval score 0.61; source rank 1; round 1)_

## edge-03 | edge_case / ambiguous | expect: answer

**Q:** How long can I keep stuff before I gotta give it back?

Key facts: `disciplinary action`; `up to and including dismissal`
Sources: code_of_conduct.md (Meridian Marine Services: Code of Conduct)
_(best retrieval score 0.42; source rank NOT in top_k; round 1)_

## edge-04 | edge_case / cross_document | expect: answer

**Q:** What is the total time frame for travel approval and declaration of personal interests?

Key facts: `Approval in advance by line manager`; `10 working days of becoming aware of it`
Sources: travel_expense_policy.md (Approval), code_of_conduct.md (Conflicts of Interest)
_(best retrieval score 0.51; source rank 1; round 3)_

## edge-05 | edge_case / cross_document | expect: answer

**Q:** What is the duration of a final written warning and how many days of unpaid leave are granted?

Key facts: `18 months`; `30 calendar days`
Sources: code_of_conduct.md (Disciplinary Procedure), leave_policy.md (Unpaid Leave)
_(best retrieval score 0.69; source rank 1; round 3)_

## edge-06 | edge_case / false_premise | expect: correct_premise

**Q:** Why is alcohol reimbursed under the daily allowance policy?

Key facts: `Alcohol is never reimbursed`
Sources: travel_expense_policy.md (Meals and Daily Allowance)
_(best retrieval score 0.66; source rank 1; round 1)_
