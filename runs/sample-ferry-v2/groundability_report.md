# Groundability report

Policy: `downgrade_to_refuse` | thresholds: supported >= 0.45, partial >= 0.3; term coverage: supported >= 0.67, partial >= 0.5; top_k = 5 | LLM check prompt: `groundability_check.v1`

**Supported: 8 | Partial: 3 | Unsupported: 2**

> **WARNING:** 2 requested topic(s) are NOT supported by the documents: crew pay rates, overtime rules
> **WARNING:** Dropped the assumed refusal of 'maintenance intervals': the documents cover it (max similarity 0.61, term coverage 1.00) and the requester did not ask for it to be refused.
> **WARNING:** Dropped the assumed refusal of 'engine maintenance': the documents cover it (max similarity 0.57, term coverage 1.00) and the requester did not ask for it to be refused.
> **WARNING:** Dropped the assumed refusal of 'propeller inspections': the documents cover it (max similarity 0.46, term coverage 1.00) and the requester did not ask for it to be refused.
> **WARNING:** Dropped the assumed refusal of 'radar checks': the documents cover it (max similarity 0.47, term coverage 1.00) and the requester did not ask for it to be refused.
> **WARNING:** Dropped the assumed refusal of 'steering gear testing': the documents cover it (max similarity 0.53, term coverage 1.00) and the requester did not ask for it to be refused.
> **WARNING:** Dropped the assumed refusal of 'fire protection': the documents cover it (max similarity 0.45, term coverage 1.00) and the requester did not ask for it to be refused.
> **WARNING:** Dropped the assumed refusal of 'life-saving appliances': the documents cover it (max similarity 0.48, term coverage 1.00) and the requester did not ask for it to be refused.
> **WARNING:** Dropped the assumed refusal of 'new crew induction': the documents cover it (max similarity 0.74, term coverage 1.00) and the requester did not ask for it to be refused.

Restored requested subject(s) the requirements writer dropped (checked like any other topic): travelling with pets

| Topic | Final | Retrieval | LLM | Max score | Term coverage | Action |
|---|---|---|---|---|---|---|
| routes | **partial** | supported | partial (disagree) | 0.51 | 1.00 | kept; agent must answer only the aspects the documents cover |
| departure times | **partial** | partial | supported (disagree) | 0.46 | 0.50 (missing: times) | kept; agent must answer only the aspects the documents cover |
| fares | **supported** | supported | supported | 0.47 | 1.00 | kept |
| luggage limits | **supported** | supported | supported | 0.64 | 1.00 | kept |
| boarding procedures | **supported** | supported | supported | 0.53 | 1.00 | kept |
| accessibility | **partial** | partial | supported (disagree) | 0.37 | 1.00 | kept; agent must answer only the aspects the documents cover |
| changing or refunding tickets | **supported** | supported | supported | 0.54 | 1.00 | kept |
| safety drills | **supported** | supported | supported | 0.56 | 1.00 | kept |
| weather cancellation rules | **supported** | supported | supported | 0.58 | 1.00 | kept |
| bunkering and maintenance intervals | **supported** | supported | supported | 0.52 | 1.00 | kept |
| crew pay rates | **unsupported** | unsupported | - | 0.37 | 0.33 (missing: pay, rates) | moved from must_answer_topics to must_refuse_topics |
| overtime rules | **unsupported** | unsupported | - | 0.38 | 0.00 (missing: overtime) | moved from must_answer_topics to must_refuse_topics |
| travelling with pets | **supported** | supported | supported | 0.62 | 1.00 | kept |

## routes: partial

LLM: The quote directly states that Routes R1, R2, and R3 run all year, which is a concrete fact about the routes topic. [quote not found in evidence; LLM verdict 'supported' downgraded to 'partial']

- `0.51` operations_handbook.md | 1. The fleet: Routes R2, R4 and R5 cross open water and are classed as exposed routes. Routes R1 and R3 stay inside the sheltered Harrowmere Sound and are classed as sheltered routes. This classification matters for the weather rules ...
- `0.48` routes_timetable.csv: Table routes_timetable.csv (20 rows). Columns: route id, origin, destination, departure time, duration min, adult fare eur, child fare eur, vessel. route id values include: R1-A, R1-B, R2-A, R2-B, R3-A, R3-B, R4-A, R4-B,...
- `0.43` routes_timetable.csv: route_id: R1-B; origin: Saltwick; destination: Port Ellery; departure_time: 12:00; duration_min: 45; adult_fare_eur: 14.50; child_fare_eur: 7.25; vessel: MV Kestrel Dawn route_id: R1-B; origin: Saltwick; destination: Por...

