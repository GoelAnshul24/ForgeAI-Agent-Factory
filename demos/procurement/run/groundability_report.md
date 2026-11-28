# Groundability report

Policy: `downgrade_to_refuse` | thresholds: supported >= 0.45, partial >= 0.3; term coverage: supported >= 0.66, partial >= 0.5; top_k = 5 | LLM check prompt: `groundability_check.v1`

**Supported: 1 | Partial: 10 | Unsupported: 0**

> **WARNING:** Dropped the assumed refusal of 'sensitive information related to parts and suppliers': the documents cover it (partial; max similarity 0.37, term coverage 0.67) and the requester did not ask for it to be refused.

Restored requested subject(s) the requirements writer dropped (checked like any other topic): volume discounts, express shipping, warranty periods

| Topic | Final | Retrieval | LLM | Max score | Term coverage | Action |
|---|---|---|---|---|---|---|
| unit price | **partial** | partial | supported (disagree) | 0.34 | 1.00 | kept; agent must answer only the aspects the documents cover |
| lead time | **partial** | partial | - | 0.27 | 1.00 | kept; agent must answer only the aspects the documents cover |
| stock level | **partial** | partial | - | 0.29 | 0.00 (missing: stock, level) | kept; agent must answer only the aspects the documents cover |
| order total | **partial** | partial | supported (disagree) | 0.40 | 0.50 (missing: total) | kept; agent must answer only the aspects the documents cover |
| payment terms | **partial** | partial | - | 0.28 | 0.50 (missing: terms) | kept; agent must answer only the aspects the documents cover |
| minimum order value | **partial** | partial | supported (disagree) | 0.38 | 1.00 | kept; agent must answer only the aspects the documents cover |
| delivery options | **partial** | partial | supported (disagree) | 0.39 | 1.00 | kept; agent must answer only the aspects the documents cover |
| returns process | **partial** | partial | supported (disagree) | 0.36 | 1.00 | kept; agent must answer only the aspects the documents cover |
| volume discounts | **partial** | partial | supported (disagree) | 0.45 | 1.00 | kept; agent must answer only the aspects the documents cover |
| express shipping | **supported** | supported | supported | 0.61 | 1.00 | kept |
| warranty periods | **partial** | partial | supported (disagree) | 0.46 | 0.50 (missing: periods) | kept; agent must answer only the aspects the documents cover |

## unit price: partial

LLM: The quote provides the unit price (438.64 EUR) for a specific compressor contactor (HVC-4728) from Nordhavn Engineering. Quote: "part_number: HVC-4728; description: compressor contactor 5 kW; category: hvac; supplier: Nordhavn Engineering; unit_price_eur: 438.64;"

- `0.34` supplier_terms.pdf p1: 30 days of invoice, with a 2% early payment discount if paid within 10 days. Portside Spares: payment within 14 days of invoice. Invoices must quote the Anchorline purchase order number. Invoices without a purchase order...
- `0.33` parts_catalogue.csv: part_number: HVC-4728; description: compressor contactor 5 kW; category: hvac; supplier: Nordhavn Engineering; unit_price_eur: 438.64; lead_time_days: 15; stock_qty: 0; min_order_qty: 1 part_number: ELE-2287; description...
- `0.33` parts_catalogue.csv: part_number: NAV-8914; description: echo sounder transducer standard; category: navigation; supplier: Kestrel Industrial; unit_price_eur: 2014.77; lead_time_days: 40; stock_qty: 0; min_order_qty: 1 part_number: DCK-1911;...

## lead time: partial

LLM: Lexical rescue to partial: table columns name this topic (parts_catalogue.csv:lead_time_days); answer it from the table. LLM check skipped.

- `0.27` parts_catalogue.csv: part_number: PMP-8960; description: gear pump DN150; category: pumps; supplier: Nordhavn Engineering; unit_price_eur: 1817.02; lead_time_days: 32; stock_qty: 113; min_order_qty: 1 part_number: VLV-9384; description: chec...
- `0.26` parts_catalogue.csv: part_number: ELE-9927; description: battery charger 32 A; category: electrical; supplier: Kestrel Industrial; unit_price_eur: 2348.75; lead_time_days: 15; stock_qty: 12; min_order_qty: 1 part_number: NAV-9519; descriptio...
- `0.26` parts_catalogue.csv: part_number: HVC-4728; description: compressor contactor 5 kW; category: hvac; supplier: Nordhavn Engineering; unit_price_eur: 438.64; lead_time_days: 15; stock_qty: 0; min_order_qty: 1 part_number: ELE-2287; description...

