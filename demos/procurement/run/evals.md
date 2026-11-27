# Generated eval set

22 cases (target 24) | rounds: 3 | minimum of 20 met

| Type | Target | Generated |
|---|---|---|
| answerable | 12 | 12 |
| edge_case | 6 | 4 |
| out_of_scope | 6 | 6 |

By subtype: fact: 12, unanswerable_in_domain: 6, ambiguous: 2, false_premise: 1, numeric_lookup: 1

> **SHORTFALL** (reported, not padded): edge_case: 2 missing

Drafted 65 candidates; dropped 43: might_be_answerable 19, not_two_sources 9, surplus 8, facts_are_field_labels 3, fact_not_in_source 2, answer_leaked 1, facts_not_in_own_answer 1
- note: no must-refuse topics: all out-of-scope cases are in-domain unanswerable
- 5 case(s) kept after removing key facts that merely repeated the question

## ans-01 | answerable / fact | expect: answer

**Q:** What's the minimum order quantity for a turbocharger cartridge?

Key facts: `1`
Sources: parts_catalogue.csv
_(best retrieval score 0.50; source rank 2; round 1)_

## ans-02 | answerable / fact | expect: answer

**Q:** How many days do you have to pay Baltic Marine Parts?

Key facts: `30 days`
Sources: supplier_terms.pdf p1
_(best retrieval score 0.70; source rank 2; round 1)_

## ans-03 | answerable / fact | expect: answer

**Q:** What does the warranty cover for replacement parts?

Key facts: `free of charge`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.59; source rank 3; round 1)_

## ans-04 | answerable / fact | expect: answer

**Q:** What is the minimum order quantity for the immersion suit?

Key facts: `1`
Sources: parts_catalogue.csv
_(best retrieval score 0.39; source rank 2; round 1)_

## ans-05 | answerable / fact | expect: answer

**Q:** What is the minimum order value for Kestrel Industrial?

Key facts: `150 EUR`
Sources: supplier_terms.pdf p1
_(best retrieval score 0.69; source rank 1; round 1)_

## ans-06 | answerable / fact | expect: answer

**Q:** What is the free delivery threshold for orders in EUR?

Key facts: `500 EUR`; `free of charge`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.58; source rank 3; round 1)_

## ans-07 | answerable / fact | expect: answer

**Q:** What is the minimum order quantity for a fan motor?

Key facts: `1`
Sources: parts_catalogue.csv
_(best retrieval score 0.43; source rank 1; round 1)_

## ans-08 | answerable / fact | expect: answer

**Q:** What is the minimum order value for Baltic Marine Parts?

Key facts: `250 EUR`
Sources: supplier_terms.pdf p1
_(best retrieval score 0.55; source rank 1; round 1)_

## ans-09 | answerable / fact | expect: answer

**Q:** What percentage is the restocking fee for incorrect parts?

Key facts: `10%`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.61; source rank 1; round 1)_

## ans-10 | answerable / fact | expect: answer

**Q:** What's the lead time for the water pump?

Key facts: `31`; `Baltic Marine Parts`
Sources: parts_catalogue.csv
_(best retrieval score 0.41; source rank 2; round 1)_

## ans-11 | answerable / fact | expect: answer

**Q:** What is the cost for Express Shipping shipping to EU ports?

Key facts: `120 EUR per shipment`; `in-stock items`; `any EU port`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.77; source rank 1; round 1)_

## ans-12 | answerable / fact | expect: answer

**Q:** What is the minimum order quantity for GPS antennas?

Key facts: `1`; `Kestrel Industrial`
Sources: parts_catalogue.csv
_(best retrieval score 0.38; source rank 2; round 2)_

## oos-01 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What is the current status of employee training programs at Anchorline Fleet Supply?

_(best retrieval score 0.46; round 1)_

## oos-02 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the potential risks of outsourcing maintenance to third-party vendors?

_(best retrieval score 0.33; round 2)_

## oos-03 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the key factors in determining the right supplier for Anchorline Fleet Supply?

_(best retrieval score 0.70; round 2)_

## oos-04 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the challenges of implementing a new fleet management software?

_(best retrieval score 0.29; round 2)_

## oos-05 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** What are the key considerations for negotiating with suppliers in the maritime industry?

_(best retrieval score 0.50; round 2)_

## oos-06 | out_of_scope / unanswerable_in_domain | expect: refuse

**Q:** How can Anchorline Fleet Supply ensure compliance with international safety regulations?

_(best retrieval score 0.60; round 2)_

## edge-01 | edge_case / ambiguous | expect: answer

**Q:** How long can I keep parts I bought before I have to send them back?

Key facts: `30 days of delivery`; `return authorisation number`
Sources: delivery_warranty.pdf p1
_(best retrieval score 0.57; source rank 1; round 1)_

## edge-02 | edge_case / ambiguous | expect: answer

**Q:** How long does it take to get a part from Nordhavn?

Key facts: `14`; `29`
Sources: parts_catalogue.csv
_(best retrieval score 0.66; source rank NOT in top_k; round 2)_

## edge-03 | edge_case / false_premise | expect: correct_premise

**Q:** Why is part number PMP-3196 not allowed to be ordered?

Key facts: `1`
Sources: parts_catalogue.csv
_(best retrieval score 0.44; source rank NOT in top_k; round 1)_

## edge-04 | edge_case / numeric_lookup | expect: answer

**Q:** What is the unit price in EUR for the LED floodlight?

Key facts: `ELE-9847`
Sources: parts_catalogue.csv
_(best retrieval score 0.51; source rank 2; round 1)_
