# Payanam: build prompt

You are building Payanam with me, a student. This file is the full specification. Read all of it before writing code.

## How to work with me

1. Build one sprint at a time, in the order under "Build sprints". Inside a sprint, keep going without asking unless you are blocked or a choice is hard to undo. Stop at the end of each sprint.
2. At each stop, tell me: what works, the command to run it, the test results, and anything you were unsure about. Wait for me to say "next".
3. Before Sprint 1, show me a short plan and the folder structure, and list anything in this file that is unclear or contradictory.
4. Write tests with the code. Run them. Never say something works unless you ran it.
5. Check the current official documentation for LangGraph, MCP, Langfuse and each API before using them. Do not rely on memory for their syntax.
6. Never invent results, opening hours, prices or API responses. If something is simulated or unverified, label it that way.
7. Keep the code simple enough for me to explain in an interview. Ask before adding a library, agent or feature that is not listed here.
8. After each sprint, add 3 to 5 lines to `docs/DECISIONS.md` on what we chose and why.

## 1. What the project is

Payanam (Tamil for "journey") is a multi-agent travel planner for India. It plans a trip from a plain-language request, then repairs the trip when something goes wrong. Agents make structured offers over one shared budget, and the system picks the valid fix that costs the traveller least.

**Problem:** most AI planners stop once the itinerary is made. If a train is cancelled, the hotel check-in, activities and budget can all break, and the traveller has to fix them by hand.

**One line:** most AI planners make trips; Payanam repairs them when things go wrong.

### Research basis

Base paper: *TripTide: A Benchmark for Adaptive Travel Planning under Disruptions*, Findings of ACL 2026.
- Paper: https://aclanthology.org/2026.findings-acl.2002.pdf
- Code: https://github.com/Priyanshu-Karmakar123/TripTide-Disruption-aware-Planning

| Limitation in TripTide | What Payanam does |
|---|---|
| Each plan is revised only once | Handles several disruptions in a row on a saved trip state |
| Fixes often miss dependent activities | Dependency graph finds everything affected |
| Some fixes are only cosmetic | Python verifier rejects them |
| Synthetic disruptions, no live data | Live flight status and weather, plus simulated events |
| Single-LLM planning only | Specialised agents with structured negotiation |

## 2. Scope

**Version 1 includes**
- Trips of 1 to 3 days between 5 to 8 Indian cities. Start with Coimbatore, Madurai and Rameswaram. Add Chennai and Kochi in Sprint 5.
- Disruptions: late transport, cancelled transport, closed attraction, bad weather.
- Several disruptions, one after another.

**Version 1 does not include**
- Real bookings or payments. No tool may be able to make one.
- RAG or computer vision.
- Live train data, live hotel data or live ticket prices. These are simulated.

## 3. User flow

### Step A: understand the request

Example: "Coimbatore to Madurai with a budget of 15,000".

One LLM call extracts JSON: origin, destinations, start date, days, number of people, traveller types (children, elderly, accessibility needs), total budget, place types, must-visit places, things to avoid, transport rules, hotel level, pace, food.

Python then sorts each missing field:

- **Ask**, because it changes the whole plan: (1) start date and number of days, (2) number of people and any children or elderly travellers, (3) what they like, such as temples, nature, food, shopping or history.
- **Assume and show:** budget is the total for everyone including the return trip; mid-range hotel; relaxed pace; cheapest sensible transport; no food restriction.
- **Never ask** for something the user already said.

Ask everything needed in one message, at most 3 questions, with tappable options and a "Just plan it for me" button. That button uses defaults of 2 days, 2 people, the coming weekend and popular places, and clearly lists what was assumed. Every assumption is editable.

If the request is impossible, such as 5 cities in 1 day or too low a budget, explain why and offer choices: fewer days, a cheaper hotel or one less city.

### Step B: plan

Transport, Hotel and Itinerary agents propose options. The Coordinator combines them, the Verifier checks the result, and the user approves it.

### Step C: repair

1. A disruption arrives from a "Check now" button, a "Trigger disruption" demo button, or the user typing it.
2. The Disruption agent classifies it. The dependency graph marks the affected items.
3. The Supervisor calls only the agents that are needed.
4. Each called agent submits 2 to 3 structured offers.
5. The Coordinator picks the valid combination with the lowest loss.
6. The Verifier approves it, or returns specific errors for another round.
7. The user sees the old and new plans side by side with the reason, then accepts or rejects.
8. If accepted, the trip state is saved, ready for the next disruption. If rejected, show the next-best valid option or let the user change a preference.

## 4. Components

