<div align="center">

<img src="docs/payanam-logo.webp" alt="Payanam" width="460">

# Payanam

**Plans change. Your trip goes on.**

A multi-agent travel planner that repairs a trip when something goes wrong.

![Python 3.12+](https://img.shields.io/badge/Python-3.12+-0b6477?logo=python&logoColor=white) ![LangGraph agents](https://img.shields.io/badge/LangGraph-agents-0b6477) ![MCP 3 servers](https://img.shields.io/badge/MCP-3_servers-0b6477) ![React 19](https://img.shields.io/badge/React-19-0b6477?logo=react&logoColor=white) ![Tests 229 passed](https://img.shields.io/badge/Tests-229_passed-f5a524)

**[Try it live](https://payanam-h8aq.onrender.com)** | [Video](docs/payanam-demo.mp4) | [What is unique](#what-makes-payanam-different) | [How it works](#how-it-works) | [Results](#results) | [Quick start](#quick-start)

</div>

Most AI planners stop once the itinerary is made. Payanam (Tamil for "journey") plans a trip between cities anywhere in the world. When a flight is cancelled, a place closes or the weather turns, its agents negotiate, and the system finds the valid fix that costs the traveller least. You always decide, and nothing is ever booked. It builds on [TripTide](#the-research-behind-it), a research paper from ACL 2026.

| 88% | 0 | 5 | 229 |
|:---:|:---:|:---:|:---:|
| of test trips fully repaired, against 24% for one model call* | linked bookings missed, against 13* | points where the system stops and asks you | automatic tests |

<sub>* Partial results: 15 of 17 trips under today's rules, 16 of 17 (94%) under the rules at the time. See [Results](#results).</sub>

![Payanam plans a trip to Paris, then repairs it after a cancelled flight](docs/payanam-demo.gif)

**[Try the live site](https://payanam-h8aq.onrender.com)** or [watch the video](docs/payanam-demo.mp4) (captions, no sound). Both run without the AI model: plain rules stand in for it. The free server sleeps when nobody uses it, so the first visit can take about a minute, and saved trips are then cleared.

## The research behind it

> **Payanam is based on the research paper [TripTide: A Benchmark for Adaptive Travel Planning under Disruptions](https://aclanthology.org/2026.findings-acl.2002/)** by Priyanshu Karmakar, Soumyabrata Chaudhuri, Shubhojit Mallick, Manish Gupta, Abhik Jana and Shreya Ghosh (Findings of ACL 2026).

The paper tests how well language models revise a travel plan after a disruption, such as a cancelled ride or a closed attraction. It found that they handle disruptions less well as trips get longer.

**From the paper:** the problem, and the idea of repairing a plan while keeping what the traveller wanted. **Our own work:** the agents, the negotiation, the checker, the app and the test trips.

<details>
<summary><b>How Payanam goes further than the paper</b></summary>

| Limit of TripTide | What Payanam does |
|---|---|
| Each plan is revised once | Repairs several disruptions in a row on a saved trip |
| Fixes can miss dependent activities | A dependency graph finds them |
| Some fixes are cosmetic | A Python verifier rejects them |
| Synthetic disruptions | Can also check live weather and flight status |
| One model does the planning | Specialised agents with structured negotiation |

</details>

The TripTide data was not public when we built this, so we tested on our own trips. Our results cannot be compared with the scores in the paper.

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

## Features

- **Plan in plain words:** trips of 1 to 90 days, with up to 5 cities anywhere in the world.
- **Change anything with one tap:** transport, hotel, days, people, budget and interests are in one box, and any place can be removed or put back. If something does not fit, you get a button that makes it work.
- **Compare three plans:** comfortable flights, a luxury stay, or the lowest price, with real airline and hotel names to look up.
- **Repair a trip:** cancelled or late rides, closed places and bad weather, with the old and new plan side by side.
- **Choose what matters:** visits, hotel or time. Reject a fix to see the next best one, or preview a "what if".
- **Stop and continue:** progress is saved after every step, so a repair waiting for you survives a restart.
- **Enjoy the trip:** a photo for each day, and something to eat, buy or know near each place.
- **Take it with you:** download the day-by-day plan as a PDF.

![A cancelled flight and the best fix](docs/screenshots/best-fix.png)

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

**Put it online:** the repository includes a `Dockerfile` and a [Render](https://render.com) blueprint, `render.yaml`. With `PUBLIC=on`, each visitor gets a private cookie and can open only their own trips.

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

### The agents

| Part | Job | Uses the AI model? | Tools it may use |
|---|---|---|---|
| **Request agent** | Turns your sentence into dates, cities, budget and likes | Yes | None |
| **Disruption agent** | Works out what went wrong, from your words or a live check | Yes, for your words | Flight status, weather |
| **Transport agent** | Offers new rides | Yes | Transport search, routes, flight status |
| **Hotel agent** | Offers a different hotel, or other nights | Yes | Hotel search |
| **Itinerary agent** | Moves, swaps or drops visits | Yes | Places, weather |
| **Supervisor** | Decides which agent works next, and why | No, plain Python | Transport search, to double-check a ride |
| **Coordinator** | Tries every combination of offers and scores them | No, plain Python | None |
| **Verifier** | Checks time, budget, bookings and your rules | No, plain Python | None |

The model reads and chooses. Python calculates, checks and decides. If the model is off or fails, each agent falls back to plain rules, and the log says so.

### The Supervisor

- Calls first the agent that owns the broken item, then only the agents that could make a better fix. The others are skipped.
- After a failed round, sends the exact reason, such as "1,500 over budget", only to the agent that can solve it. It stops after 3 rounds.
- Retries a crashed agent alone, and goes on without it if it keeps failing.
- Looks up the chosen ride again before you see it. If the details were wrong, only the agents that depend on it work again.

### Human in the loop

The workflow really stops at these points, using LangGraph's `interrupt`, and waits for you. Its state is saved in SQLite, so it can wait for days or through a restart.

| When it stops | What you decide |
|---|---|
| Something important is missing | Answer a few simple questions, or let it assume and show you what it assumed |
| The plan is ready | Approve it, choose another plan, or change the details |
| Two fixes are almost equally good | Which one you prefer to give up: visits, hotel or time |
| A fix is ready | Accept it, reject it and see the next one, change what matters most, or keep the old plan |
| Nothing fits | Which rule to loosen, such as the budget |

No trip is saved or changed without your approval, and no tool can book or pay.

### One repair, step by step

A trip has a budget of ₹15,000, and the night train is cancelled. This example is simulated and is part of our tests.

1. **Find the damage.** The dependency graph marks the train, the hotel and the visits that depend on it.
2. **Collect offers.** Transport offers a flight or a late bus, Hotel offers a simpler room, and Itinerary offers to skip the boat tour.
3. **Try every combination.** There are 12. The Verifier rejects 5: the flight alone is ₹1,500 over budget, and 4 leave the cancelled train in place.
4. **Score the rest.** The lowest loss wins:

| Fix | Total | Loss | |
|---|---|---|---|
| **Flight, skip the boat tour** | ₹15,000 | **2** | **Best fix** |
| Flight, simpler hotel | ₹15,000 | 3 | Shown next if you say no |
| Late bus | ₹13,800 | 5 | |

```
loss = 5 * share of visits lost + 3 * hotel level dropped + 4 * (hours late / 10, at most 1)
```

The best fix needs two agents: the flight fits only because the Itinerary agent gives something up. If visits matter twice as much to you, the simpler hotel wins instead. Run it yourself with `.venv\Scripts\python -m payanam.scenario`.

### What is technically unusual

- **The model never does the maths.** It returns only the ids of options that Python prepared. Every price, time and score is worked out again from the trip itself.
- **Failure is information.** A rejected plan returns the broken rule, the amount and the responsible agent, so the next round is aimed and not a blind retry.
- **It can say "impossible", and why.** After 3 rounds it reports what blocked every combination, and whether money alone would fix it.
- **Your preferences are numbers you can change.** Travel style sets the weights, and the same offers are scored again without calling the model.
- **Repairs build on repairs.** Each accepted fix is a new version of the trip, and a fix based on an old version is refused.
- **It works without any AI key.** Every agent has a plain Python fallback, which is also why the tests use no quota.
- **We measured what negotiation adds.** The same trips were run with and without it.

### Safety

- Each agent has a fixed list of tools and cannot call any other.
- Agents pick from options that Python prepared, so an invented price or ride is refused.
- Outside text is marked as data, never as instructions.
- Model answers must match a strict schema, and each run has a limit on model calls.

**Built with** Python, FastAPI, LangGraph, 3 MCP servers, Pydantic, SQLite, Groq (`openai/gpt-oss-120b`), React and Mantine. The design choices are explained in [DECISIONS.md](docs/DECISIONS.md).

## Results

Partial results: 17 of 24 planned trips, each with 2 or 3 disruptions in a row, using `openai/gpt-oss-120b`. The free model limit did not allow the rest in time.

| Version | Trips fully repaired | Missed linked items | Budget violations | Plan kept | Loss per valid repair | Model calls per trip |
|---|---|---|---|---|---|---|
| A: one model call | 4 of 17 (24%) | 13 | 0 | 74% | 3.01 | 1.8 |
| B: agents, no negotiation | 11 of 17 (65%) | 14 | 0 | 73% | 1.48 | 3.6 |
| **C: full Payanam** | **16 of 17 (94%)** | **0** | 0 | 79% | 1.14 | 4.2 |

Lower loss is better. Keep in mind:

- One of C's 16 passes would fail under a hotel rule we added later, which makes it 15 of 17 (88%).
- The sample is small, and we wrote the trips ourselves. They cover only our five home cities in South India.
- C is built to minimise the same loss that we report.
- With plain rules instead of a model, C passed all 24 trips under the older check, so the model shows no advantage on this set.

See the [full results](evaluation/RESULTS.md) and the [method](evaluation/README.md).

## Good to know

- Flight times, fares and hotel prices are **estimates**. Trains, buses and prices between the five home cities are **simulated**.
- Trains to other Indian cities are **estimates** too. We know that both cities have a station, but not which trains run.
- Airline and hotel names are real, but flight routes are from 2014 and may have changed.
- Worldwide trips have been tested with plain rules only, not with the model.

[Data sources, all limitations and full credits](docs/DETAILS.md)

## Credits

Research: [TripTide](https://aclanthology.org/2026.findings-acl.2002.pdf), Karmakar et al., Findings of ACL 2026. Data from GeoNames, OpenFlights, Wikidata, OpenStreetMap contributors, World Bank, [Open-Meteo](https://open-meteo.com/), [AeroDataBox](https://aerodatabox.com/) and Wikipedia. Photos from Wikimedia Commons. Licences and authors are in the [full credits](docs/DETAILS.md#credits) and on the app's Credits page.
