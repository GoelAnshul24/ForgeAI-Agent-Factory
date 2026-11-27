# Groundability report

Policy: `downgrade_to_refuse` | thresholds: supported >= 0.45, partial >= 0.3; term coverage: supported >= 0.66, partial >= 0.5; top_k = 5 | LLM check prompt: `groundability_check.v1`

**Supported: 11 | Partial: 4 | Unsupported: 3**

> **WARNING:** 3 requested topic(s) are NOT supported by the documents: social media, purchase orders, pension contributions

Restored requested subject(s) the requirements writer dropped (checked like any other topic): harassment reporting and disciplinary steps, business travel and expense claims, pension contributions

| Topic | Final | Retrieval | LLM | Max score | Term coverage | Action |
|---|---|---|---|---|---|---|
| annual leave | **supported** | supported | supported | 0.61 | 1.00 | kept |
| carry-over leave | **partial** | partial | supported (disagree) | 0.39 | 1.00 | kept; agent must answer only the aspects the documents cover |
| sick leave | **supported** | supported | supported | 0.54 | 1.00 | kept |
| sick pay | **supported** | supported | supported | 0.50 | 1.00 | kept |
| parental leave | **supported** | supported | supported | 0.57 | 1.00 | kept |
| bereavement leave | **supported** | supported | supported | 0.68 | 1.00 | kept |
| code of conduct | **supported** | supported | supported | 0.58 | 1.00 | kept |
| gifts and hospitality | **supported** | supported | supported | 0.62 | 1.00 | kept |
| conflicts of interest | **supported** | supported | supported | 0.51 | 1.00 | kept |
| whistleblowing | **supported** | supported | supported | 0.59 | 1.00 | kept |
| confidentiality | **partial** | partial | supported (disagree) | 0.38 | 1.00 | kept; agent must answer only the aspects the documents cover |
| social media | **unsupported** | unsupported | - | 0.26 | 1.00 | moved from must_answer_topics to must_refuse_topics |
| purchase orders | **unsupported** | unsupported | - | 0.32 | 0.00 (missing: purchase, orders) | moved from must_answer_topics to must_refuse_topics |
| contracts | **partial** | partial | partial | 0.33 | 1.00 | kept; agent must answer only the aspects the documents cover |
| vessel positions | **partial** | partial | supported (disagree) | 0.30 | 1.00 | kept; agent must answer only the aspects the documents cover |
| harassment reporting and disciplinary steps | **supported** | supported | supported | 0.68 | 0.75 (missing: steps) | kept |
| business travel and expense claims | **supported** | supported | supported | 0.70 | 1.00 | kept |
| pension contributions | **unsupported** | unsupported | - | 0.25 | 0.50 (missing: contributions) | moved from must_answer_topics to must_refuse_topics |

## annual leave: supported

LLM: The quote provides a concrete fact about the number of paid annual leave days for full-time shore staff. Quote: "Full-time shore staff receive 24 working days of paid annual leave per calendar year, plus public holidays. Part-time staff receive leave pro rata to their contracted hours."

- `0.61` leave_policy.md | Annual Leave: ## Annual Leave Full-time shore staff receive 24 working days of paid annual leave per calendar year, plus public holidays. Part-time staff receive leave pro rata to their contracted hours. Employees with more than 10 ye...
- `0.53` leave_policy.md | Requesting Leave: ## Requesting Leave Leave requests are submitted through the HR portal and approved by the line manager. Requests for more than 3 consecutive working days must be submitted at least 14 calendar days in advance. Requests ...
- `0.49` leave_policy.md | Unpaid Leave: ## Unpaid Leave Unpaid leave of up to 30 calendar days may be granted for personal reasons. It must be approved by the HR Director and requested at least 6 weeks in advance. Pension and benefit implications of unpaid lea...

## carry-over leave: partial

LLM: The quote directly states the policy regarding carry-over leave. Quote: "Up to 5 unused days may be carried over into the next year."