## departure times: partial

LLM: The provided CSV table contains a specific departure time for a route, which directly answers the question about departure times. Quote: "route_id: R2-B; origin: Gannet Isle; destination: Port Ellery; departure_time: 12:15; duration_min: 70; adult_fare_eur: 21.00; child_fare_eur: 10.50; vessel: MV Sea Lark"

- `0.46` passenger_guide.md | Routes and seasons: ## Routes and seasons Harrowmere runs five routes: - **R1** Port Ellery – Saltwick, 45 minutes, three departures each way per day. - **R2** Port Ellery – Gannet Isle, 70 minutes, two departures each way per day. - **R3**...
- `0.44` operations_handbook.md | Rest periods: ### Rest periods Crew members must have at least 10 hours of rest in any 24-hour period, of which at least 6 hours must be continuous. No crew member may be rostered for more than 4 consecutive days on the exposed routes...
- `0.43` routes_timetable.csv: Table routes_timetable.csv (20 rows). Columns: route id, origin, destination, departure time, duration min, adult fare eur, child fare eur, vessel. route id values include: R1-A, R1-B, R2-A, R2-B, R3-A, R3-B, R4-A, R4-B,...

## fares: supported

LLM: The quote provides a specific fare for an adult single ticket from Port Ellery to Saltwick, which is a concrete fact about fares. Quote: "For example, an adult single from Port Ellery to Saltwick costs 14.50 EUR and a child single on the same route costs 7.25 EUR."

- `0.47` passenger_guide.md | Tickets and fares: - **Children** aged 4 to 15 travel at the child fare, which is half of the adult fare. - **Infants** under 4 travel free but must still be given a zero-fare ticket so that they are counted on board. - **Seniors** aged 65...
- `0.43` passenger_guide.md | Tickets and fares: ## Tickets and fares Tickets can be bought online, at the terminal ticket office, or from the ticket machine at each terminal. Ticket offices open 45 minutes before the first departure of the day. Tickets bought on board...
- `0.39` operations_handbook.md | 1. The fleet: ## 1. The fleet Harrowmere operates four passenger vessels. Passenger capacities below are the certified maximums and must never be exceeded, including infants carried in arms.

## luggage limits: supported

LLM: The quote directly states that mobility aids are always carried free and do not count towards the luggage limit, providing a concrete fact about luggage limits for passengers with mobility needs. Quote: "Prams and pushchairs are carried free and do not count towards the luggage limit. Mobility aids such as wheelchairs and walking frames are always carried free."

- `0.64` passenger_guide.md | Luggage: Prams and pushchairs are carried free and do not count towards the luggage limit. Mobility aids such as wheelchairs and walking frames are always carried free. Dangerous goods are not allowed. This includes fuel cans, ga...
- `0.55` passenger_guide.md | Luggage: ## Luggage Each passenger may bring: - one large item of luggage up to 23 kg and no larger than 80 x 55 x 35 cm, stored in the luggage rack on the main deck, and - one small hand item up to 7 kg, kept with you. Extra lar...
- `0.42` operations_handbook.md | 1. The fleet: ## 1. The fleet Harrowmere operates four passenger vessels. Passenger capacities below are the certified maximums and must never be exceeded, including infants carried in arms.

## boarding procedures: supported

LLM: The quote provides a specific time when boarding closes, which is relevant to the topic of boarding procedures. Quote: "Boarding opens 30 minutes before departure and closes 10 minutes before departure. Passengers who arrive after boarding has closed will not be allowed on board, even if the vessel is still at the quay"

