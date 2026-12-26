# Payanam

Most AI planners make trips. Payanam repairs them when things go wrong.

Payanam (Tamil for "journey") plans trips of 1 to 90 days between cities anywhere in the world, from a plain request. It shows direct flights, or the best routes with changes when there is none, typical hotel prices with real airline and hotel names to look up, and a day-by-day plan you can download as a PDF. You choose between two main plans, business class with a normal hotel, or normal tickets with a luxury hotel and good food, or the lowest price. It is for planning only and never books anything. If a flight is cancelled, a place closes or the weather turns, its agents make offers over one shared budget, and the system picks the valid fix that costs the traveller least. You always decide.

![Payanam plans a trip to Paris, then repairs it after a cancelled flight](docs/demo.gif)

[Watch the demo as a video](docs/demo.mp4). It was recorded in replay mode, without the AI model, and has captions but no sound.

![The Payanam start page](docs/screenshots/1-ask.png)

![A cancelled flight to Paris and the best fix](docs/screenshots/9-world-repair.png)

[More screenshots](docs/screenshots/README.md)

## The problem

Most AI planners stop once the itinerary is made. One cancelled train can break the hotel check-in, the visits and the budget, and the traveller has to fix it all by hand.

## Run it

You need Python 3.12 or newer and Node 20 or newer. These commands are for PowerShell; on macOS or Linux use `.venv/bin/python`.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e "backend[dev]"
copy .env.example .env
cd frontend; npm install; npm run build; cd ..
.venv\Scripts\python -m payanam.api.main
```

Open http://127.0.0.1:8000. No key is needed: replay mode uses saved and simulated data, and plain Python rules stand in for the model. Run `curl http://127.0.0.1:8000/api/status` to see which mode is on.

To use a real model, set `LLM_PROVIDER=groq` and `GROQ_API_KEY` in `.env`. For live weather and flight status as well, set `MODE=live`.

| Command (after `.venv\Scripts\python -m`) | What it does |
|---|---|
| `pytest backend` | Runs all tests. They never use the network or any quota |
| `payanam.scenario` | Prints the cancelled-train example, with every combination |
| `payanam.evaluation run india` | Shows the cost of the evaluation, or continues it |
| `payanam.telegram_bot` | Sends repairs to your phone |

The API is described at http://127.0.0.1:8000/docs while the server runs.

## Architecture

```mermaid
flowchart TD
  U[Traveller: web or Telegram] --> API[FastAPI]
  API --> P[Planning graph]
  API --> R[Repair graph]
  P --> AG
  R --> S[Supervisor: who is needed?]
  S --> AG[Transport, Hotel and Itinerary agents]
  AG -->|allow-listed tools| M[MCP servers: flights, weather, travel-data]
  AG -->|structured offers| C[Coordinator: tries every combination]
  C --> V[Verifier: checks every rule]
  V -->|which rule broke, and whose job it is| S
  V -->|valid| H[You accept or reject]
  H -->|accepted| DB[(SQLite: trips and history)]
  P -.after every step.-> K[(SQLite: checkpoints)]
  R -.after every step.-> K
```

Only the agents use a language model. The Supervisor, Coordinator and Verifier are plain Python.

## How negotiation works

1. The dependency graph finds everything that depends on the broken item.
2. The Supervisor calls the agent that owns it, then any agent that could rescue a better offer.
3. Python prepares the possible fixes from real tool results. Each agent picks 1 to 3 of them as offers, so it cannot invent a price or a place.
4. The Coordinator tries every combination of one offer per agent, and the Verifier rejects those that break a rule.
5. The lowest loss wins:

```
loss = 5 * share of visits lost + 3 * hotel level dropped + 4 * (hours late / 10, at most 1)
```

6. If nothing fits, the agents hear the exact reason, such as "1,500 over budget". After 3 rounds, Payanam says why nothing fits, gives the exact budget gap if money alone would fix it, and asks you what to loosen.

When two fixes are almost equally good but give up different things, Payanam asks which you prefer. Your travel style (balanced, business, budget or family) sets the weights in the loss.

**Example.** The budget is 15,000 and the train is cancelled. A flight alone is 1,500 over budget. The flight without the boat tour loses 2, the flight with a simpler hotel loses 3, and a late bus loses 5. The first one wins. If visits matter twice as much, the simpler hotel wins instead.

## Results

**The evaluation has not been run yet**, so there are no results to report. It compares A (one model call), B (agents without negotiation) and C (full Payanam). See [evaluation/README.md](evaluation/README.md). When it has run, the table is in `evaluation/RESULTS.md`.

