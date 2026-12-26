# Payanam

Most AI planners make trips. Payanam repairs them when things go wrong.

Payanam (Tamil for "journey") plans trips of 1 to 3 days in South India from a plain request. If a train is cancelled, a place closes or the weather turns, its agents make offers over one shared budget, and the system picks the valid fix that costs the traveller least. You always decide.

> **Demo GIF:** not recorded yet. Follow [docs/DEMO.md](docs/DEMO.md) and put the file at `docs/demo.gif`.

![A cancelled train and the best fix](docs/screenshots/5-repair.png)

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

Open http://127.0.0.1:8000. No key is needed: replay mode uses saved and simulated data, and plain Python rules stand in for the model. The header always shows which mode is on.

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

6. If nothing fits, the agents hear the exact reason, such as "1,500 over budget". After 3 rounds, Payanam asks you what to loosen.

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
| Weather | Real: Open-Meteo, live or recorded |
| Flight status | Live code for AeroDataBox, tested only with made-up replies so far |
| Trains, buses, flights, hotels, prices | Simulated |
| Opening hours, fees, places | From official pages where found, not yet verified by hand. Unknown values stay unknown |
| Delay chances in "Weak points" | Our own assumptions |

## Limitations

- Five cities, and trips of up to 3 days.
- Many opening hours and fees are unknown, so the plan warns you about them.
- Visits are assumed to take 90 minutes, and city travel 20 km/h.
- There is no food, accessibility or child-specific data. Payanam says so when you ask for it.
- There is no login. The server listens only on your own computer.
- Langfuse tracing, the Telegram bot and live AeroDataBox checks have not been tried with real accounts.
- The TripTide data was not public when this was built, so its adapter is untested on real records.

## Credits

- *TripTide: A Benchmark for Adaptive Travel Planning under Disruptions*, Findings of ACL 2026. [Paper](https://aclanthology.org/2026.findings-acl.2002.pdf)
- [Weather data by Open-Meteo.com](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We select daily values and add our own "bad weather" flag.
- [Flight data by AeroDataBox](https://aerodatabox.com/)
- The sources for each place are listed in [docs/CITY_DATA_CHECKLIST.md](docs/CITY_DATA_CHECKLIST.md)
