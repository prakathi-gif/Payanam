"""Step B: Transport, Hotel and Itinerary propose, Python builds and verifies."""
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from itertools import product

from pydantic import BaseModel

from ..core.models import FixedRules, Item, Trip
from ..core.places import Place, load_places
from ..core.scheduler import find_slot
from ..core.verifier import Report, verify
from ..llm.provider import LLM
from ..tools import call_tool
from .base import pick
from .request import Brief, obvious_problem, rooms_for

PER_DAY = {"relaxed": 3, "packed": 5}
MIN_STAY = timedelta(hours=3)


def first_days(b: Brief) -> list[date]:
    """The first day in each city, with spare days going to the earlier cities."""
    each, extra = divmod(b.days, len(b.destinations))
    days, day = [], b.start_date
    for i in range(len(b.destinations)):
        days.append(day)
        day += timedelta(days=each + (i < extra))
    return days


def ride_item(item_id: str, ride: dict, depends_on: list[str]) -> Item:
    return Item(
        id=item_id, type="transport", depends_on=depends_on, city=ride["to_city"],
        name=f"Simulated {ride['mode']} {ride['from_city']} to {ride['to_city']}",
        **{k: ride[k] for k in ("from_city", "mode", "service_id", "start", "end", "cost", "source")})


def hotel_item(item_id: str, hotel: dict, depends_on: list[str]) -> Item:
    return Item(id=item_id, type="hotel", depends_on=depends_on,
                **{k: hotel[k] for k in ("name", "city", "level", "start", "end", "latest_checkin", "cost", "source")})


def transport_options(b: Brief) -> dict[str, tuple[list[dict], str]]:
    """Whole routes there and back, cheapest sensible first."""
    route = [b.origin, *b.destinations, b.origin]
    arrive = first_days(b)
    last_day = b.start_date + timedelta(days=b.days - 1)
    allowed = [m for m in ("train", "bus", "flight") if m not in b.forbidden_modes]
    legs = []
    for i, (here, there) in enumerate(zip(route, route[1:])):
        search = lambda day: call_tool("transport", "search_transport", from_city=here, to_city=there,
                                       day=day, people=b.people, modes=allowed) if allowed else []
        going_home = i == len(b.destinations)
        rides = search(last_day if going_home else arrive[i])
        if not going_home:  # leaving the evening before is fine too
            rides += [r for r in search(arrive[i] - timedelta(days=1)) if r["start"][11:] >= "18:00"]
        legs.append([r for r in rides if not b.not_before or r["start"][:10] >= b.not_before.isoformat()])

    def score(combo):
        # Cheapest is not sensible if it wastes the trip, so daylight hours at
        # the destination are worth Rs 60 per person each. Our own assumption.
        seen = 0.0
        for ride_in, ride_out in zip(combo, combo[1:]):
            arrive_at, leave_at = datetime.fromisoformat(ride_in["end"]), datetime.fromisoformat(ride_out["start"])
            for n in range(b.days):
                day = b.start_date + timedelta(days=n)
                a, z = max(arrive_at, datetime.combine(day, time(8))), min(leave_at, datetime.combine(day, time(20)))
                seen += max(0, (z - a).total_seconds() / 3600)
        return sum(r["cost"] for r in combo) - 60 * b.people * seen
    good = [c for c in product(*legs) if all(
        datetime.fromisoformat(y["start"]) - datetime.fromisoformat(x["end"]) >= MIN_STAY for x, y in zip(c, c[1:]))]
    good.sort(key=score)
    return {f"R{n}": (list(c), f"₹{sum(r['cost'] for r in c):,.0f}; " + "; ".join(
        f"{r['mode']} {r['from_city']}-{r['to_city']} {r['start'][5:16]} to {r['end'][5:16]}" for r in c))
        for n, c in enumerate(good[:6], 1)}


def place_options(b: Brief) -> dict[str, Place]:
    """Places we may use, must-visits and liked types first."""
    found = [Place.model_validate(p) for c in b.destinations for p in call_tool("itinerary", "list_places", city=c)]
    found = [p for p in found if p.id in b.must_visit or p.type not in b.avoid]
    found.sort(key=lambda p: (p.id not in b.must_visit, bool(b.likes) and p.type not in b.likes))
    return {p.id: p for p in found}


def build(b: Brief, rides: list[dict], level: int, ranking: list[Place]) -> Trip:
    trip = Trip(request=b.text, people=b.people, likes=b.likes or [], per_day=PER_DAY[b.pace], items=[],
                rules=FixedRules(budget=b.budget, must_visit=b.must_visit, forbidden_modes=b.forbidden_modes))
    for i, ride in enumerate(rides, 1):
        trip.items.append(ride_item(f"leg-{i}", ride, [f"leg-{i - 1}"] if i > 1 else []))
    for i, city in enumerate(b.destinations, 1):
        arrive, leave = trip.item(f"leg-{i}").end, trip.item(f"leg-{i + 1}").start
        nights = (leave.date() - arrive.date()).days
        if nights:
            hotel = call_tool("hotel", "search_hotels", city=city, checkin=arrive.date(), nights=nights,
                              rooms=rooms_for(b.people), level=level)[0]
            trip.items.append(hotel_item(f"hotel-{i}", hotel, [f"leg-{i}"]))
    days = [b.start_date + timedelta(days=n) for n in range(b.days)]
    for number, place in enumerate(ranking, 1):
        used = lambda d: sum(i.type == "activity" and i.start.date() == d for i in trip.items)
        for day in sorted(days, key=used):  # spread visits over the days
            visit = find_slot(trip, place, f"visit-{number}", [day])
            if visit:
                trip.items.append(visit)
                break
    # Too expensive? Give up paid visits the traveller cares least about.
    while trip.total > trip.rules.budget:
        paid = [i for i in trip.items if i.type == "activity" and i.cost and i.place_id not in b.must_visit]
        if not paid:
            break
        trip.items.remove(min(paid, key=lambda i: (i.value, -i.cost)))
    trip.reserve = max(0, min(round(b.budget * 0.1), trip.rules.budget - trip.total))
    return trip


