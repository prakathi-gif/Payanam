"""Ways to spend the money on the same trip: better seats, or a better hotel and food.

The route, the times and the visits stay the same. Only the class of the
rides, the hotels and the kind of food change. All prices are estimates.
"""
import math
from datetime import datetime

from ..tools import call_tool
from . import world
from .models import Item, Trip
from .names import airlines_between, hotels_for
from .overview import overview
from .places import load_places
from .trust import trust

# How many times the normal fare a better seat costs. Our own assumption.
BETTER_SEAT = {"flight": 3.5, "train": 2.5}
SEAT_NAME = {"flight": "Business class", "train": "First class"}
FOOD = {"simple": (500, 900), "good": (1800, 3500)}  # our guess for one person and day in India
FOOD_NAME = {"simple": "Simple local meals", "good": "Good restaurants"}
NAMES = ["seats", "stay", "saver"]


def fare_in(mode: str, normal: float, cabin: str) -> float:
    return round(normal * BETTER_SEAT.get(mode, 1) / 100) * 100 if cabin == "business" and mode in BETTER_SEAT else normal


def seat(item: Item, cabin: str) -> Item:
    """The same normal-class ride, in the class of this trip."""
    if cabin != "business" or item.mode not in BETTER_SEAT:
        return item
    cost = fare_in(item.mode, item.cost, cabin)
    return item.model_copy(update={"cost": cost, "price": cost, "cabin": SEAT_NAME[item.mode], "normal_cost": item.cost})


def _normal(item: Item) -> Item:
    if item.normal_cost is None:
        return item
    return item.model_copy(update={"cost": item.normal_cost, "price": item.normal_cost, "cabin": None, "normal_cost": None})


def _rooms(trip: Trip, old: Item, level: int) -> Item:
    from ..agents.planning import hotel_item
    from ..agents.request import rooms_for
    nights = (old.end.date() - old.start.date()).days
    if old.level == level or nights < 1:
        return old
    found = call_tool("hotel", "search_hotels", city=old.city, checkin=old.start.date(), nights=nights, rooms=rooms_for(trip.people), level=level)
    if not found:
        return old
    new = hotel_item(old.id, found[0], list(old.depends_on))
    if old.latest_checkin and new.latest_checkin and old.latest_checkin > new.latest_checkin:  # a late arrival we arranged earlier
        cost = new.cost + found[0]["late_arrival_fee"]
        new = new.model_copy(update={"latest_checkin": old.latest_checkin, "cost": cost, "price": cost})
    return new


def variant(trip: Trip, plan: str) -> Trip:
    """The same trip as one of the plans in NAMES."""
    if plan not in NAMES:
        raise ValueError("unknown plan")
    new = trip.model_copy(deep=True)
    hotels = [i.level for i in trip.items if i.type == "hotel" and i.active]
    if new.base_level is None:
        new.base_level = min(hotels, default=2)
    level = {"seats": min(2, new.base_level), "stay": 3, "saver": new.base_level}[plan]
    new.plan, new.cabin, new.food = plan, "business" if plan == "seats" else "economy", "good" if plan == "stay" else "simple"
    for n, i in enumerate(new.items):
        if i.active and i.type == "transport":
            new.items[n] = i if new.cabin == trip.cabin else seat(_normal(i), new.cabin)
        elif i.active and i.type == "hotel":
            new.items[n] = _rooms(trip, i, level)
    new.reserve = max(0, min(round(new.rules.budget * 0.1), new.rules.budget - new.total))
    return new


def choose(trip: Trip, plan: str) -> Trip:
    """The chosen plan. If it costs more than the budget, the budget is raised to fit, as the button said."""
    new = variant(trip, plan)
    new.rules.budget = budget_for(new)
    new.reserve = max(0, min(round(new.rules.budget * 0.1), new.rules.budget - new.total))
    return new