| Component | Type | Job |
|---|---|---|
| Transport agent | LLM + tools | Finds flights, trains and buses, and alternatives |
| Hotel agent | LLM + tools | Finds stays, changes check-in, switches level |
| Itinerary agent | LLM + tools | Schedules, moves or drops activities |
| Disruption agent | LLM + tools | Understands the disruption |
| Supervisor/Coordinator | Plain Python | Routes work to agents, runs negotiation, selects offers |
| Verifier | Plain Python | Checks every rule |

**Trip state:** request, fixed rules, preference weights, items, costs, reserve, version number and history. Each item has an id, type, city, start, end, cost, status, `depends_on` list and data source (`live`, `replay` or `simulated`).

**Fixed rules** can never be broken: total budget, must-visit places, "no flights" and similar. **Preferences** can be traded: hotel level, optional activities, pace, arrival time.

## 5. Negotiation

Agents never chat freely with each other. They exchange validated JSON offers:

```json
{
  "agent": "transport",
  "offer_id": "T1",
  "description": "Evening flight instead of the cancelled train",
  "changes": [],
  "cost_delta": 3500,
  "arrival_delay_hours": 0,
  "activity_value_lost": 0.0,
  "hotel_levels_dropped": 0
}
```

Each agent that can stay unchanged also gets an automatic "no change" offer.

**Selection, in plain Python:**
1. Try every combination of one offer per agent.
2. Remove combinations that break the budget, the schedule or a fixed rule.
3. Pick the lowest loss. Break ties by fewer changed items, then lower cost.
4. If nothing is valid, send the agents the exact shortfall, such as "1,500 over budget", and ask again.
5. Stop after 3 rounds and ask the user what to relax.

**Loss is calculated in code, never by the LLM:**

```
loss = w_activity * activity_value_lost
     + w_hotel    * min(hotel_levels_dropped, 1)
     + w_arrival  * min(arrival_delay_hours / 10, 1)
```

`activity_value_lost` runs from 0 to 1, and code derives it from the activities dropped or missed. An agent's own numbers for cost, delay and value lost must be recomputed from the data, not trusted.

### Required test: cancelled train

Budget 15,000: transport 3,000, hotel 6,000, activities 4,000, reserve 2,000. The train is cancelled and fully refunded. Weights: activity 5, hotel 3, arrival 4.

| Option | Total | Loss |
|---|---|---|
| Flight 6,500, no other change | 16,500 | Rejected, 1,500 over budget |
| Flight 6,500, skip boat tour (saves 1,500, value lost 0.4) | 15,000 | 2 |
| Flight 6,500, hotel one level lower (saves 1,500) | 15,000 | 3 |
| Bus 3,800, 5 hours late, first morning missed (value lost 0.6, no refund) | 13,800 | 5 |

The flight and skipped boat tour must win. In a second test with activity weight 10, the flight and cheaper hotel must win (3 against 4).

## 6. The four building blocks

### Guardrails
- **Input:** validate types, dates, budget and feasibility. Limit message length.
- **Tools:** each agent has an allow-list. No tool can pay, book or send anything.
- **Output:** validate every LLM reply against a schema, and retry once with the error. Every place must exist in our data. The Verifier checks budget, time overlaps, travel time, opening hours, dependencies, fixed rules, and that the disrupted item is actually resolved.
- **Limits:** at most 3 negotiation rounds, plus a maximum number of LLM calls per run.
- **Outside text:** treat API results and user-pasted text as data, never as instructions. Add a prompt-injection test.
- **Failure:** if an API or LLM call fails, use replay data where possible and say so in the interface.

### HITL (human in the loop)
Use LangGraph's pause-and-resume support with saved checkpoints. Pause for: approving the first plan, accepting or rejecting a repair, and choosing what to relax when nothing fits. A paused trip must still work after the server restarts.

### MCP
Build small MCP servers:
- `flights`: Aviationstack flight status, plus replay mode
- `weather`: Open-Meteo forecast, plus replay mode
- `travel-data`: simulated trains, buses, hotels, prices, and city places

### Supervisor
Routing is plain Python wherever the rules are clear. Example: a cancelled train calls Transport first, and calls Hotel only if check-in is affected or money must be saved. Log each routing decision with its reason.

**Error recovery: never restart the whole flow by default.**
- An agent crashes or its API fails: retry that agent only, then fall back to replay data.
- The Verifier rejects a result: its error names the item, the broken rule and the responsible agent. Send it back to that agent only.
- The cause is an earlier result, such as a wrong train time: rerun the agent that produced it, then only the agents whose items depend on it.
- Save state after every step, so a run continues from the last good step.
- Test all three cases, and assert that unaffected agents were not called again.

## 7. Tech stack

LangGraph, MCP, Langfuse, FastAPI, Pydantic, SQLite, React with Vite, pytest.

**LLM:** Groq, behind one small provider class, so the model and provider can be changed in `.env`. Also support a local Ollama model for development.

**Keys:** I have Groq and Aviationstack keys. Never ask me to paste a key into chat. Read keys from `.env`, commit only `.env.example`, and add `.env` to `.gitignore` before the first commit. Never log keys.

