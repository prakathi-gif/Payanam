"""Step B: Transport, Hotel and Itinerary propose, Python builds and verifies."""
import math
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from itertools import product

from pydantic import BaseModel

from ..core import world
from ..core.models import STYLES, FixedRules, Item, Trip, WayThere
from ..core.places import Place, load_places
from ..core.scheduler import find_slot
from ..core.verifier import Report, verify
from ..llm.provider import LLM
from ..tools import ToolError, call_tool
from .base import pick
from .request import LONG_TRIP, MAX_DAYS, MODES, STANDARD_DAYS, Brief, obvious_problem, rooms_for, usual_budget

PER_DAY = {"relaxed": 3, "packed": 5}
MIN_STAY = timedelta(hours=3)
RIDES_PER_LEG = {2: 24, 3: 14, 4: 7, 5: 5, 6: 4}  # keeps the number of whole routes small


LONG_TRAIN = 14  # hours


def hours(ride: dict) -> float:
    return (datetime.fromisoformat(ride["end"]) - datetime.fromisoformat(ride["start"])).total_seconds() / 3600


def by(modes: list[str]) -> str:
    return " or ".join({"bus": "road"}.get(m, m) for m in modes)


def no_transport(b: Brief) -> str:
    """Say in plain words why no ride fits."""
    allowed = [m for m in MODES if m not in b.forbidden_modes]
    if b.forbidden_modes and allowed:
        route = [b.origin, *b.destinations, b.origin]
        for here, there in zip(route, route[1:]):
            if not call_tool("transport", "search_transport", from_city=here, to_city=there, day=b.start_date, people=b.people, modes=allowed):
                return f"We found no way to go from {here} to {there} by {by(allowed)}."
        return f"{b.days} day{'s' * (b.days > 1)} is too short to go there and back by {by(allowed)}."
    return "We found no transport that fits these dates and rules. Trips need to start tomorrow or later."


def first_days(b: Brief) -> list[date]:
    """The first day in each city, with spare days going to the earlier cities."""
    each, extra = divmod(b.days, len(b.destinations))
    days, day = [], b.start_date
    for i in range(len(b.destinations)):
        days.append(day)
        day += timedelta(days=each + (i < extra))
    return days


def ride_item(item_id: str, ride: dict, depends_on: list[str]) -> Item:
    if ride["source"] == "estimated":
        via = ride.get("via", [])
        name = f"{'Train' if ride['mode'] == 'train' else 'Road trip'} {ride['from_city']} to {ride['to_city']}" if ride["mode"] != "flight" else \
            f"{'Flight' if via else 'Direct flight'} {ride['from_city']} to {ride['to_city']}{' via ' + ' and '.join(via) if via else ''}"
    else:
        name = f"Simulated {ride['mode']} {ride['from_city']} to {ride['to_city']}"
    return Item(
        id=item_id, type="transport", depends_on=depends_on, city=ride["to_city"], name=name,
        **{k: ride[k] for k in ("via", "airports", "start_offset", "end_offset") if k in ride},
        **{k: ride[k] for k in ("from_city", "mode", "service_id", "start", "end", "cost", "source")})


