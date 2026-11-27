Spec for the deterministic parts catalogue (scripts/synthesize_demo_docs.py, seed 20261127):
160 rows; columns part_number, description, category, supplier, unit_price_eur, lead_time_days,
stock_qty, min_order_qty. Categories and their supplier: main engine and auxiliary engine -> Baltic
Marine Parts; pumps, valves, HVAC -> Nordhavn Engineering; electrical, navigation -> Kestrel
Industrial; deck, safety -> Portside Spares. Part numbers are a 3-letter category code plus a
4-digit number. Descriptions combine a component and a size/rating. Prices, lead times (2-60 days)
and stock (0-120) are drawn from per-category ranges; about 15% of rows have zero stock.