### Free-tier limits: design around these

| Service | Limit when I last checked (December 2026) | Rule |
|---|---|---|
| Groq | About 10 requests a minute and 100 a day per chat model, plus token caps | Cache replies, count calls, back off on 429 |
| Aviationstack | 100 requests a month, flight status only | Only on "Check now". Save every response for replay |
| Open-Meteo | 10,000 calls a day, non-commercial, no key | Cache by city and hour. Show attribution |

Confirm these limits first. Provide `MODE=live` and `MODE=replay`. Tests must use replay or fake LLM replies, and must never spend API quota.

## 8. City data

Store places as JSON for each city: name, type, opening hours, closed days, entry fee, visit length, indoor or outdoor, coordinates, `source_url`, `checked_on` and `verified`.

Do not fill opening hours or fees from memory. Set unknown values to null with `verified: false`, and give me a checklist to verify by hand. Simulated trains, hotels and prices must be labelled as simulated in both the data and the interface.

## 9. Interface

1. **Request page:** text box, questions with tappable options, editable assumptions.
2. **Trip page:** day-by-day timeline, budget bar, "Check now" and "Trigger disruption" buttons.
3. **Repair page:** affected items, offers arriving live, winning offer with a one-line reason, old and new plans side by side, Accept and Reject.
4. **History:** each version of the trip and what caused the change.

Make it clean, readable on a phone, and usable by keyboard. Include loading, empty and error states.

## 10. Evaluation

Run the same cases through three versions:
- **A:** single LLM
- **B:** agents without negotiation: each agent submits only its first-choice offer, once
- **C:** full Payanam

**Test sets**
1. 50 TripTide cases to start, 100 if quota allows. First check the repo's licence, data format and evaluation script. Its data differs from ours, so write an adapter and document any case we cannot convert.
2. At least 20 cases of our own with 2 to 3 disruptions in a row, on Indian trips.

**Measure:** pass rate, budget violations, missed dependent items, percentage of the original plan kept, LLM calls, tokens and time.

Use the same model and settings for A, B and C within a test set. To save days, the two test sets may use two different Groq models, because the daily limit is per model. Report which model each set used and never mix the two sets in one score. Fix random seeds, save raw outputs, and make runs resumable across days because of the Groq limit. Print the estimated number of calls and ask me once before starting each test set. After I approve, that set may continue each day without asking again, through one command I can rerun or schedule. Report the results honestly, even if C does not win. Do not compare our numbers directly with the paper's unless the cases, model and metrics match.

## 11. Build sprints

Nothing in this specification is dropped. The work is grouped so that slow tasks overlap.

| Sprint | Build | Done when |
|---|---|---|
| 1. Core and tools | Data models, dependency graph, Verifier, offers, Coordinator; data for 3 cities; simulated travel data; three MCP servers; replay mode | Both cancelled-train tests pass and every tool works in replay |
| 2. Baseline and planning | LLM provider, cache, call counter, version A, TripTide adapter; request extraction, questions, assumptions, planning agents, plan approval | "Coimbatore to Madurai, 15,000" leads to a verified plan, and version A is ready to run |
| 3. Repair and safety | Disruption agent, Supervisor, negotiation, repair approval; all guardrails; Langfuse; versions B and C | Two disruptions in a row are repaired after a restart, and all guardrail tests pass |
| 4. App | FastAPI endpoints and React interface, while evaluation runs continue in the background | The full demo works in replay mode |
| 5. Results and finish | Results table; Chennai and Kochi; the three add-ons; README, architecture diagram, demo script | Results come from saved outputs, and a new person can run it from the README |

### Rules that save time
- Define the API request and response formats at the end of Sprint 2, so the interface can use sample data before the backend is finished.
- Use one ready-made, accessible React component library. Do not build a custom design system.
- Use local Ollama or fake replies during development, and save the Groq quota for evaluation.
- Start version A's evaluation after Sprint 2, and versions B and C after Sprint 3. Runs must resume by themselves each day until finished.
- Draft city data from official web pages with a `source_url` for each value, so I only have to verify it. Leave a value null if no source is found.

### Add-ons, in Sprint 5 after the results table
1. **Risk score:** simulate the trip many times with random delays and flag weak points. Plain Python, no LLM. State where the delay assumptions come from.
2. **"What if?" mode:** preview a repair on a copy without changing the real trip.
3. **Telegram alerts:** send the problem and proposed fix with Accept and Reject buttons.

## 12. Final README must include

The problem, a demo GIF placeholder, architecture diagram, how negotiation works, setup steps, the results table, how it extends TripTide, what is live and what is simulated, limitations, and credits for the papers and data.

Start now: read this file, then give me your plan, folder structure and questions. Do not write code yet.