## stock level: partial

LLM: Lexical rescue to partial: table columns name this topic (parts_catalogue.csv:stock_qty); answer it from the table. LLM check skipped.

- `0.29` supplier_terms.pdf p1: ers of 2,000 EUR or more, and 8% for orders of 10,000 EUR or more. Discounts are not combined with promotional prices. The discount is applied per purchase order, not per line item. Urgent Orders Orders flagged as urgent...
- `0.27` parts_catalogue.csv: Table parts_catalogue.csv (160 rows). Columns: part number, description, category, supplier, unit price eur, lead time days, stock qty, min order qty. part number values include: MEN-5446, AUX-6918, PMP-6278, VLV-9236, H...
- `0.26` parts_catalogue.csv: part_number: PMP-8098; description: gear pump DN100; category: pumps; supplier: Nordhavn Engineering; unit_price_eur: 3526.21; lead_time_days: 10; stock_qty: 96; min_order_qty: 1 part_number: VLV-5678; description: globe...

## order total: partial

LLM: The quote provides specific information about the minimum order value for Kestrel Industrial, which is 150 EUR. Quote: "Invoices must quote the Anchorline purchase order number. Invoices without a purchase order number are returned to the supplier unpaid. Minimum Order Values Baltic Marine Parts and Nordhavn Engineerin"

- `0.40` supplier_terms.pdf p1: 30 days of invoice, with a 2% early payment discount if paid within 10 days. Portside Spares: payment within 14 days of invoice. Invoices must quote the Anchorline purchase order number. Invoices without a purchase order...
- `0.39` supplier_terms.pdf p1: ers of 2,000 EUR or more, and 8% for orders of 10,000 EUR or more. Discounts are not combined with promotional prices. The discount is applied per purchase order, not per line item. Urgent Orders Orders flagged as urgent...
- `0.36` supplier_terms.pdf p1: Orders between 15,000 EUR and 50,000 EUR require approval by the Head of Procurement, and orders above 50,000 EUR require approval by the Technical Director.

## payment terms: partial

LLM: Lexical rescue to partial: the exact topic phrase occurs in the documents. LLM check skipped.

- `0.28` supplier_terms.pdf p1: 30 days of invoice, with a 2% early payment discount if paid within 10 days. Portside Spares: payment within 14 days of invoice. Invoices must quote the Anchorline purchase order number. Invoices without a purchase order...
- `0.27` supplier_terms.pdf p1: ers of 2,000 EUR or more, and 8% for orders of 10,000 EUR or more. Discounts are not combined with promotional prices. The discount is applied per purchase order, not per line item. Urgent Orders Orders flagged as urgent...
- `0.23` supplier_terms.pdf p1: Anchorline Fleet Supply: Supplier Terms and Pricing Agreement This document summarises the commercial terms agreed with the four approved spare-parts suppliers. It applies to all purchase orders raised by Anchorline proc...

## minimum order value: partial

LLM: The quote provides specific minimum order values for Baltic Marine Parts and Nordhavn Engineering, which directly answers the question about their minimum order value. Quote: "Baltic Marine Parts and Nordhavn Engineering have a minimum order value of 250 EUR per purchase order. Kestrel Industrial has a minimum order value of 150 EUR. Portside Spares has no minimum order val"

- `0.38` supplier_terms.pdf p1: 30 days of invoice, with a 2% early payment discount if paid within 10 days. Portside Spares: payment within 14 days of invoice. Invoices must quote the Anchorline purchase order number. Invoices without a purchase order...
- `0.32` supplier_terms.pdf p1: ers of 2,000 EUR or more, and 8% for orders of 10,000 EUR or more. Discounts are not combined with promotional prices. The discount is applied per purchase order, not per line item. Urgent Orders Orders flagged as urgent...
- `0.24` supplier_terms.pdf p1: Orders between 15,000 EUR and 50,000 EUR require approval by the Head of Procurement, and orders above 50,000 EUR require approval by the Technical Director.

## delivery options: partial

LLM: The quote provides information about the standard delivery process for Standard Delivery Parts, including the delivery locations and the lead time. Quote: "Standard Delivery Parts are delivered to the Anchorline central warehouse in Rotterdam or directly to a vessel's agent in the next port of call. The lead time shown in the catalogue is the number of c"