class Proposal(BaseModel):
    trip: Trip | None = None
    warnings: list[str] = []
    problem: str | None = None
    notes: list[str] = []


def combine(b: Brief, routes: list[list[dict]], levels: list[int], ranking: list[Place]) -> tuple[Trip | None, Report]:
    """The first valid plan: keep the hotel level if we can, then the best route."""
    places, last = load_places(), Report()
    for level in levels:
        for rides in routes:
            trip = build(b, rides, level, ranking)
            last = verify(trip, places)
            if last.ok and any(i.type == "activity" for i in trip.items):
                return trip, last
    return None, last


def propose(b: Brief, llm: LLM, log: Callable[[str, str], None] = lambda agent, note: None) -> Proposal:
    problem = obvious_problem(b)
    if problem:
        return Proposal(problem=problem)
    who = f"{b.people} people ({b.children} children, {b.elderly} elderly), {b.days} days, budget ₹{b.budget:,.0f}"

    routes = transport_options(b)
    if not routes:
        return Proposal(problem="We found no transport that fits these dates and rules. Trips need to start tomorrow or later.")
    ids, note = pick(llm, "transport", f"Choose return routes for {who}. Cheap, but leaving time to visit.",
                     {k: text for k, (_, text) in routes.items()})
    log("transport", note)
    # Any other route is still better than having no plan.
    chosen = [routes[k][0] for k in [*ids, *(k for k in routes if k not in ids)]]

    names = {1: "budget", 2: "mid-range", 3: "comfort"}
    levels = {str(n): f"{names[n]} hotel" for n in range(b.hotel_level, 0, -1)}
    ids, note = pick(llm, "hotel", f"Order hotel levels for {who}. They asked for {names[b.hotel_level]}; "
                     "go lower only as a second choice.", levels)
    log("hotel", note)
    # The wished level always comes first. The model may only order the rest.
    order = [b.hotel_level, *(int(i) for i in ids if int(i) != b.hotel_level)]
    order += [n for n in range(b.hotel_level, 0, -1) if n not in order]

    places = place_options(b)
    ids, note = pick(llm, "itinerary", f"Order places to visit for {who}. They like: {', '.join(b.likes or ['anything'])}.",
                     {p.id: f"{p.name}, {p.city}, {p.type}, {'outdoor' if p.outdoor else 'indoor'}"
                      for p in places.values()}, most=8)
    log("itinerary", note)
    ranking = [places[i] for i in [*b.must_visit, *ids, *places] if i in places]
    ranking = list({p.id: p for p in ranking}.values())

    trip, report = combine(b, chosen, order, ranking)
    if trip is None:
        reasons = "; ".join(dict.fromkeys(p.message for p in report.problems)) or "there is no time left to visit anything"
        return Proposal(problem=f"We could not make a valid plan: {reasons}.")
    warnings = [*report.warnings, *(f"Entry fee of {places[i.place_id].name} is unknown"
                                    for i in trip.items if i.place_id and places[i.place_id].entry_fee is None)]
    if min(i.level for i in trip.items if i.type == "hotel") < b.hotel_level if any(
            i.type == "hotel" for i in trip.items) else False:
        warnings.insert(0, "The hotel is a level lower than you asked for, to stay within the budget")
    return Proposal(trip=trip, warnings=list(dict.fromkeys(warnings)))


def ways_out(b: Brief) -> list[dict]:
    """Changes that really lead to a valid plan. Each one is tried first."""
    ideas = []
    if b.days > 3:
        ideas.append(("Make it 3 days", {"days": 3}))
    if b.days > len(b.destinations):
        ideas.append((f"Make it {b.days - 1} day{'s' * (b.days > 2)}", {"days": b.days - 1}))
    if len(b.destinations) > b.days:
        ideas.append((f"Visit only {' and '.join(b.destinations[:b.days])}", {"destinations": b.destinations[:b.days]}))
    if len(b.destinations) > 1:
        ideas.append((f"Leave out {b.destinations[-1]}", {"destinations": b.destinations[:-1]}))
    if b.hotel_level > 1:
        ideas.append(("Take a budget hotel", {"hotel_level": 1}))
    if b.forbidden_modes:
        ideas.append(("Allow every kind of transport", {"forbidden_modes": []}))
    if len(b.destinations) < b.days <= 2:
        ideas.append((f"Make it {b.days + 1} days", {"days": b.days + 1}))
    ideas += [(f"Raise the budget to ₹{b.budget * m:,.0f}", {"budget": b.budget * m}) for m in (1.5, 2, 3)]
    rules, works, budget_added = LLM(provider="rules"), [], False
    for label, patch in ideas:
        if len(works) == 4 or ("budget" in patch and budget_added):
            continue
        places = load_places()
        changed = b.model_copy(update=patch)
        changed.must_visit = [m for m in changed.must_visit if places[m].city in changed.destinations]
        if propose(changed, rules).trip:
            budget_added |= "budget" in patch
            works.append({"label": label, "patch": {**patch, "must_visit": changed.must_visit}})
    return works