def budget_for(trip: Trip) -> float:
    """The budget, or enough for this plan with a tenth to spare, so a repair is still possible."""
    return trip.rules.budget if trip.total <= trip.rules.budget else math.ceil(trip.total * 1.1 / 1000) * 1000


def food_cost(trip: Trip) -> tuple[int, int]:
    """For everyone and the whole stay. Not part of the total."""
    low = high = 0.0
    for stop in overview(trip)["stops"]:
        days = (datetime.fromisoformat(stop["leave"]) - datetime.fromisoformat(stop["arrive"])).days + 1
        factor = world.cost_factor(stop["city"]) * trip.people * days
        low, high = low + FOOD[trip.food][0] * factor, high + FOOD[trip.food][1] * factor
    return round(low / 100) * 100, round(high / 100) * 100


def options(trip: Trip) -> list[tuple[str, Trip]]:
    """Two or three plans that really differ."""
    found, seen = [], set()
    for plan in NAMES:
        new = variant(trip, plan)
        if plan == "seats" and not any(i.cabin for i in new.items if i.active):
            continue  # buses have no better seats
        if plan == "stay" and not any(i.type == "hotel" and i.active for i in new.items):
            continue
        key = (new.cabin, tuple(i.level for i in new.items if i.type == "hotel" and i.active))
        if key not in seen:
            seen.add(key)
            found.append((plan, new))
    return found


def describe(trip: Trip) -> dict:
    """What one plan card says."""
    active = [i for i in trip.items if i.active]
    cost = lambda kind: sum(i.cost for i in active if i.type == kind)
    rides = [i for i in active if i.type == "transport"]
    hotels = [i for i in active if i.type == "hotel"]
    return {"id": trip.plan, "total": trip.total, "travel": cost("transport"), "hotel": cost("hotel"),
            "seats": next((i.cabin for i in rides if i.cabin), None) or "Normal tickets",
            "stay": f"{ {1: 'Budget', 2: 'Normal', 3: 'Luxury'}[max(i.level for i in hotels)]} hotel" if hotels else "No hotel needed",
            "food": FOOD_NAME[trip.food], "food_cost": food_cost(trip), "over": max(0, trip.total - trip.rules.budget), "new_budget": budget_for(trip)}


def look_up(trip: Trip) -> dict:
    """Real airline and hotel names for this plan, with a fair price range next to each."""
    flights, hotels, seen = [], [], set()
    for i in sorted((i for i in trip.items if i.active), key=lambda i: i.starts):
        if i.type == "transport" and i.mode == "flight" and len(i.airports) > 1:
            each, cities = i.cost / trip.people, [i.from_city, *i.via, i.city]
            flights.append({"name": i.name, "seat": i.cabin or "Economy", "planned": round(each), "low": round(each * 0.75 / 100) * 100,
                            "high": round(each * 1.5 / 100) * 100,
                            "links": [{"from": a, "to": b, "airlines": airlines_between(x, y)[:5]}
                                      for a, b, x, y in zip(cities, cities[1:], i.airports, i.airports[1:])]})
        elif i.type == "hotel" and (i.city, i.level) not in seen:
            seen.add((i.city, i.level))
            nights = max(1, (i.end.date() - i.start.date()).days)
            low, middle, high = world.room_price(i.city, i.level)
            if i.source == "simulated":  # our sample hotels have one price
                low = middle = high = round(i.cost / nights / -(-trip.people // 2))
            hotels.append({"city": i.city, "number": i.level, "level": {1: "Budget", 2: "Normal", 3: "Luxury"}[i.level], "low": low, "high": high, "planned": middle,
                           "names": hotels_for(i.city, i.level)})
    return {"flights": flights, "hotels": hotels}


def compare(trip: Trip) -> list[dict]:
    """Every plan with its full trip, for the screen."""
    places = load_places()
    return [{**describe(new), "trip": new.model_dump(mode="json", exclude={"history"}), "names": look_up(new), "trust": trust(new, places)} for _, new in options(trip)]
