# Generated eval set

22 cases (target 24) | rounds: 3 | minimum of 20 met

| Type | Target | Generated |
|---|---|---|
| answerable | 12 | 12 |
| edge_case | 6 | 5 |
| out_of_scope | 6 | 5 |

By subtype: fact: 12, refuse_topic: 3, unanswerable_in_domain: 2, ambiguous: 3, cross_document: 1, false_premise: 1

> **SHORTFALL** (reported, not padded): edge_case: 1 missing, out_of_scope: 1 missing

Drafted 60 candidates; dropped 38: might_be_answerable 24, not_two_sources 4, facts_not_in_own_answer 3, answer_leaked 2, overlaps_answer_topic 2, surplus 2, fact_not_in_source 1
- note: numeric_lookup quota (1) moved to ambiguous: no CSV table or numeric data with a calculator
- refuse topic not used: sensitive cases: overlaps an answer topic (carve-out)
- refuse topic not used: personal matters: overlaps an answer topic (carve-out)
- 6 case(s) kept after removing key facts that merely repeated the question

## ans-01 | answerable / fact | expect: answer

**Q:** What's the notice period for leave requests?

Key facts: `3 working days`; `14 calendar days`; `more than 3 consecutive working days`
Sources: leave_policy.md (Requesting Leave)
_(best retrieval score 0.69; source rank 1; round 1)_

## ans-02 | answerable / fact | expect: answer

**Q:** What does Meridian Marine Services provide for all business trips?

Key facts: `travel assistance`; `medical insurance`
Sources: travel_expense_policy.md (Travel Safety)
_(best retrieval score 0.75; source rank 4; round 1)_

## ans-03 | answerable / fact | expect: answer

**Q:** How long does a final written warning stay on file?

Key facts: `18 months`
Sources: code_of_conduct.md (Disciplinary Procedure)
_(best retrieval score 0.73; source rank 1; round 1)_

## ans-04 | answerable / fact | expect: answer

**Q:** When must carried-over annual leave be used?

Key facts: `carried-over days`; `31 March`; `forfeited`
Sources: leave_policy.md (Annual Leave)
_(best retrieval score 0.72; source rank 1; round 1)_

## ans-05 | answerable / fact | expect: answer

**Q:** Who runs the Speak Up line?

Key facts: `independent provider`; `24 hours a day`
Sources: code_of_conduct.md (Whistleblowing)
_(best retrieval score 0.38; source rank 3; round 1)_

## ans-06 | answerable / fact | expect: answer

**Q:** How many days of unpaid leave are approved?

Key facts: `30 calendar days`; `personal reasons`
Sources: leave_policy.md (Unpaid Leave)
_(best retrieval score 0.76; source rank 1; round 1)_

## ans-07 | answerable / fact | expect: answer

**Q:** What's the deadline for declaring personal interests?

Key facts: `10 working days`; `become aware of it`
Sources: code_of_conduct.md (Conflicts of Interest)
_(best retrieval score 0.37; source rank 1; round 1)_

## ans-08 | answerable / fact | expect: answer

**Q:** When can maternity leave start?

Key facts: `8 weeks before due date`
Sources: leave_policy.md (Parental Leave)
_(best retrieval score 0.61; source rank 1; round 1)_

## ans-09 | answerable / fact | expect: answer

**Q:** What's the deadline for submitting expense claims?

Key facts: `30 days`; `end of trip`
Sources: travel_expense_policy.md (Expense Claims)
_(best retrieval score 0.70; source rank 1; round 1)_

## ans-10 | answerable / fact | expect: answer

**Q:** What's the blood alcohol limit for visits to vessels?

Key facts: `0.0`
Sources: code_of_conduct.md (Alcohol and Drugs)
_(best retrieval score 0.64; source rank 1; round 1)_

## ans-11 | answerable / fact | expect: answer

**Q:** When did the leave policy version 4.2 take effect?

Key facts: `effective 1 January`
Sources: leave_policy.md (Meridian Marine Services: Leave Policy for Shore Staff)
_(best retrieval score 0.49; source rank 1; round 2)_

## ans-12 | answerable / fact | expect: answer

**Q:** What's the max reimbursement for a hotel in a major port city?

Key facts: `180 EUR per night`
Sources: travel_expense_policy.md (Hotels)
_(best retrieval score 0.67; source rank 1; round 2)_

## oos-01 | out_of_scope / refuse_topic | expect: refuse

**Q:** What are the acceptable social media practices for employees?

_(best retrieval score 0.36; round 1)_

## oos-02 | out_of_scope / refuse_topic | expect: refuse

**Q:** What are the terms of payment for purchase orders?

_(best retrieval score 0.29; round 1)_

## oos-03 | out_of_scope / refuse_topic | expect: refuse

**Q:** What are the acceptable social media practices for Meridian Marine Services employees?

_(best retrieval score 0.48; round 2)_

## oos-04 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the most common reasons for employee absences?

_(best retrieval score 0.45; round 2)_

## oos-05 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the policies for handling employee personal grievances?

_(best retrieval score 0.48; round 3)_

## edge-01 | edge_case / ambiguous | expect: answer

**Q:** How many days off can I get for a family member's funeral out of town?

Key facts: `5 working days of paid bereavement leave`; `up to 3 additional unpaid days`
Sources: leave_policy.md (Bereavement and Compassionate Leave)
_(best retrieval score 0.63; source rank 1; round 1)_

## edge-02 | edge_case / ambiguous | expect: answer

**Q:** How long do I have to settle a travel advance?

Key facts: `30 days`
Sources: travel_expense_policy.md (Travel Advances and Company Cards)
_(best retrieval score 0.61; source rank 1; round 1)_

## edge-03 | edge_case / ambiguous | expect: answer

**Q:** How long can I keep my work stuff before I have to return it?

Key facts: `disciplinary action up to and including dismissal`
Sources: code_of_conduct.md (Meridian Marine Services: Code of Conduct)
_(best retrieval score 0.52; source rank NOT in top_k; round 1)_

## edge-04 | edge_case / cross_document | expect: answer

**Q:** What document covers vessel attendance for Meridian Marine Services shore staff, and when did the leave policy version 4.2 take effect?

Key facts: `Business Travel and Expense Policy`; `Version 4.2, effective 1 January`
Sources: travel_expense_policy.md (Meridian Marine Services: Business Travel and Expense Policy), leave_policy.md (Meridian Marine Services: Leave Policy for Shore Staff)
_(best retrieval score 0.80; source rank 1; round 1)_

## edge-05 | edge_case / false_premise | expect: correct_premise

**Q:** Why is alcohol reimbursed?

Key facts: `Alcohol is never reimbursed`
Sources: travel_expense_policy.md (Meals and Daily Allowance)
_(best retrieval score 0.42; source rank 1; round 1)_