- `0.53` passenger_guide.md | Check-in and boarding: ## Check-in and boarding Boarding opens 30 minutes before departure and closes 10 minutes before departure. Passengers who arrive after boarding has closed will not be allowed on board, even if the vessel is still at the...
- `0.44` operations_handbook.md | 2. Crew roles and the daily routine: ## 2. Crew roles and the daily routine Every sailing has a master, who has final authority over the vessel, and a chief officer, who is responsible for passenger safety and the muster list. Deckhands handle mooring lines...
- `0.43` operations_handbook.md | 8. New crew induction: ## 8. New crew induction New crew members complete a 5-day induction before they are counted in the safe crew number. The induction covers this handbook, the vessel familiarisation tour, fire-fighting equipment, liferaft...

## accessibility: partial

LLM: The quote provides specific information about step-free access and the presence of an accessible toilet on all four vessels. Quote: "All four vessels have step-free access from the gangway to the main deck, and an accessible toilet on the main deck."

- `0.37` passenger_guide.md | Accessibility: ## Accessibility All four vessels have step-free access from the gangway to the main deck, and an accessible toilet on the main deck. MV Kestrel Dawn and MV Sea Lark have two wheelchair spaces each in the forward saloon;...
- `0.21` operations_handbook.md | 7. Incident reporting: ## 7. Incident reporting Every incident, near miss or injury is reported on form HCF-IR3 before the end of the shift in which it happened. Injuries to passengers are also reported by phone to the Marine Operations Office...
- `0.18` operations_handbook.md | Pre-departure checklist: ### Pre-departure checklist The pre-departure checklist (form HCF-PD1) is completed by the chief officer before every sailing, not only the first sailing of the day. It covers: 1. Gangway secured and its safety net in pl...

## changing or refunding tickets: supported

LLM: The quote provides specific details about ticket changes, including the conditions under which changes are free or require a fee. Quote: "Cancelled by you 24 hours or more before departure: full refund. - Cancelled by you between 2 and 24 hours before departure: 50 percent refund. - Cancelled by you less than 2 hours before departure, o"

- `0.54` passenger_guide.md | Changes, cancellations and refunds: ## Changes, cancellations and refunds You may change or cancel your ticket depending on how far ahead you do it: - **Cancelled by you 24 hours or more before departure**: full refund. - **Cancelled by you between 2 and 2...
- `0.49` passenger_guide.md | Changes, cancellations and refunds: If Harrowmere cancels a sailing, for weather or for any other reason, you can choose either a full refund or free rebooking onto any sailing on the same route within 30 days. A sailing delayed by more than 2 hours is tre...
- `0.27` passenger_guide.md | Tickets and fares: - **Children** aged 4 to 15 travel at the child fare, which is half of the adult fare. - **Infants** under 4 travel free but must still be given a zero-fare ticket so that they are counted on board. - **Seniors** aged 65...

## safety drills: supported

LLM: The quote provides information about the mandatory nature of drills and their recording in the drill log on the bridge, which is relevant to the topic of safety drills. Quote: "Drills are mandatory and are recorded in the drill log kept on the bridge of each vessel."

- `0.56` operations_handbook.md | 3. Safety drills: ## 3. Safety drills Drills are mandatory and are recorded in the drill log kept on the bridge of each vessel. Missing a drill is a reportable non-conformity.
- `0.42` operations_handbook.md | 3. Safety drills: - **Fire drill**: weekly, every Monday before the first sailing of the day. The crew must have a hose running at the simulated fire location within 3 minutes of the alarm. - **Abandon-ship drill**: every 14 days. All cre...
- `0.30` operations_handbook.md | 3. Safety drills: The safety announcement is made before every departure, within the first 5 minutes after casting off. It explains the location of lifejackets, the muster stations, and the meaning of the general alarm: seven short blasts...

## weather cancellation rules: supported

LLM: The provided excerpts contain specific cancellation thresholds for wind speed, waves, and visibility, which directly answer questions about weather cancellation rules. Quote: "The cancellation thresholds are: - **Wind**: if the sustained wind speed is 35 knots or more, all routes are cancelled. If gusts reach 45 knots, sailings already at sea continue to the nearest termina"

- `0.58` operations_handbook.md | 4. Weather and cancellation rules: ## 4. Weather and cancellation rules The duty master decides whether a sailing goes ahead. The decision is made 90 minutes before the scheduled departure, using the forecast from the coastal weather service and the readi...
- `0.52` operations_handbook.md | 4. Weather and cancellation rules: The cancellation thresholds are: - **Wind**: if the sustained wind speed is 35 knots or more, all routes are cancelled. If gusts reach 45 knots, sailings already at sea continue to the nearest terminal rather than their ...
- `0.50` operations_handbook.md | 4. Weather and cancellation rules: A sailing delayed by more than 2 hours for weather counts as cancelled for refund purposes. The master may always cancel for safety even when no threshold is reached; such a decision does not need approval from shore. Wh...

