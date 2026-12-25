# Decisions

## Sprint 1: core and tools (25 December 2026)
- **Agents pick options, they do not write prices.** An offer points at a catalogue option, and Python builds the change. Cost, delay and value lost are recomputed from the combined trip, so nothing is trusted or counted twice.
- **The reserve can be spent on a repair, with a warning.** A repair may lower the hotel by one level only, because the loss formula treats bigger drops as free.
- **Routing rule for Sprint 3:** also call Hotel and Itinerary when an over-budget transport offer could beat the best valid one. Otherwise the bus (loss 5) would hide the flight without the boat tour (loss 2).
- **SQLite, no Tavily, and Chennai from the start**, because Rameswaram has no airport and flights need a realistic route. A missing origin will be an editable assumption from `DEFAULT_ORIGIN_IATA`.
- **City data comes only from official pages.** Anything they do not state is null. Weather replay is a real Open-Meteo recording; the sample flights are hand-written and labelled simulated.
- **AeroDataBox replaces Aviationstack** (this overrides the build prompt). It has a published format, looks up a flight by date, reports cancellations and allows about 200 checks a month on the free plan, against 100. Its stated live coverage for India is only 38%, so we show when a flight has timetable data only. Replies may be kept for 7 days, so recordings expire and are never committed.
