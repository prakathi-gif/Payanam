# Payanam

**A multi-agent travel planner that repairs a trip when something goes wrong.**

Most AI planners stop once the itinerary is made. Payanam (Tamil for "journey") plans a trip between cities anywhere in the world. When a flight is cancelled, a place closes or the weather turns, its agents find the valid fix that costs the traveller least. You always decide, and nothing is ever booked.

![Payanam plans a trip to Paris, then repairs it after a cancelled flight](docs/demo.gif)

[Watch the video](docs/demo.mp4) (captions, no sound). It was recorded in replay mode, without the AI model.

## What makes Payanam different

| | A typical AI trip planner | Payanam |
|---|---|---|
| **When plans break** | Stops at the itinerary, or starts again | Repairs the saved trip and keeps as much of it as it can, again and again |
| **Agents** | One model writes the whole answer | Transport, Hotel and Itinerary agents **negotiate** over one shared budget |
| **Who decides** | The model picks | Python tries every combination of offers and picks the one that **costs you least** |
| **Wrong answers** | Can invent prices or break the budget | Agents choose only from real tool results, and a **Verifier** checks every rule |
| **Knock-on effects** | Easy to miss | A **dependency graph** finds every hotel and visit that a cancelled ride affects |
| **When nothing fits** | Vague, or a plan that does not work | Says which rule broke, gives the exact budget gap when money would fix it, and asks what to loosen |
| **Honesty** | Guesses look like facts | Estimates are labelled, and unknown opening hours and fees are listed for you to check |
| **Control** | May act for you | You approve every plan and fix. Nothing is ever booked |

We also tested the idea instead of only claiming it: the same trips were repaired by one model call, by agents without negotiation, and by full Payanam. See the [results](#results).

## Features

- **Plan in plain words:** trips of 1 to 90 days, with up to 5 cities anywhere in the world.
- **Compare three plans:** comfortable flights, a luxury stay, or the lowest price, with real airline and hotel names to look up.
- **Repair a trip:** cancelled or late rides, closed places and bad weather, with the old and new plan side by side.
- **Choose what matters:** visits, hotel or time. Reject a fix to see the next best one, or preview a "what if".
- **Stop and continue:** progress is saved after every step, so a repair waiting for you survives a restart.
- **Enjoy the trip:** a photo for each day, and something to eat, buy or know near each place.
- **Take it with you:** download the day-by-day plan as a PDF.

![A cancelled flight and the best fix](docs/screenshots/repair.png)

## Quick start

You need Python 3.12+ and Node 20+. These commands are for PowerShell; on macOS or Linux use `.venv/bin/python`.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e "backend[dev]"
copy .env.example .env
cd frontend; npm install; npm run build; cd ..
.venv\Scripts\python -m payanam.api.main
```

Open http://127.0.0.1:8000. No key is needed: by default, saved data and plain Python rules stand in for live services and the model. To use a real model, set `LLM_PROVIDER=groq` and `GROQ_API_KEY` in `.env`. Set `MODE=live` for live weather and flight status.

Run the tests with `.venv\Scripts\python -m pytest backend`. They never use the network or any quota.

## How it works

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

1. A dependency graph finds everything the disruption affects.
2. Each agent offers 1 to 3 fixes, chosen from real tool results.
3. The Coordinator tries every combination, and the Verifier rejects those that break a rule.
4. The fix with the lowest loss wins. Loss counts lost visits, a simpler hotel and late arrival, weighted by your travel style.
5. If nothing fits, the agents hear why and try again, up to 3 rounds. Then Payanam asks you what to loosen.

**Built with** Python, FastAPI, LangGraph, MCP, Pydantic, SQLite, React and Mantine. The design choices are explained in [DECISIONS.md](docs/DECISIONS.md).

## Results

Partial results: 15 of 24 planned trips, each with 2 or 3 disruptions in a row, using `openai/gpt-oss-120b`. The free model limit did not allow the rest in time.

| Version | Trips fully repaired | Missed linked items | Budget violations | Plan kept | Loss per valid repair | Model calls per trip |
|---|---|---|---|---|---|---|
| A: one model call | 4 of 15 (27%) | 13 | 0 | 75% | 2.86 | 1.9 |
| B: agents, no negotiation | 9 of 15 (60%) | 14 | 0 | 74% | 1.45 | 3.7 |
| **C: full Payanam** | **14 of 15 (93%)** | **0** | 0 | 81% | 0.98 | 4.1 |

Lower loss is better. Keep in mind:

- One of C's 14 passes would fail under a hotel rule we added later, which makes it 13 of 15 (87%).
- The sample is small, and we wrote the trips ourselves. They cover only our five home cities in South India.
- C is built to minimise the same loss that we report.
- With plain rules instead of a model, C passed all 24 trips under the older check, so the model shows no advantage on this set.

See the [full results](evaluation/RESULTS.md) and the [method](evaluation/README.md).

## Good to know

- Flight times, fares and hotel prices are **estimates**. Trains, buses and prices between the five home cities are **simulated**.
- Airline and hotel names are real, but flight routes are from 2014 and may have changed.
- Worldwide trips have been tested with plain rules only, not with the model.

[Data sources, all limitations and full credits](docs/DETAILS.md)

## Credits

Inspired by [TripTide](https://aclanthology.org/2026.findings-acl.2002.pdf) (Findings of ACL 2026). Data from GeoNames, OpenFlights, Wikidata, OpenStreetMap contributors, World Bank, [Open-Meteo](https://open-meteo.com/), [AeroDataBox](https://aerodatabox.com/) and Wikipedia. Photos from Wikimedia Commons. Licences and authors are in the [full credits](docs/DETAILS.md#credits) and on the app's Credits page.