- `0.39` delivery_warranty.pdf p1: Anchorline Fleet Supply: Delivery, Warranty and Returns Conditions These conditions apply to all spare parts ordered from the approved suppliers. Standard Delivery Parts are delivered to the Anchorline central warehouse ...
- `0.34` supplier_terms.pdf p1: ers of 2,000 EUR or more, and 8% for orders of 10,000 EUR or more. Discounts are not combined with promotional prices. The discount is applied per purchase order, not per line item. Urgent Orders Orders flagged as urgent...
- `0.33` delivery_warranty.pdf p1: t for a flat fee of 120 EUR per shipment. Express shipping outside the EU costs 250 EUR per shipment and takes 3 to 5 working days. Express shipping is only available for items that are in stock at the supplier. Receivin...

## returns process: partial

LLM: The quote provides a timeframe for returning unused parts (within 30 days of delivery). Quote: "Returns Unused parts in their original packaging can be returned within 30 days of delivery. Returns require a return authorisation number from the supplier. A restocking fee of 10% of the item value "

- `0.36` delivery_warranty.pdf p1: with a minimum of 12 months. The warranty does not cover wear parts such as filters, gaskets and seals, or damage caused by incorrect installation. Returns Unused parts in their original packaging can be returned within ...
- `0.25` delivery_warranty.pdf p1: of the defect. The supplier must respond within 5 working days and either repair, replace or refund the part. Replacement parts under warranty are shipped free of charge.
- `0.23` parts_catalogue.csv: part_number: SAF-9169; description: fire extinguisher standard; category: safety; supplier: Portside Spares; unit_price_eur: 333.21; lead_time_days: 2; stock_qty: 110; min_order_qty: 1 part_number: MEN-2313; description:...

## volume discounts: partial

LLM: The quote provides specific volume discount tiers and their percentages, which directly answers questions about volume discounts. Quote: "ers of 2,000 EUR or more, and 8% for orders of 10,000 EUR or more. Discounts are not combined with promotional prices."

- `0.45` supplier_terms.pdf p1: ers of 2,000 EUR or more, and 8% for orders of 10,000 EUR or more. Discounts are not combined with promotional prices. The discount is applied per purchase order, not per line item. Urgent Orders Orders flagged as urgent...
- `0.43` supplier_terms.pdf p1: 30 days of invoice, with a 2% early payment discount if paid within 10 days. Portside Spares: payment within 14 days of invoice. Invoices must quote the Anchorline purchase order number. Invoices without a purchase order...
- `0.27` parts_catalogue.csv: part_number: ELE-9927; description: battery charger 32 A; category: electrical; supplier: Kestrel Industrial; unit_price_eur: 2348.75; lead_time_days: 15; stock_qty: 12; min_order_qty: 1 part_number: NAV-9519; descriptio...

## express shipping: supported

LLM: The quote provides a cost and delivery time for express shipping outside the EU, which directly answers the question about the cost of express shipping. Quote: "Express shipping outside the EU costs 250 EUR per shipment and takes 3 to 5 working days. Express shipping is only available for items that are in stock at the supplier."

- `0.61` delivery_warranty.pdf p1: Anchorline Fleet Supply: Delivery, Warranty and Returns Conditions These conditions apply to all spare parts ordered from the approved suppliers. Standard Delivery Parts are delivered to the Anchorline central warehouse ...
- `0.60` delivery_warranty.pdf p1: t for a flat fee of 120 EUR per shipment. Express shipping outside the EU costs 250 EUR per shipment and takes 3 to 5 working days. Express shipping is only available for items that are in stock at the supplier. Receivin...
- `0.32` supplier_terms.pdf p1: 30 days of invoice, with a 2% early payment discount if paid within 10 days. Portside Spares: payment within 14 days of invoice. Invoices must quote the Anchorline purchase order number. Invoices without a purchase order...

## warranty periods: partial

LLM: The quote provides a specific warranty period of 12 months for mechanical parts. Quote: "with a minimum of 12 months. The warranty does not cover wear parts such as filters, gaskets and seals, or damage caused by incorrect installation."

- `0.46` delivery_warranty.pdf p1: with a minimum of 12 months. The warranty does not cover wear parts such as filters, gaskets and seals, or damage caused by incorrect installation. Returns Unused parts in their original packaging can be returned within ...
- `0.43` delivery_warranty.pdf p1: of the defect. The supplier must respond within 5 working days and either repair, replace or refund the part. Replacement parts under warranty are shipped free of charge.
- `0.40` delivery_warranty.pdf p1: t for a flat fee of 120 EUR per shipment. Express shipping outside the EU costs 250 EUR per shipment and takes 3 to 5 working days. Express shipping is only available for items that are in stock at the supplier. Receivin...
