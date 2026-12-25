"""Runs the same cases through A, B and C, and can stop and go on another day.

  python -m payanam.evaluation cases                 make the Indian cases
  python -m payanam.evaluation run india             show the estimated calls
  python -m payanam.evaluation run india --yes       approve once and start
  python -m payanam.evaluation run india             continue (rerun or schedule daily)
  python -m payanam.evaluation run india --provider rules   free dry run, no model
  python -m payanam.evaluation report

A: one model call per disruption. B: each affected agent gives its first choice
once. C: full Payanam. All three see the same rides, hotels and places.
"""
import argparse
import json
import random
import time
from datetime import date, datetime, timedelta
from typing import Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel

from .agents.base import SAFETY, data
from .agents.disruption import make_disruption
from .agents.planning import propose
from .agents.repair import hotel_fixes, transport_fixes
from .agents.request import Brief, fill_in
from .config import ROOT
from .core.changes import OfferError, accept, apply_disruption, apply_offers
from .core.coordinator import calculate_loss, evaluate
from .core.models import AGENT_FOR, Change, Disruption, Item, Offer, Trip
from .core.places import Place, load_places
from .core.scheduler import make_activity
from .core.verifier import verify
from .llm.provider import GROQ_DAILY_LIMIT, LLM, LLMUnavailable, QuotaReached
from .workflow.repair_graph import Repair

FOLDER = ROOT / "evaluation"
MODELS = {"india": "openai/gpt-oss-120b", "triptide": "openai/gpt-oss-20b"}  # never mixed in one score
SEED = 7
LINKED_RULES = {"dependency", "overlap", "travel_time", "location"}


class Case(BaseModel):
    id: str
    trip: Trip
    events: list[Disruption]
    places: dict[str, Place] | None = None  # None means our own city data


# -- the Indian cases --------------------------------------------------------
def make_cases() -> list[Case]:
    """24 trips with 2 or 3 disruptions in a row. Same seed, same cases."""
    rng, rules, cases = random.Random(SEED), LLM(provider="rules"), []
    trips = [("Coimbatore", ["Madurai"], 2), ("Chennai", ["Madurai"], 2), ("Chennai", ["Madurai", "Rameswaram"], 3),
             ("Coimbatore", ["Kochi"], 2), ("Madurai", ["Chennai"], 2), ("Kochi", ["Coimbatore"], 2),
             ("Coimbatore", ["Madurai", "Rameswaram"], 3), ("Chennai", ["Kochi"], 3)]
    patterns = [("transport_cancelled", "place_closed", "transport_delayed"), ("place_closed", "transport_cancelled"),
                ("transport_delayed", "place_closed", "transport_cancelled")]
    for number, (origin, cities, days) in enumerate(trips):
        for shape, pattern in enumerate(patterns):
            brief = fill_in(Brief(origin=origin, destinations=cities, days=days, people=rng.choice([1, 2, 4]),
                                  start_date=date(2027, 1, 16) + timedelta(days=7 * number), budget=100000,
                                  likes=[rng.choice(["temple", "history", "museum"])]), date(2027, 1, 1))
            trip = propose(brief, rules).trip
            # A tight budget, so that repairs really have to trade things off.
            trip.rules.budget = round(trip.total * rng.choice([1.05, 1.15, 1.3]), -1) + 10
            trip.reserve = 0
            trip.rules.must_visit = [next(i.place_id for i in trip.items if i.type == "activity")] if shape == 1 else []
            trip.request = f"{origin} to {' and '.join(cities)}, {days} days"
            events, visits = [], [i for i in trip.items if i.type == "activity"]
            for kind in pattern:
                if kind.startswith("transport"):
                    ride = trip.item("leg-1" if kind == "transport_cancelled" else rng.choice(["leg-1", "leg-2"]))
                    events.append(make_disruption(trip, kind, ride.id, rng.choice([120, 300, 480]) if kind.endswith("delayed") else 0))
                else:
                    events.append(make_disruption(trip, "place_closed", rng.choice(visits).id))
            cases.append(Case(id=f"india-{number + 1}{'abc'[shape]}", trip=trip, events=events))
    return cases


