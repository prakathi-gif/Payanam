# Decisions

## Sprint 1: core and tools (25 December 2026)
- **Agents pick options, they do not write prices.** An offer points at a catalogue option, and Python builds the change. Cost, delay and value lost are recomputed from the combined trip, so nothing is trusted or counted twice.
- **The reserve can be spent on a repair, with a warning.** A repair may lower the hotel by one level only, because the loss formula treats bigger drops as free.
- **Routing rule for Sprint 3:** also call Hotel and Itinerary when an over-budget transport offer could beat the best valid one. Otherwise the bus (loss 5) would hide the flight without the boat tour (loss 2).
- **SQLite, no Tavily, and Chennai from the start**, because Rameswaram has no airport and flights need a realistic route. A missing origin will be an editable assumption from `DEFAULT_ORIGIN_IATA`.
- **City data comes only from official pages.** Anything they do not state is null. Weather replay is a real Open-Meteo recording; the sample flights are hand-written and labelled simulated.
- **AeroDataBox replaces Aviationstack** (this overrides the build prompt). It has a published format, looks up a flight by date, reports cancellations and allows about 200 checks a month on the free plan, against 100. Its stated live coverage for India is only 38%, so we show when a flight has timetable data only. Replies may be kept for 7 days, so recordings expire and are never committed.

## Sprint 2: baseline and planning
- **Python prepares the options and the model picks from them.** Each agent needs one short call, which fits Groq's 100 calls a day, and it cannot name anything that does not exist.
- **Plain rules stand in for the model** in replay mode, in tests and when a call fails. The interface says when no model is used.
- **"Cheapest sensible transport"** values each daylight hour at the destination at Rs 60 per person. This is our own assumption.
- **No separate model for Ollama was downloaded,** because the laptop has too little free memory. The provider supports one.
- **The TripTide data was not public,** so the adapter follows the records printed in the paper.

## Sprint 3: repair and safety
- **Runs are saved after every step as plain JSON,** so a paused or crashed repair continues after a restart. A version check stops an old repair from overwriting a newer trip.
- **Recovery touches as little as possible:** a crashed agent is retried alone, a broken rule goes to the agent that owns it, and a wrong ride redoes only what depends on it.
- **A rejection asks every agent for new ideas once** before asking the user to loosen a rule.
- **LangGraph is pinned to 1.3.1.** Newer versions need a file that Windows Application Control blocked on this laptop.

## Sprint 4: app
- **The page asks the server for updates twice a second** while agents work. It is simpler to explain than a live connection, and it survives a restart.
- **Mantine** provides accessible components, so there is no custom design system.
- **The server has no login,** so it listens only on this computer.

## Sprint 5: results and finish
- **The risk score uses our own delay assumptions,** because we found no source to cite. It is no longer shown in the interface.
- **Telegram uses the same web API as the browser,** answers only one chat, and no agent can use it.
- **Worldwide trips use open data with labelled estimates.** We found no free source of real timetables, fares or room prices. Routes come from OpenFlights (2014), fares from distance, and hotel ranges from World Bank price levels.
- **A direct flight always comes first.** Routes with changes are planned only without one, but they stay available as repairs when a flight is cancelled.
- **Times are kept local to each city and compared in UTC,** so a flight that lands "before" it leaves is still handled correctly.
- **The evaluation runs on the code it started with** (commit ad93d1b), so the worldwide changes could not affect the comparison.
- **When nothing fits, the exact reason is shown.** The smallest budget gap comes from combinations where only the budget failed, so adding that amount is known to work.
- **Travel styles set the loss weights.** Business protects arrival time, Budget protects the sights, Family protects the hotel and arrival. The numbers are our own assumptions.
- **A trade-off question is asked only when it matters:** two valid fixes within 2 loss points that give up different things. It is asked once per repair.
- **There is no confidence score.** Any single number would be invented, so the plan lists where each price came from instead.
- **A live fare source can replace the estimates in one place:** the `search_transport` and `find_routes` tools in the travel-data server. The agents, Coordinator and Verifier would not change.
- **fpdf2 and tzdata were added** for the PDF and for time zones on Windows.
- **Kochi has no opening hours,** because the official pages we could read do not state them.
- **Photos are decoration only.** They come from Wikimedia Commons, keep their author and licence, are stored apart from the place data, and never affect a plan. Without internet the app still works, with coloured tiles instead.
- **Two open fonts were added** (Catamaran and Mukta Malar), because both cover English and Tamil.
- **You pick the first and last day, and we count the days, up to 90.** Above 21 days we add advice about visas, rest and money, but never refuse.
- **A long trip is planned and checked as a whole, then shown route first and week by week.** The budget and the hotel nights can only be checked on the complete trip, and planning all of it takes seconds because Python does it.
- **Travel days are counted apart from full days to explore.** A stay with more days than known sights gets free days, and we never invent sights to fill them.
- **Every trip has two main plans and a cheapest one.** Business class with a normal hotel, or normal tickets with a luxury hotel and good restaurants. Only seats, hotel level and food differ, so the days and visits stay the same.
- **Better seats and food are our own assumptions.** Business class is 3.5 times a normal flight and first class 2.5 times a normal train. Food is shown as extra and is not in the total.
- **Choosing a plan above the budget raises the budget,** by the amount shown on its card, with 10% to spare for repairs.
- **Names are real, prices are typical.** Hotel names come from OpenStreetMap and airlines from OpenFlights (2014). Airlines we know have closed were removed by hand. No free source gives the price of one hotel or flight, so we show a range and never a price per name.
- **Weak points and History left the interface.** The choice of plans took their place. The versions are still saved, because repairs need them.
- **A hotel can only be cancelled when no night is left there.** The Verifier used to allow a cheaper repair without a bed. The evaluation runs on the older code, which still has this gap: it affects one of the 15 trips reported in the README.
- **A fix that only adds pointless changes to a better one is hidden,** so "Reject, show another" gives a really different idea.
- **Movement is gentle.** The start page photos change every six seconds, tickets move only when you scroll, and everything stays still if the computer is set to reduce motion. There is no pause button, by choice. It is plain CSS, with no animation library.
- **Each visit shows one short line.** It is a short Wikipedia sentence when the place is special, such as the oldest or largest of its kind, or else one thing to eat or buy in the city. The sentence is picked by code, so no model can invent it. Food and shopping ideas come from our own list and are never repeated in one trip. When a long stay uses up the list, the place shows its Wikipedia sentence, cut to two lines, or else a simple tip. Longer facts were tried first and made the page heavy.
- **The public website uses a cookie, not a login.** Every route that touches a trip gets the server through one function, which checks the owner, so a new route cannot forget it. A test calls every route as a stranger and expects "not found". The AI model is off there, so strangers cannot use up the free quota.
- **Clear words about transport beat the model.** "By train" or "no flight" is read by plain rules, also when a model reads the rest, because missing it breaks a clear wish. A budget we guessed is worked out again when the trip changes, but a typed one never changes by itself.
- **One box to change a trip.** All common choices are visible on the plan page, and changes wait for one "Update my plan" button, so the plan is made once and not after every tap. A plan cannot be approved while changes are waiting. A removed place is also kept out of later repairs.
- **Home cities have two lists of places.** A few sights checked by hand come first, and 90 more from Wikidata (`data/world/home_places.json`) fill longer stays. They are in a separate file so the running evaluation, which started without them, stays fair.