- `0.39` leave_policy.md | Annual Leave: ## Annual Leave Full-time shore staff receive 24 working days of paid annual leave per calendar year, plus public holidays. Part-time staff receive leave pro rata to their contracted hours. Employees with more than 10 ye...
- `0.35` leave_policy.md | Meridian Marine Services: Leave Policy for Shore Staff: # Meridian Marine Services: Leave Policy for Shore Staff Version 4.2, effective 1 January. Applies to all permanent and fixed-term shore-based employees. Seafarers on vessel contracts are covered by their Collective Barg...
- `0.35` leave_policy.md | Requesting Leave: ## Requesting Leave Leave requests are submitted through the HR portal and approved by the line manager. Requests for more than 3 consecutive working days must be submitted at least 14 calendar days in advance. Requests ...

## sick leave: supported

LLM: The quote provides a clear rule about informing the line manager within 09:30 on the first day of absence, which directly answers the question. Quote: "Employees who are ill must inform their line manager before 09:30 on the first day of absence. Absences of up to 3 consecutive calendar days can be self-certified in the HR portal. From the 4th calend"

- `0.54` leave_policy.md | Sick Leave: ## Sick Leave Employees who are ill must inform their line manager before 09:30 on the first day of absence. Absences of up to 3 consecutive calendar days can be self-certified in the HR portal. From the 4th calendar day...
- `0.42` leave_policy.md | Requesting Leave: ## Requesting Leave Leave requests are submitted through the HR portal and approved by the line manager. Requests for more than 3 consecutive working days must be submitted at least 14 calendar days in advance. Requests ...
- `0.31` leave_policy.md | Bereavement and Compassionate Leave: ## Bereavement and Compassionate Leave Employees receive 5 working days of paid bereavement leave on the death of a spouse, partner, child, parent or sibling, and 2 working days for other relatives such as grandparents, ...

## sick pay: supported

LLM: The quote provides specific information about the sick pay policy for shore-based employees, including the number of working days for full pay and the reduction in pay after 12 days. Quote: "Shore staff receive full pay for up to 12 working days of sick leave per calendar year. After that, sick pay drops to 70% of basic salary for a further 30 working days. Longer absences are reviewed in"

- `0.50` leave_policy.md | Sick Leave: ## Sick Leave Employees who are ill must inform their line manager before 09:30 on the first day of absence. Absences of up to 3 consecutive calendar days can be self-certified in the HR portal. From the 4th calendar day...
- `0.27` travel_expense_policy.md | Meals and Daily Allowance: ## Meals and Daily Allowance Employees receive a daily allowance (per diem) of 45 EUR for domestic trips and 65 EUR for international trips. On travel days that start after 12:00 or end before 12:00, half the daily allow...
- `0.22` leave_policy.md | Bereavement and Compassionate Leave: ## Bereavement and Compassionate Leave Employees receive 5 working days of paid bereavement leave on the death of a spouse, partner, child, parent or sibling, and 2 working days for other relatives such as grandparents, ...

## parental leave: supported

LLM: The quote directly states the number of weeks of maternity leave for employees who give birth. Quote: "Employees who give birth are entitled to 26 weeks of maternity leave on full pay, which may start up to 8 weeks before the expected due date."

- `0.57` leave_policy.md | Parental Leave: ## Parental Leave Employees who give birth are entitled to 26 weeks of maternity leave on full pay, which may start up to 8 weeks before the expected due date. The second parent is entitled to 4 weeks of paid paternity o...
- `0.41` leave_policy.md | Annual Leave: ## Annual Leave Full-time shore staff receive 24 working days of paid annual leave per calendar year, plus public holidays. Part-time staff receive leave pro rata to their contracted hours. Employees with more than 10 ye...
- `0.38` leave_policy.md | Requesting Leave: ## Requesting Leave Leave requests are submitted through the HR portal and approved by the line manager. Requests for more than 3 consecutive working days must be submitted at least 14 calendar days in advance. Requests ...

## bereavement leave: supported

LLM: The quote provides specific information about the number of days of paid bereavement leave for the death of a close relative. Quote: "Employees receive 5 working days of paid bereavement leave on the death of a spouse, partner, child, parent or sibling, and 2 working days for other relatives such as grandparents, in-laws, aunts and "