## How it extends TripTide

| Limit of TripTide | What Payanam does |
|---|---|
| Each plan is revised once | Repairs several disruptions in a row on a saved trip |
| Fixes can miss dependent activities | A dependency graph finds them |
| Some fixes are cosmetic | A Python verifier rejects them |
| Synthetic disruptions | Can also check live weather and flight status |
| One model does the planning | Specialised agents with structured negotiation |

## What is real and what is simulated

| Data | Status |
|---|---|
| Cities, airports and sights | Real open data: GeoNames, OpenFlights and Wikidata |
| Which airports have a direct flight | Real, but from 2014, so a route may have changed |
| Road distance and driving time | Real: OpenStreetMap data through OSRM |
| Flight and road times, fares, hotel price ranges | Our estimates, from distance and World Bank price levels |
| Weather | Real: Open-Meteo, live or recorded |
| Flight status | Live code for AeroDataBox, tested only with made-up replies so far |
| Trains, buses, flights, hotels and prices between our five home cities | Simulated |
| Opening hours and fees | For the five home cities, from official pages where found, not yet verified by hand. Unknown everywhere else |
| Airline names | Real, from the 2014 list, without airlines we know have closed. They may not fly that route now |
| Hotel names and stars | Real, from OpenStreetMap. The price is a typical range for that level, not the price of that hotel |
| Facts about each place | Real: one sentence from its Wikipedia article |
| What to eat and buy in a city | Our own list of well-known things for 29 cities, not checked against a source |
| Business class, first class and food costs | Our own assumptions: 3.5 times a normal flight, 2.5 times a normal train |

## Limitations

- Trips of up to 90 days and 5 cities. Long stays can have more days than known sights, so some days are left free.  The five home cities (Chennai, Coimbatore, Kochi, Madurai and Rameswaram) have hand-collected data.
- Flight links are from 2014, and no free source gives timetables or real fares. Departure times are examples.
- One travel style applies to the whole group. Different wishes inside a group are not balanced.
- Changing planes is always given 2 hours. Mobility needs are noted, but not checked.
- Trains outside the home cities are not covered. Visas, food, local travel and insurance are not in the total.
- A city we have not saved needs the internet the first time. 24 popular cities are included. Hotel names may be missing for smaller places.
- The evaluation covers trips between the home cities only, not worldwide trips.
- Many opening hours and fees are unknown, so the plan warns you about them.
- Visits are assumed to take 90 minutes, and city travel 20 km/h.
- There is no food, accessibility or child-specific data. Payanam says so when you ask for it.
- There is no login. The server listens only on your own computer.
- Worldwide requests have been tested with the plain rules only, not with the Groq model.
- Langfuse tracing, the Telegram bot and live AeroDataBox checks have not been tried with real accounts.
- The TripTide data was not public when this was built, so its adapter is untested on real records.

## Credits

- *TripTide: A Benchmark for Adaptive Travel Planning under Disruptions*, Findings of ACL 2026. [Paper](https://aclanthology.org/2026.findings-acl.2002.pdf)
- [Weather data by Open-Meteo.com](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We select daily values and add our own "bad weather" flag.
- [Flight data by AeroDataBox](https://aerodatabox.com/)
- Cities: [GeoNames](https://www.geonames.org/), CC BY 4.0. Flight links and airline names: [OpenFlights](https://openflights.org/data), ODbL. Sights: [Wikidata](https://www.wikidata.org/), CC0. Hotel names and roads (through [OSRM](https://project-osrm.org/)): data from [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL. Price levels: [World Bank](https://data.worldbank.org/), CC BY 4.0. We select and shorten this data.
- Facts about places: [Wikipedia](https://en.wikipedia.org/), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), one sentence each with a link to the article. We remove text in brackets.
- Photos: [Wikimedia Commons](https://commons.wikimedia.org/), each under its own free licence. The author, licence and link are on the Credits page of the app and stored in `data/world/photos.json` and `frontend/src/ideas.json`. We resize and crop them. The start page photo is the Pamban Bridge by IM3847, CC BY-SA 4.0, and the screenshots above include these photos.
- Fonts: Catamaran and Mukta Malar, SIL Open Font License. Icons: Google Material Icons, Apache 2.0.
- The sources for each place are listed in [docs/CITY_DATA_CHECKLIST.md](docs/CITY_DATA_CHECKLIST.md)
