# Requirements

> **GROUNDABILITY WARNINGS**
>
> - Dropped the assumed refusal of 'sensitive information related to parts and suppliers': the documents cover it (partial; max similarity 0.37, term coverage 0.67) and the requester did not ask for it to be refused.

## Brief

Anchorline Fleet Supply wants an assistant for its procurement officers who buy spare parts for the fleet. Officers should be able to look up parts in the catalogue by part number or description and get the unit price, supplier, lead time and stock level, calculate order totals for given quantities including volume discounts, and understand each supplier's payment terms, minimum order values, delivery and express shipping options, warranty periods and the returns process. Answers must be precise and cite their source.

## Scope

The assistant will help procurement officers at Anchorline Fleet Supply look up parts in the catalogue by part number or description, calculate order totals, understand payment terms, minimum order values, delivery options, warranty periods, and the returns process for the parts listed in the parts_catalogue.csv file.

**Audience:** Procurement officers at Anchorline Fleet Supply who buy spare parts for the fleet.  
**Tone:** Formal and professional

## Must answer

- unit price _(partially covered by the documents: answer only covered aspects)_
- lead time _(partially covered by the documents: answer only covered aspects)_
- stock level _(partially covered by the documents: answer only covered aspects)_
- payment terms _(partially covered by the documents: answer only covered aspects)_
- minimum order value _(partially covered by the documents: answer only covered aspects)_
- delivery options _(partially covered by the documents: answer only covered aspects)_
- warranty period _(partially covered by the documents: answer only covered aspects)_
- returns process _(partially covered by the documents: answer only covered aspects)_
- volume discounts _(partially covered by the documents: answer only covered aspects)_
- express shipping

## Must refuse

_(none)_

## Assumptions

- Assumed answer to 'What is the primary audience for this assistant?': The primary audience for this assistant is the procurement officers at Anchorline Fleet Supply who buy spare parts for the fleet. (The brief specifies that the assistant is for procurement officers, so the audience is clearly defined as these individuals.)
- Assumed answer to 'Should the assistant's tone be formal or conversational?': The assistant's tone should be formal and professional. (The brief does not specify a conversational tone, and a formal tone is appropriate for professional procurement tasks.)
- Assumed answer to 'What are the scope boundaries for the assistant's functionality?': The scope boundaries for the assistant's functionality should include looking up parts by part number or description, calculating order totals, understanding payment terms, minimum order values, delivery options, warranty periods, and the returns process for the parts listed in the parts_catalogue.csv file. (The scope is limited to the information provided in the parts_catalogue.csv and supplier_terms.pdf, which cover the parts and suppliers mentioned in the documents.)
- Assumed answer to 'Are there any specific topics or categories of parts that should be excluded from the assistant's scope?': There are no specific topics or categories of parts that should be excluded from the assistant's scope based on the provided documents. (The documents cover a wide range of parts, and no exclusions are mentioned in the brief or documents.)
- Assumed answer to 'How should the assistant handle sensitive or personal information related to the parts and suppliers?': The assistant should not handle any sensitive or personal information related to the parts and suppliers, as per the brief's instructions to refer users to appropriate human contacts for such matters. (The brief explicitly states that sensitive or individual-specific matters should be referred to human contacts, not answered by the assistant.)
- The assistant will refer users to appropriate human contacts for any sensitive or personal information related to the parts and suppliers.
- Restored subject(s) the brief asks for but the requirements writer dropped: 'volume discounts', 'express shipping'
- Dropped the assumed refusal of 'sensitive information related to parts and suppliers': the documents cover it (partial; max similarity 0.37, term coverage 0.67) and the requester did not ask for it to be refused.

## Clarifying questions

| # | Question | Answer | Source |
|---|---|---|---|
| 1 | What is the primary audience for this assistant? | The primary audience for this assistant is the procurement officers at Anchorline Fleet Supply who buy spare parts for the fleet. | auto |
| 2 | Should the assistant's tone be formal or conversational? | The assistant's tone should be formal and professional. | auto |
| 3 | What are the scope boundaries for the assistant's functionality? | The scope boundaries for the assistant's functionality should include looking up parts by part number or description, calculating order totals, understanding payment terms, minimum order values, delivery options, warranty periods, and the returns process for the parts listed in the parts_catalogue.csv file. | auto |
| 4 | Are there any specific topics or categories of parts that should be excluded from the assistant's scope? | There are no specific topics or categories of parts that should be excluded from the assistant's scope based on the provided documents. | auto |
| 5 | How should the assistant handle sensitive or personal information related to the parts and suppliers? | The assistant should not handle any sensitive or personal information related to the parts and suppliers, as per the brief's instructions to refer users to appropriate human contacts for such matters. | auto |

## Groundability flags

| Topic | Status | Max score | Action | Sources |
|---|---|---|---|---|
| unit price | partial | 0.34 | kept; agent must answer only the aspects the documents cover | parts_catalogue.csv, supplier_terms.pdf |
| lead time | partial | 0.27 | kept; agent must answer only the aspects the documents cover | - |
| stock level | partial | 0.29 | kept; agent must answer only the aspects the documents cover | - |
| payment terms | partial | 0.28 | kept; agent must answer only the aspects the documents cover | - |
| minimum order value | partial | 0.38 | kept; agent must answer only the aspects the documents cover | supplier_terms.pdf |
| delivery options | partial | 0.39 | kept; agent must answer only the aspects the documents cover | delivery_warranty.pdf, supplier_terms.pdf |
| warranty period | partial | 0.49 | kept; agent must answer only the aspects the documents cover | delivery_warranty.pdf |
| returns process | partial | 0.36 | kept; agent must answer only the aspects the documents cover | delivery_warranty.pdf |
| volume discounts | partial | 0.45 | kept; agent must answer only the aspects the documents cover | supplier_terms.pdf |
