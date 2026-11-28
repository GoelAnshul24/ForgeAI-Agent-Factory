# Generated eval set

21 cases (target 24) | rounds: 3 | minimum of 20 met

| Type | Target | Generated |
|---|---|---|
| answerable | 12 | 12 |
| edge_case | 6 | 3 |
| out_of_scope | 6 | 6 |

By subtype: fact: 12, unanswerable_in_domain: 6, ambiguous: 1, false_premise: 1, numeric_lookup: 1

> **SHORTFALL** (reported, not padded): edge_case: 3 missing

Drafted 53 candidates; dropped 32: surplus 11, trivially_bad 6, facts_are_field_labels 5, not_two_sources 3, fact_not_in_source 3, answer_leaked 2, facts_not_in_own_answer 1, near_duplicate 1
- note: no must-refuse topics: all out-of-scope cases are in-domain unanswerable
- 9 case(s) kept after removing key facts that merely repeated the question

## ans-01 | answerable / fact | expect: answer

**Q:** What is the lead time for SAF-3780?

Key facts: `5`
Sources: parts_catalogue.csv
_(best retrieval score 0.41; source rank NOT in top_k; round 1)_

## ans-02 | answerable / fact | expect: answer

**Q:** How many days do you have to pay Baltic Marine Parts?

Key facts: `30 days`
Sources: supplier_terms.pdf p1
_(best retrieval score 0.70; source rank 2; round 1)_

## ans-03 | answerable / fact | expect: answer

**Q:** What happens if a part needs to be replaced?

Key facts: `replace or refund`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.50; source rank 1; round 1)_

## ans-04 | answerable / fact | expect: answer

**Q:** When does Kestrel Industrial ship gyro compass sensors?

Key facts: `40`
Sources: parts_catalogue.csv
_(best retrieval score 0.53; source rank 2; round 1)_

## ans-05 | answerable / fact | expect: answer

**Q:** What is the minimum order value for Kestrel Industrial?

Key facts: `150 EUR`
Sources: supplier_terms.pdf p1
_(best retrieval score 0.69; source rank 1; round 1)_

## ans-06 | answerable / fact | expect: answer

**Q:** What is the free delivery threshold for orders in the EU?

Key facts: `EU`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.52; source rank 1; round 1)_

## ans-07 | answerable / fact | expect: answer

**Q:** What is the minimum order quantity for the fan motor?

Key facts: `1`
Sources: parts_catalogue.csv
_(best retrieval score 0.46; source rank 1; round 1)_

## ans-08 | answerable / fact | expect: answer

**Q:** What is the minimum order value for Baltic Marine Parts?

Key facts: `250 EUR`
Sources: supplier_terms.pdf p1
_(best retrieval score 0.55; source rank 1; round 1)_

## ans-09 | answerable / fact | expect: answer

**Q:** What is the restocking fee for incorrect deliveries?

Key facts: `10%`; `item value`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.57; source rank 1; round 1)_

## ans-10 | answerable / fact | expect: answer

**Q:** What's the lead time for the water pump?

Key facts: `31`
Sources: parts_catalogue.csv
_(best retrieval score 0.41; source rank 2; round 1)_

## ans-11 | answerable / fact | expect: answer

**Q:** What is the approval limit for orders up to 15,000 EUR?

Key facts: `Procurement officers`
Sources: supplier_terms.pdf p1
_(best retrieval score 0.69; source rank 1; round 1)_

## ans-12 | answerable / fact | expect: answer

**Q:** How much does Express Shipping cost for in-stock items?

Key facts: `120 EUR per shipment`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.67; source rank 1; round 1)_

## oos-01 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the legal requirements for fleet maintenance?

_(best retrieval score 0.41; round 1)_

## oos-02 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** How does the fleet handle employee training and development?

_(best retrieval score 0.34; round 1)_

## oos-03 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What is the company's policy on employee benefits and perks?

_(best retrieval score 0.22; round 1)_

## oos-04 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the safety protocols for handling hazardous materials?

_(best retrieval score 0.23; round 1)_

## oos-05 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** How does the fleet manage its cybersecurity measures?

_(best retrieval score 0.23; round 1)_

## oos-06 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the environmental policies for waste management?

_(best retrieval score 0.15; round 1)_

## edge-01 | edge_case / ambiguous | expect: answer

**Q:** How long does it take to get a part from Kestrel?

Key facts: `Kestrel Industrial`; `13`
Sources: parts_catalogue.csv
_(best retrieval score 0.55; source rank NOT in top_k; round 2)_

## edge-02 | edge_case / false_premise | expect: correct_premise

**Q:** Why does Nordhavn Engineering allow orders for more than 17 units of the expansion valve?

Key facts: `1`
Sources: parts_catalogue.csv
_(best retrieval score 0.55; source rank 1; round 2)_

## edge-03 | edge_case / numeric_lookup | expect: answer

**Q:** What is the unit price in euros for the ball valve VLV-4551?

Key facts: `290.87`
Sources: parts_catalogue.csv
_(best retrieval score 0.54; source rank 2; round 1)_