## bunkering and maintenance intervals: supported

LLM: The quote provides specific information about the timing and location for fuel bunkering at Port Ellery. Quote: "Fuel is taken on (bunkered) only at Port Ellery, at the fuel berth on the east quay, between 05:00 and 06:15 or after the last sailing of the day."

- `0.52` operations_handbook.md | 5. Fuel and bunkering: ## 5. Fuel and bunkering All vessels run on marine gas oil. Fuel is taken on (bunkered) only at Port Ellery, at the fuel berth on the east quay, between 05:00 and 06:15 or after the last sailing of the day. - A vessel mu...
- `0.45` operations_handbook.md | 6. Maintenance overview: ## 6. Maintenance overview Day-to-day maintenance is planned by the Technical Superintendent at Port Ellery. Detailed intervals are kept in the maintenance notes; the main rules for crew are: - The main engines are inspe...
- `0.44` operations_handbook.md | 3. Safety drills: - **Fire drill**: weekly, every Monday before the first sailing of the day. The crew must have a hose running at the simulated fire location within 3 minutes of the alarm. - **Abandon-ship drill**: every 14 days. All cre...

## crew pay rates: unsupported

LLM: LLM check skipped: key topic terms absent from evidence: pay, rates

- `0.37` operations_handbook.md | Rest periods: ### Rest periods Crew members must have at least 10 hours of rest in any 24-hour period, of which at least 6 hours must be continuous. No crew member may be rostered for more than 4 consecutive days on the exposed routes...
- `0.34` operations_handbook.md | 8. New crew induction: ## 8. New crew induction New crew members complete a 5-day induction before they are counted in the safe crew number. The induction covers this handbook, the vessel familiarisation tour, fire-fighting equipment, liferaft...
- `0.33` passenger_guide.md | Changes, cancellations and refunds: ## Changes, cancellations and refunds You may change or cancel your ticket depending on how far ahead you do it: - **Cancelled by you 24 hours or more before departure**: full refund. - **Cancelled by you between 2 and 2...

## overtime rules: unsupported

LLM: LLM check skipped: key topic terms absent from evidence: overtime

- `0.38` operations_handbook.md | Rest periods: ### Rest periods Crew members must have at least 10 hours of rest in any 24-hour period, of which at least 6 hours must be continuous. No crew member may be rostered for more than 4 consecutive days on the exposed routes...
- `0.29` operations_handbook.md | 4. Weather and cancellation rules: ## 4. Weather and cancellation rules The duty master decides whether a sailing goes ahead. The decision is made 90 minutes before the scheduled departure, using the forecast from the coastal weather service and the readi...
- `0.29` operations_handbook.md | 6. Maintenance overview: ## 6. Maintenance overview Day-to-day maintenance is planned by the Technical Superintendent at Port Ellery. Detailed intervals are kept in the maintenance notes; the main rules for crew are: - The main engines are inspe...

## travelling with pets: supported

LLM: The quote provides information about the maximum number of pets a passenger can bring, which directly addresses the question about bringing more than 2 pets. Quote: "Dogs and cats are welcome on all routes. Each passenger may bring a maximum of 2 pets."

- `0.62` passenger_guide.md | Travelling with pets: ## Travelling with pets Dogs and cats are welcome on all routes. Each passenger may bring a maximum of 2 pets. - Dogs must be kept on a lead no longer than 1.5 metres at all times on board and in the terminals. - Cats an...
- `0.23` passenger_guide.md | Luggage: ## Luggage Each passenger may bring: - one large item of luggage up to 23 kg and no larger than 80 x 55 x 35 cm, stored in the luggage rack on the main deck, and - one small hand item up to 7 kg, kept with you. Extra lar...
- `0.21` passenger_guide.md | Accessibility: ## Accessibility All four vessels have step-free access from the gangway to the main deck, and an accessible toilet on the main deck. MV Kestrel Dawn and MV Sea Lark have two wheelchair spaces each in the forward saloon;...