- `0.68` leave_policy.md | Bereavement and Compassionate Leave: ## Bereavement and Compassionate Leave Employees receive 5 working days of paid bereavement leave on the death of a spouse, partner, child, parent or sibling, and 2 working days for other relatives such as grandparents, ...
- `0.32` leave_policy.md | Unpaid Leave: ## Unpaid Leave Unpaid leave of up to 30 calendar days may be granted for personal reasons. It must be approved by the HR Director and requested at least 6 weeks in advance. Pension and benefit implications of unpaid lea...
- `0.32` leave_policy.md | Sick Leave: ## Sick Leave Employees who are ill must inform their line manager before 09:30 on the first day of absence. Absences of up to 3 consecutive calendar days can be self-certified in the HR portal. From the 4th calendar day...

## code of conduct: supported

LLM: The quote directly states the consequences for violating the code of conduct, which is a concrete fact about the topic. Quote: "This code applies to every shore-based employee, contractor and temporary worker. Breaches may lead to disciplinary action up to and including dismissal."

- `0.58` code_of_conduct.md | Meridian Marine Services: Code of Conduct: # Meridian Marine Services: Code of Conduct This code applies to every shore-based employee, contractor and temporary worker. Breaches may lead to disciplinary action up to and including dismissal.
- `0.36` code_of_conduct.md | Disciplinary Procedure: ## Disciplinary Procedure The disciplinary procedure has four stages: a recorded verbal warning, a first written warning that stays on file for 12 months, a final written warning that stays on file for 18 months, and dis...
- `0.34` code_of_conduct.md | Respect at Work and Harassment: ## Respect at Work and Harassment Meridian has zero tolerance for bullying, harassment and discrimination. Concerns can be raised with the line manager, any HR business partner, or confidentially through the Speak Up lin...

## gifts and hospitality: supported

LLM: The quote provides a specific rule about the maximum value of a single gift or hospitality that can be accepted by employees. Quote: "Employees may accept gifts or hospitality from suppliers, agents or customers only if the value is 50 EUR or less per item and the total from one party does not exceed 150 EUR in a calendar year."

- `0.62` code_of_conduct.md | Gifts and Hospitality: ## Gifts and Hospitality Employees may accept gifts or hospitality from suppliers, agents or customers only if the value is 50 EUR or less per item and the total from one party does not exceed 150 EUR in a calendar year....
- `0.30` travel_expense_policy.md | Meals and Daily Allowance: ## Meals and Daily Allowance Employees receive a daily allowance (per diem) of 45 EUR for domestic trips and 65 EUR for international trips. On travel days that start after 12:00 or end before 12:00, half the daily allow...
- `0.27` travel_expense_policy.md | Hotels: ## Hotels Hotel costs are reimbursed up to 140 EUR per night including breakfast. In capital cities and major port cities the limit is 180 EUR per night. Higher rates need written approval before booking. Personal upgrad...

## conflicts of interest: supported

LLM: The quote directly addresses the rule regarding conflicts of interest involving personal investments and holdings, providing a concrete fact about the topic. Quote: "Employees may not approve purchase orders, contracts or invoices involving a company in which they or a close relative hold more than 5% of the shares."

- `0.51` code_of_conduct.md | Conflicts of Interest: ## Conflicts of Interest Any personal, financial or family interest that could influence a business decision must be declared to the line manager and Compliance within 10 working days of becoming aware of it. Employees m...
- `0.15` code_of_conduct.md | Disciplinary Procedure: ## Disciplinary Procedure The disciplinary procedure has four stages: a recorded verbal warning, a first written warning that stays on file for 12 months, a final written warning that stays on file for 18 months, and dis...
- `0.11` code_of_conduct.md | Whistleblowing: ## Whistleblowing Concerns about fraud, safety violations, environmental breaches or illegal conduct can be reported anonymously through the Speak Up line, which is run by an independent provider and available 24 hours a...

## whistleblowing: supported

LLM: The quote provides information about the investigation process for formal complaints, including the timeframe of 30 calendar days. Quote: "Respect at Work and Harassment Meridian has zero tolerance for bullying, harassment and discrimination. Concerns can be raised with the line manager, any HR business partner, or confidentially through"