def load_cases(name: str) -> tuple[list[Case], list[str]]:
    if name == "triptide":
        from .triptide import load
        return load(FOLDER / "triptide")
    path = FOLDER / "cases" / "india.json"
    if not path.exists():
        raise SystemExit("Make the cases first: python -m payanam.evaluation cases")
    return [Case.model_validate(c) for c in json.loads(path.read_text(encoding="utf-8"))], []


# -- version A ---------------------------------------------------------------
class Edit(BaseModel):
    item_id: str
    action: Literal["replace", "move", "drop"]
    option_id: str | None  # for replace
    new_start: str | None  # YYYY-MM-DDTHH:MM, for move, or for replacing a visit


class Edits(BaseModel):
    changes: list[Edit]


def single_model(llm: LLM, before: Trip, damaged: Trip, places: dict[str, Place]) -> tuple[Trip | None, str]:
    rides, options = transport_fixes(before, damaged)
    ride_offers = [o for o in rides.values() if len(o.changes) == 1]
    _, hotels = hotel_fixes(before, damaged, ride_offers, options, [])
    options = {**options, **hotels}
    cities = {i.city for i in damaged.items if i.type == "activity"}
    plan = "\n".join(f"{i.id}: {i.type} {i.name}, {i.city}, {i.start:%Y-%m-%dT%H:%M} to {i.end:%Y-%m-%dT%H:%M}, Rs {i.cost:g}, "
                     f"{i.status}" + (f", hotel level {i.level}, check-in until {i.latest_checkin:%Y-%m-%dT%H:%M}" if i.level else "")
                     for i in damaged.items)
    choices = "\n".join([f"{k}: {o.type} {o.name}, {o.start:%Y-%m-%dT%H:%M} to {o.end:%Y-%m-%dT%H:%M}, Rs {o.cost:g}"
                         + (f", level {o.level}" if o.level else "") for k, o in options.items()] + [
        f"{p.id}: place {p.name}, {p.city}, open " + (", ".join(f"{a:%H:%M}-{b:%H:%M}" for a, b in p.opening_hours) if p.opening_hours else "unknown")
        + (f", closed {', '.join(p.closed_days)}" if p.closed_days else "") for p in places.values() if p.city in cities])
    event = damaged.disruptions[-1]
    w = before.weights
    prompt = (f"Plan:\n{data(plan)}\nOptions for replace:\n{data(choices)}\nWhat happened: {data(event.reason)}\n"
              f"Earlier problems that still hold: {data('; '.join(e.reason for e in damaged.disruptions[:-1]) or 'none')}\n"
              f"Budget Rs {damaged.rules.budget:g} for the whole plan. Must visit: {damaged.rules.must_visit or 'none'}. "
              f"Lose as little as possible: {w.activity}*share of visits lost + {w.hotel} if the hotel level drops "
              f"+ {w.arrival}*(hours late/10).")
    try:
        answer = llm.ask("single", "You repair a disrupted trip. Return the full list of changes. Everything must still fit: no "
                         "overlaps, 30 minutes or more between stops, opening hours, check-in times and the budget. Cancelled and "
                         "at_risk items must be replaced, moved or dropped. For a new place use replace with its id and "
                         f"new_start. {SAFETY}", prompt, Edits)
        changes = {agent: [] for agent in ("transport", "hotel", "itinerary")}
        for n, e in enumerate(answer.changes):
            old, option = damaged.item(e.item_id), e.option_id
            start = datetime.fromisoformat(e.new_start) if e.new_start else None
            if e.action == "replace" and option in places:
                option = f"new-{n}"
                options[option] = make_activity(old.id, places[e.option_id], start or old.start, damaged, old.depends_on)
            changes[AGENT_FOR[old.type]].append(Change(
                item_id=e.item_id, action=e.action, option_id=option if e.action == "replace" else None,
                new_start=start if e.action == "move" else None))
        offers = [Offer(agent=a, offer_id=f"A-{a}", description="Single model", changes=c) for a, c in changes.items() if c]
        return apply_offers(damaged, offers, options), ""
    except QuotaReached:
        raise
    except (LLMUnavailable, OfferError, KeyError, ValueError) as error:
        return None, f"{type(error).__name__}: {str(error)[:200]}"