def hotel_item(item_id: str, hotel: dict, depends_on: list[str]) -> Item:
    return Item(id=item_id, type="hotel", depends_on=depends_on, price_note=hotel.get("price_note"),
                start_offset=world.offset(hotel["city"], datetime.fromisoformat(hotel["start"])),
                end_offset=world.offset(hotel["city"], datetime.fromisoformat(hotel["end"])),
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
        chosen_day = i == 0 and "start_date" not in b.assumptions  # the traveller named the day they leave
        if not going_home and not chosen_day:  # leaving the evening before is fine too
            rides += [r for r in search(arrive[i] - timedelta(days=1)) if r["start"][11:] >= "18:00"]
        rides = [r for r in rides if not b.not_before or r["start"][:10] >= b.not_before.isoformat()]
        if any(r["mode"] == "flight" and r["source"] == "estimated" and not r["via"] for r in rides):
            rides = [r for r in rides if not r.get("via")]  # changing planes only makes sense without a direct flight
        if any(r["mode"] == "flight" for r in rides):  # nobody wants two days in a train unless they ask for it
            rides = [r for r in rides if r["mode"] != "train" or r["source"] != "estimated" or hours(r) <= LONG_TRAIN]
        most = RIDES_PER_LEG.get(len(route) - 1, 4)
        legs.append(rides if len(rides) <= most else sorted(rides, key=lambda r: r["cost"])[:most])

    away = not all(map(world.is_home, route))

    def lateness(combo):
        """Hours each city loses because we come later than planned. Keeps the days fairly shared."""
        return sum(max(0, (datetime.fromisoformat(r["end"]) - datetime.combine(day, time(12))).total_seconds() / 3600)
                   for r, day in zip(combo, arrive))

    opening, closing = datetime.combine(b.start_date, time(0)), datetime.combine(last_day, time(23, 59))

    def daylight(a, z):
        """Hours between 8:00 and 20:00, on the days of the trip."""
        a, z = max(a, opening), min(z, closing)
        if z <= a:
            return 0
        till = lambda t: 12 * (t.date() - b.start_date).days + min(max((t - datetime.combine(t.date(), time(8))).total_seconds() / 3600, 0), 12)
        return till(z) - till(a)

    def score(combo):
        # Cheapest is not sensible if it wastes the trip, so daylight hours at
        # the destination are worth Rs 60 per person each. Our own assumption.
        seen = 0.0
        for ride_in, ride_out in zip(combo, combo[1:]):
            arrive_at, leave_at = datetime.fromisoformat(ride_in["end"]), datetime.fromisoformat(ride_out["start"])
            seen += daylight(arrive_at, leave_at)
        return sum(r["cost"] for r in combo) - 60 * b.people * seen + (150 * b.people * lateness(combo) if away else 0)
    good = [c for c in product(*legs) if all(
        datetime.fromisoformat(y["start"]) - datetime.fromisoformat(x["end"]) >= MIN_STAY for x, y in zip(c, c[1:]))]
    good.sort(key=score)
    return {f"R{n}": (list(c), f"₹{sum(r['cost'] for r in c):,.0f}; " + "; ".join(
        f"{r['mode']} {r['from_city']}-{r['to_city']}{' via ' + ' and '.join(r['via']) if r.get('via') else ''} {r['start'][5:16]} to {r['end'][5:16]}" for r in c))
        for n, c in enumerate(good[:6], 1)}


def place_options(b: Brief) -> dict[str, Place]:
    """Places we may use: must-visits, then the best known sights of our own cities, then liked types."""
    found = [Place.model_validate(p) for c in b.destinations for p in call_tool("itinerary", "list_places", city=c)]
    found = [p for p in found if p.id not in b.skip and (p.id in b.must_visit or p.type not in b.avoid)]
    found.sort(key=lambda p: (p.id not in b.must_visit, world.is_home(p.city) and p.id.startswith("wd-"), bool(b.likes) and p.type not in b.likes))
    return {p.id: p for p in found}


def build(b: Brief, rides: list[dict], level: int, ranking: list[Place]) -> Trip:
    trip = Trip(request=b.text, people=b.people, likes=b.likes or [], per_day=PER_DAY[b.pace], items=[],
                style=b.style or "balanced", weights=STYLES[b.style or "balanced"].model_copy(),
                rules=FixedRules(budget=b.budget, must_visit=b.must_visit, skip=b.skip, forbidden_modes=b.forbidden_modes))
    for i, ride in enumerate(rides, 1):
        trip.items.append(ride_item(f"leg-{i}", ride, [f"leg-{i - 1}"] if i > 1 else []))
    for i, city in enumerate(b.destinations, 1):
        arrive, leave = trip.item(f"leg-{i}").end, trip.item(f"leg-{i + 1}").start
        checkin = arrive.date() if world.is_home(city) else world.first_night(arrive)
        nights = (leave.date() - checkin).days
        if nights:
            hotel = call_tool("hotel", "search_hotels", city=city, checkin=checkin, nights=nights,
                              rooms=rooms_for(b.people), level=level)[0]
            trip.items.append(hotel_item(f"hotel-{i}", hotel, [f"leg-{i}"]))
    days = [b.start_date + timedelta(days=n) for n in range(b.days)]
    periods = {}
    for i, city in enumerate(b.destinations, 1):
        periods[city] = (trip.item(f"leg-{i}").end.date(), trip.item(f"leg-{i + 1}").start.date())
    in_city = lambda d, city: periods[city][0] <= d <= periods[city][1]
    for number, place in enumerate(ranking, 1):
        busy = Counter(i.start.date() for i in trip.items if i.type == "activity")
        # A long stay can have more days than sights, so leave gaps evenly instead of all at the end.
        gap = (lambda d: -min((abs((d - u).days) for u in busy), default=0)) if b.days > 14 else (lambda d: 0)
        for day in sorted((d for d in days if busy[d] < trip.per_day and in_city(d, place.city)), key=lambda d: (busy[d], gap(d))):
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


def ways_for(b: Brief) -> list[WayThere]:
    """Direct flights, or the best routes with changes, for the traveller to compare."""
    route, found, seen = [b.origin, *b.destinations, b.origin], [], set()
    for here, there in zip(route, route[1:]):
        if frozenset((here, there)) not in seen:  # the way back is the same
            seen.add(frozenset((here, there)))
            found += [WayThere.model_validate(w) for w in call_tool("transport", "find_routes", from_city=here, to_city=there)]
    return found


def tips_for(b: Brief, trip: Trip) -> list[str]:
    """What the traveller must check, because we cannot."""
    long = [] if b.days <= LONG_TRIP else [
        f"{b.days} days is a long trip. Check how long your visa lets you stay in each country, and count the travel days too.",
        "Keep some rest days, and some extra money, because prices can change during a long trip."]
    if not any(i.source == "estimated" for i in trip.items):
        return long
    home, tips = world.find(b.origin), []
    abroad = list(dict.fromkeys(c.country for d in b.destinations if (c := world.find(d)) and c.code != home.code))
    stops = list(dict.fromkeys(v for i in trip.items for v in i.via if not (c := world.find(v)) or c.country not in (home.country, *abroad)))
    if abroad:
        tips.append(f"Check passport and visa rules for {', '.join(abroad)}" + (
            f", and transit rules for {', '.join(stops)}" if stops else "") + ". We do not check them.")
    modes = {i.mode for i in trip.items if i.source == "estimated" and i.mode}
    if "train" in modes:
        tips.append("We know that both cities have a railway station, but not which trains run. Check the train, its time and its fare on IRCTC.")
    if "flight" in modes:
        tips.append("The list of flight links is from 2014, so check that the route still runs.")
    return long + tips + [
        "Travel times, fares and hotel prices are our estimates. Compare them before you decide.",
        "The total covers travel, hotels and known entry fees. Food, local travel, visas and insurance are extra."]


class Proposal(BaseModel):
    trip: Trip | None = None
    warnings: list[str] = []
    problem: str | None = None
    budget_gap: float | None = None  # the least extra money that makes a plan possible
    can_change: bool = True  # False when no change to the request would help


def combine(b: Brief, routes: list[list[dict]], levels: list[int], ranking: list[Place]) -> tuple[Trip | None, Report, float | None]:
    """The first valid plan: keep the hotel level if we can, then the best route."""
    places, last, gaps = load_places(), Report(), []
    for level in levels:
        for rides in routes:
            trip = build(b, rides, level, ranking)
            last = verify(trip, places)
            if last.ok and any(i.type == "activity" for i in trip.items):
                return trip, last, None
            if last.problems and all(p.rule == "budget" for p in last.problems) and any(i.type == "activity" for i in trip.items):
                gaps.append(sum(p.shortfall for p in last.problems))
    return None, last, min(gaps, default=None)


def propose(b: Brief, llm: LLM, log: Callable[[str, str], None] = lambda agent, note: None) -> Proposal:
    problem = obvious_problem(b)
    if problem:
        return Proposal(problem=problem)
    who = f"{b.people} people ({b.children} children, {b.elderly} elderly), {b.days} days, budget ₹{b.budget:,.0f}"

    try:
        places = place_options(b)
    except ToolError:
        return Proposal(can_change=False, problem="We could not look up places for this city just now. "
                        "Check your internet connection and try again in a minute.")
    empty = [c for c in b.destinations if all(p.city != c for p in places.values())]
    if empty and any(load_places()[p].city in empty for p in b.skip):
        return Proposal(problem=f"You removed every place we know in {' and '.join(empty)}. Put some back to continue.")
    if empty:
        return Proposal(can_change=False, problem=f"We found no known sights in {' and '.join(empty)}. Please choose a bigger city nearby.")

    routes = transport_options(b)
    if not routes:
        return Proposal(problem=no_transport(b))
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

    ids, note = pick(llm, "itinerary", f"Order places to visit for {who}. They like: {', '.join(b.likes or ['anything'])}.",
                     {p.id: f"{p.name}, {p.city}, {p.type}, {'outdoor' if p.outdoor else 'indoor'}"
                      for p in places.values()}, most=8)
    log("itinerary", note)
    ranking = [places[i] for i in [*b.must_visit, *ids, *places] if i in places]
    ranking = list({p.id: p for p in ranking}.values())

    trip, report, gap = combine(b, chosen, order, ranking)
    if trip is None and gap:
        return Proposal(budget_gap=gap, problem=f"Your budget of ₹{b.budget:,.0f} is ₹{gap:,.0f} too small. "
                        "We tried every hotel level up to yours, the best routes we found, and leaving out paid visits.")
    if trip is None:
        reasons = "; ".join(dict.fromkeys(p.message for p in report.problems)) or "there is no time left to visit anything"
        return Proposal(problem=f"We could not make a valid plan: {reasons}.")
    trip.ways, trip.tips = ways_for(b), tips_for(b, trip)
    visits = [i for i in trip.items if i.place_id]
    if len(visits) > 6:  # one line each would be a wall of text
        unsure = [i.name for i in visits if not places[i.place_id].verified]
        warnings = [*(w for w in report.warnings if not w.startswith("Opening hours")),
                    f"Opening hours and entry fees are not confirmed for {', '.join(unsure)}"]
    else:
        warnings = [*report.warnings, *(f"Entry fee of {places[i.place_id].name} is unknown"
                                        for i in visits if places[i.place_id].entry_fee is None)]
    if min(i.level for i in trip.items if i.type == "hotel") < b.hotel_level if any(
            i.type == "hotel" for i in trip.items) else False:
        warnings.insert(0, "The hotel is a level lower than you asked for, to stay within the budget")
    return Proposal(trip=trip, warnings=list(dict.fromkeys(warnings)))


def ways_out(b: Brief, gap: float | None = None) -> list[dict]:
    """Changes that really lead to a valid plan. Each one is tried first."""
    ideas = [("Put back the places you removed", {"skip": []})] if b.skip and not gap else []
    for mode in [m for m in MODES if m in b.forbidden_modes] if not gap else []:
        ideas.append((f"Go by {by([mode])} instead", {"forbidden_modes": [m for m in MODES if m != mode]}))
    if len(b.forbidden_modes) > 1 and len(b.destinations) > 1:
        ideas.append(("Use any transport", {"forbidden_modes": []}))
    if gap:
        more = math.ceil(gap / 100) * 100
        ideas.append((f"Add ₹{more:,.0f} to the budget", {"budget": b.budget + more}))
        if not {"train"} & set(b.forbidden_modes) and len(b.forbidden_modes) < 2:  # slower, but often much cheaper
            ideas.append(("Go by train", {"forbidden_modes": ["bus", "flight"]}))
    if b.days > MAX_DAYS:
        ideas += [(f"Make it {n} days", {"days": n}) for n in (MAX_DAYS, STANDARD_DAYS)]
    elif b.days > len(b.destinations):
        ideas.append((f"Make it {b.days - 1} day{'s' * (b.days > 2)}", {"days": b.days - 1}))
    if len(b.destinations) > b.days:
        ideas.append((f"Visit only {' and '.join(b.destinations[:b.days])}", {"destinations": b.destinations[:b.days]}))
    if len(b.destinations) > 1:
        ideas.append((f"Leave out {b.destinations[-1]}", {"destinations": b.destinations[:-1]}))
    if b.hotel_level > 1:
        ideas.append(("Take a budget hotel", {"hotel_level": 1}))
    if len(b.destinations) < b.days < MAX_DAYS:
        ideas.append((f"Make it {b.days + 1} days", {"days": b.days + 1}))
    ideas += [(f"Raise the budget to ₹{b.budget * m:,.0f}", {"budget": b.budget * m}) for m in (1.5, 2, 3)]
    rules, works, budget_added = LLM(provider="rules"), [], False
    for label, patch in ideas:
        if len(works) == 4 or ("budget" in patch and budget_added):
            continue
        places = load_places()
        changed = b.model_copy(update=patch)
        changed.must_visit = [m for m in changed.must_visit if places[m].city in changed.destinations]
        if "forbidden_modes" in patch and "budget" in b.assumptions:
            changed.budget = usual_budget(changed)  # our own guess was for another kind of transport
        made = propose(changed, rules)
        if made.budget_gap and "forbidden_modes" in patch:
            patch = {**patch, "budget": math.ceil((changed.budget + made.budget_gap) / 500) * 500}
            label += f", with a budget of ₹{patch['budget']:,.0f}"
            made = propose(changed.model_copy(update=patch), rules)
        if gap and "forbidden_modes" in patch and patch.get("budget", 0) >= b.budget + gap:
            continue  # not cheaper, so it does not help
        if made.trip:
            budget_added |= "budget" in patch and "forbidden_modes" not in patch
            works.append({"label": label, "patch": {**patch, "must_visit": changed.must_visit}})
    return works