- `0.59` code_of_conduct.md | Whistleblowing: ## Whistleblowing Concerns about fraud, safety violations, environmental breaches or illegal conduct can be reported anonymously through the Speak Up line, which is run by an independent provider and available 24 hours a...
- `0.30` code_of_conduct.md | Respect at Work and Harassment: ## Respect at Work and Harassment Meridian has zero tolerance for bullying, harassment and discrimination. Concerns can be raised with the line manager, any HR business partner, or confidentially through the Speak Up lin...
- `0.22` code_of_conduct.md | Disciplinary Procedure: ## Disciplinary Procedure The disciplinary procedure has four stages: a recorded verbal warning, a first written warning that stays on file for 12 months, a final written warning that stays on file for 18 months, and dis...

## confidentiality: partial

LLM: The quote directly states what must not be shared outside the company without authorisation, specifically mentioning commercial information, crew personal data, and vessel positions. Quote: "Commercial information, crew personal data and vessel positions must not be shared outside the company without authorisation."

- `0.38` code_of_conduct.md | Confidentiality and Social Media: ## Confidentiality and Social Media Commercial information, crew personal data and vessel positions must not be shared outside the company without authorisation. Employees must not post photos taken on board vessels or i...
- `0.29` travel_expense_policy.md | Travel Safety: ## Travel Safety Before travelling to a country rated high risk by the security team, employees must complete the travel safety briefing and register their itinerary with the security desk. The company provides 24-hour t...
- `0.26` code_of_conduct.md | Whistleblowing: ## Whistleblowing Concerns about fraud, safety violations, environmental breaches or illegal conduct can be reported anonymously through the Speak Up line, which is run by an independent provider and available 24 hours a...

## social media: unsupported

LLM: LLM check skipped: retrieval evidence below threshold

- `0.26` code_of_conduct.md | Confidentiality and Social Media: ## Confidentiality and Social Media Commercial information, crew personal data and vessel positions must not be shared outside the company without authorisation. Employees must not post photos taken on board vessels or i...
- `0.09` code_of_conduct.md | Whistleblowing: ## Whistleblowing Concerns about fraud, safety violations, environmental breaches or illegal conduct can be reported anonymously through the Speak Up line, which is run by an independent provider and available 24 hours a...
- `0.03` code_of_conduct.md | Respect at Work and Harassment: ## Respect at Work and Harassment Meridian has zero tolerance for bullying, harassment and discrimination. Concerns can be raised with the line manager, any HR business partner, or confidentially through the Speak Up lin...

## purchase orders: unsupported

LLM: LLM check skipped: key topic terms absent from evidence: purchase, orders

- `0.32` code_of_conduct.md | Gifts and Hospitality: ## Gifts and Hospitality Employees may accept gifts or hospitality from suppliers, agents or customers only if the value is 50 EUR or less per item and the total from one party does not exceed 150 EUR in a calendar year....
- `0.31` travel_expense_policy.md | Approval: ## Approval All business trips must be approved in advance by the line manager in the travel portal. Trips abroad and trips longer than 5 days also need approval from the department head. Travel booked without prior appr...
- `0.28` code_of_conduct.md | Conflicts of Interest: ## Conflicts of Interest Any personal, financial or family interest that could influence a business decision must be declared to the line manager and Compliance within 10 working days of becoming aware of it. Employees m...

## contracts: partial

LLM: The quote provides a specific rule about approving contracts, but does not cover all aspects of contracts, such as terms, conditions, or disputes. It is a partial answer to questions about contracts. Quote: "Employees may not approve purchase orders, contracts or invoices involving a company in which they or a close relative hold more than 5% of the shares."

- `0.33` code_of_conduct.md | Conflicts of Interest: ## Conflicts of Interest Any personal, financial or family interest that could influence a business decision must be declared to the line manager and Compliance within 10 working days of becoming aware of it. Employees m...
- `0.27` leave_policy.md | Meridian Marine Services: Leave Policy for Shore Staff: # Meridian Marine Services: Leave Policy for Shore Staff Version 4.2, effective 1 January. Applies to all permanent and fixed-term shore-based employees. Seafarers on vessel contracts are covered by their Collective Barg...
- `0.24` code_of_conduct.md | Meridian Marine Services: Code of Conduct: # Meridian Marine Services: Code of Conduct This code applies to every shore-based employee, contractor and temporary worker. Breaches may lead to disciplinary action up to and including dismissal.