# -- versions B and C ----------------------------------------------------------
def agents(version: str, llm_kwargs: dict, before: Trip, event: Disruption, places: dict[str, Place]):
    flow = Repair(None, lambda: LLM(**llm_kwargs), places, first_choice_only=version == "B", strict=True)
    graph, config = flow.build(InMemorySaver()), {"configurable": {"thread_id": "x"}, "recursion_limit": 100}
    start = {"trip_id": "x", "before": before.model_dump(mode="json"), "event": event.model_dump(mode="json"),
             "log": [], "status": "working"}
    state = graph.invoke(start, config)
    if state["status"] == "found":
        state = graph.invoke(Command(resume={"action": "accept"}), config)  # the simulated user takes the best option
        after = Trip.model_validate(state["result"])
    elif version == "B":  # no negotiation: judge the first choices as they are
        _, damaged, offers, catalogue = flow._load(state)
        after = evaluate(before, damaged, [o[0] for o in offers.values() if o], catalogue, places).trip
    else:
        after = None  # C knows that it failed, and would ask the user
    return after, state


# -- measuring -----------------------------------------------------------------
def kept(before: Trip, after: Trip) -> float:
    same = lambda a, b: b.active and (a.start, a.service_id, a.place_id, a.name) == (b.start, b.service_id, b.place_id, b.name)
    old = [i for i in before.items if i.active]
    return sum(same(i, after.item(i.id)) for i in old) / len(old) if old else 1.0


def run_case(case: Case, version: str, llm_kwargs: dict) -> dict:
    places = case.places if case.places is not None else load_places()
    trip, steps = case.trip, []
    for event in case.events:
        started, damaged = time.monotonic(), apply_disruption(trip, event)[0]
        note, state = "", {}
        if version == "A":
            llm = LLM(**llm_kwargs)
            after, note = single_model(llm, trip, damaged, places)
            used = (llm.calls, llm.tokens, llm.seconds)
        else:
            after, state = agents(version, llm_kwargs, trip, event, places)
            used = tuple(state.get(k, 0) for k in ("llm_calls", "llm_tokens", "llm_seconds"))
        if state.get("status") == "nothing_affected":
            after = damaged
        problems = verify(after, places).problems if after else []
        steps.append({
            "event": event.reason, "ok": after is not None and not problems, "no_plan": after is None, "note": note,
            "problems": [p.model_dump() for p in problems], "over_budget": any(p.rule == "budget" for p in problems),
            "missed_links": sum(p.rule in LINKED_RULES for p in problems), "kept": kept(trip, after) if after else None,
            "loss": calculate_loss(trip, after, trip.weights).total if after and not problems else None,
            "llm_calls": used[0], "tokens": used[1], "model_seconds": round(used[2], 2),
            "own_seconds": round(time.monotonic() - started, 2),
            "rule_fallbacks": sum("Chosen by rules" in e["text"] for e in state.get("log", [])),
            "plan": after.model_dump(mode="json", include={"items", "version"}) if after else None})
        if not steps[-1]["ok"]:
            break  # a broken trip cannot be carried into the next disruption
        trip = accept(trip, after, event.reason) if version == "A" and after.version == trip.version else after
    return {"case": case.id, "version": version, "provider": llm_kwargs["provider"], "model": llm_kwargs.get("model"),
            "events": len(case.events), "passed": len(steps) == len(case.events) and steps[-1]["ok"], "steps": steps}


def out_file(name: str, provider: str):
    return FOLDER / "results" / (f"{name}.jsonl" if provider == "groq" else f"{name}.{provider}-dry-run.jsonl")


def run(name: str, provider: str, yes: bool, limit: int | None) -> None:
    cases, skipped = load_cases(name)
    for line in skipped:
        print("not converted:", line)
    if not cases:
        raise SystemExit(f"No cases found for {name}. See evaluation/README.md.")
    cases = cases[:limit]
    versions = "ABC" if provider != "rules" else "BC"  # A is a model, so it cannot run without one
    path = out_file(name, provider)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    done = {(r["case"], r["version"]) for r in rows}
    todo = [(c, v) for c in cases for v in versions if (c.id, v) not in done]
    kwargs = {"provider": provider, "model": MODELS[name] if provider == "groq" else None}
    if provider == "groq":
        calls = sum(len(c.events) * {"A": 1, "B": 2, "C": 4}[v] for c, v in todo)
        print(f"{len(todo)} runs left on {MODELS[name]}. Rough estimate: {calls} calls, "
              f"about {-(-calls // GROQ_DAILY_LIMIT)} days at {GROQ_DAILY_LIMIT} a day.")
        approved = FOLDER / "results" / f"{name}.approved"
        if yes:
            approved.write_text(f"Approved on {datetime.now():%Y-%m-%d %H:%M}\n")
        elif not approved.exists():
            print("Nothing was started. Add --yes to approve this test set once.")
            return
    for number, (case, version) in enumerate(todo, 1):
        try:
            row = run_case(case, version, kwargs)
        except QuotaReached as error:
            print(f"Stopped: {error}. Finished runs are saved. Run the same command again tomorrow.")
            return
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        print(f"[{number}/{len(todo)}] {case.id} {version}: {'pass' if row['passed'] else 'fail'}")
    print("This test set is finished.")


def summary(rows: list[dict]) -> dict:
    steps = [s for r in rows for s in r["steps"]]
    losses = [s["loss"] for s in steps if s["loss"] is not None]
    plans = [s["kept"] for s in steps if s["kept"] is not None]
    n = len(rows)
    return {"cases": n, "pass rate": f"{100 * sum(r['passed'] for r in rows) / n:.0f}%",
            "budget violations": sum(s["over_budget"] for s in steps), "missed linked items": sum(s["missed_links"] for s in steps),
            "plan kept": f"{100 * sum(plans) / len(plans):.0f}%" if plans else "-",
            "loss per valid repair": round(sum(losses) / len(losses), 2) if losses else "-",
            "model calls": round(sum(s["llm_calls"] for s in steps) / n, 1), "tokens": round(sum(s["tokens"] for s in steps) / n),
            "seconds": round(sum(s["model_seconds"] + s["own_seconds"] * (s["llm_calls"] == 0) for s in steps) / n, 1),
            "agent turns by rules": sum(s["rule_fallbacks"] for s in steps)}


def report() -> str:
    lines = ["# Results", "", "Made from the saved outputs by `python -m payanam.evaluation report`. "
             "Calls, tokens and seconds are averages per case.", ""]
    for path in sorted((FOLDER / "results").glob("*.jsonl")):
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        dry, name = "dry-run" in path.name, path.name.split(".")[0]
        lines += [f"## {name}" + (" (dry run without a model)" if dry else f", model {rows[0]['model']}"), ""]
        by = {v: [r for r in rows if r["version"] == v] for v in "ABC"}
        by = {v: r for v, r in by.items() if r}
        shared = set.intersection(*({r["case"] for r in rs} for rs in by.values()))
        if dry:
            lines += ["**Not an evaluation result.** Every agent used plain rules. This only shows that the runner works.", ""]
        elif len(by) < 3 or any({r["case"] for r in rs} != shared for rs in by.values()):
            lines += [f"**Unfinished.** Only the {len(shared)} cases that every version has run are compared.", ""]
        if not shared:
            continue
        table = {v: summary([r for r in rs if r["case"] in shared]) for v, rs in by.items()}
        lines += ["| Version | " + " | ".join(next(iter(table.values()))) + " |", "|---" * (len(next(iter(table.values()))) + 1) + "|"]
        lines += [f"| {v} | " + " | ".join(str(x) for x in row.values()) + " |" for v, row in table.items()] + [""]
    if len(lines) == 4:
        lines.append("No runs yet.")
    text = "\n".join(lines) + "\n"
    (FOLDER / "RESULTS.md").write_text(text, encoding="utf-8")
    return text


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["cases", "run", "report"])
    p.add_argument("set", nargs="?", choices=["india", "triptide"], default="india")
    p.add_argument("--yes", action="store_true", help="approve this test set once")
    p.add_argument("--provider", choices=["groq", "ollama", "rules"], default="groq")
    p.add_argument("--limit", type=int, help="only the first N cases")
    a = p.parse_args()
    if a.command == "cases":
        cases = make_cases()
        (FOLDER / "cases" / "india.json").write_text(json.dumps([c.model_dump(mode="json") for c in cases], indent=1), encoding="utf-8")
        print(f"Wrote {len(cases)} cases with {sum(len(c.events) for c in cases)} disruptions.")
    elif a.command == "run":
        run(a.set, a.provider, a.yes, a.limit)
    else:
        print(report())


if __name__ == "__main__":
    main()