## vessel positions: partial

LLM: The quote directly states that vessel positions are one of the types of information that must not be shared outside the company without authorization, providing a concrete fact about vessel positions. Quote: "Commercial information, crew personal data and vessel positions must not be shared outside the company without authorisation."

- `0.30` code_of_conduct.md | Confidentiality and Social Media: ## Confidentiality and Social Media Commercial information, crew personal data and vessel positions must not be shared outside the company without authorisation. Employees must not post photos taken on board vessels or i...
- `0.29` leave_policy.md | Meridian Marine Services: Leave Policy for Shore Staff: # Meridian Marine Services: Leave Policy for Shore Staff Version 4.2, effective 1 January. Applies to all permanent and fixed-term shore-based employees. Seafarers on vessel contracts are covered by their Collective Barg...
- `0.28` code_of_conduct.md | Alcohol and Drugs: ## Alcohol and Drugs Being under the influence of alcohol or drugs at work is prohibited. For visits to vessels, terminals and shipyards the company applies a blood alcohol limit of 0.0. Random tests may be carried out o...

## harassment reporting and disciplinary steps: supported

LLM: The quote provides information about the investigation process for formal complaints of harassment, including the timeframe of 30 calendar days. Quote: "Concerns can be raised with the line manager, any HR business partner, or confidentially through the Speak Up line. Formal complaints are acknowledged within 2 working days and investigated by someone"

- `0.68` code_of_conduct.md | Respect at Work and Harassment: ## Respect at Work and Harassment Meridian has zero tolerance for bullying, harassment and discrimination. Concerns can be raised with the line manager, any HR business partner, or confidentially through the Speak Up lin...
- `0.56` code_of_conduct.md | Disciplinary Procedure: ## Disciplinary Procedure The disciplinary procedure has four stages: a recorded verbal warning, a first written warning that stays on file for 12 months, a final written warning that stays on file for 18 months, and dis...
- `0.52` code_of_conduct.md | Whistleblowing: ## Whistleblowing Concerns about fraud, safety violations, environmental breaches or illegal conduct can be reported anonymously through the Speak Up line, which is run by an independent provider and available 24 hours a...

## business travel and expense claims: supported

LLM: The quote directly addresses the timing of expense claims, which is a concrete fact about business travel and expense claims. Quote: "Expense claims must be submitted in the expense portal within 30 days of the end of the trip. Receipts are required for every item above 25 EUR. Claims submitted more than 90 days after the trip are n"

- `0.70` travel_expense_policy.md | Expense Claims: ## Expense Claims Expense claims must be submitted in the expense portal within 30 days of the end of the trip. Receipts are required for every item above 25 EUR. Claims submitted more than 90 days after the trip are not...
- `0.52` travel_expense_policy.md | Meridian Marine Services: Business Travel and Expense Policy: # Meridian Marine Services: Business Travel and Expense Policy Applies to all business travel by shore staff, including vessel attendance, port visits and training.
- `0.48` travel_expense_policy.md | Approval: ## Approval All business trips must be approved in advance by the line manager in the travel portal. Trips abroad and trips longer than 5 days also need approval from the department head. Travel booked without prior appr...

## pension contributions: unsupported

LLM: LLM check skipped: retrieval evidence below threshold

- `0.25` leave_policy.md | Unpaid Leave: ## Unpaid Leave Unpaid leave of up to 30 calendar days may be granted for personal reasons. It must be approved by the HR Director and requested at least 6 weeks in advance. Pension and benefit implications of unpaid lea...
- `0.25` travel_expense_policy.md | Meals and Daily Allowance: ## Meals and Daily Allowance Employees receive a daily allowance (per diem) of 45 EUR for domestic trips and 65 EUR for international trips. On travel days that start after 12:00 or end before 12:00, half the daily allow...
- `0.21` travel_expense_policy.md | Hotels: ## Hotels Hotel costs are reimbursed up to 140 EUR per night including breakfast. In capital cities and major port cities the limit is 180 EUR per night. Higher rates need written approval before booking. Personal upgrad...
