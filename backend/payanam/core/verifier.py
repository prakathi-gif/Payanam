"""Checks every rule in plain Python. Returns problems, never fixes them."""
from datetime import timedelta
from math import asin, cos, radians, sin, sqrt

from pydantic import BaseModel

from .changes import blocked_by
from .graph import in_cycle
from .models import AGENT_FOR, Item, Problem, Trip
from .places import Place
from .world import first_night

# Assumptions for local travel, not measurements.
CITY_SPEED_KMH = 20
ROAD_FACTOR = 1.4  # roads are longer than a straight line
UNKNOWN_TRAVEL_MINUTES = 30


class Report(BaseModel):
    problems: list[Problem] = []
    warnings: list[str] = []

    @property
    def ok(self) -> bool:
        return not self.problems


def travel_minutes(a: Item, b: Item) -> float:
    if a.place_id and a.place_id == b.place_id:
        return 0
    if None in (a.lat, a.lon, b.lat, b.lon):
        return UNKNOWN_TRAVEL_MINUTES
    lat1, lon1, lat2, lon2 = map(radians, (a.lat, a.lon, b.lat, b.lon))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    km = 2 * 6371 * asin(sqrt(h)) * ROAD_FACTOR
    return km / CITY_SPEED_KMH * 60


def verify(trip: Trip, places: dict[str, Place]) -> Report:
    report = Report()

    def fail(rule: str, message: str, item: Item | None = None, **extra):
        report.problems.append(Problem(
            rule=rule, message=message, item_id=item.id if item else None,
            agent=AGENT_FOR[item.type] if item else extra.pop("agent", None), **extra))

    _budget(trip, fail, report)
    _fixed_rules(trip, fail)
    _disruptions(trip, fail)
    _dependencies(trip, fail)
    _nights(trip, fail)
    _schedule(trip, fail)
    _opening_hours(trip, places, fail, report)
    return report


def _budget(trip, fail, report):
    over = round(trip.total - trip.rules.budget, 2)
    if over > 0:
        fail("budget", f"{over:,.0f} over budget", shortfall=over)
    elif trip.rules.budget - trip.total < trip.reserve:
        left = trip.rules.budget - trip.total
        report.warnings.append(f"Uses the reserve: {left:,.0f} left of {trip.reserve:,.0f}")


def _fixed_rules(trip, fail):
    visited = {i.place_id for i in trip.items if i.type == "activity" and i.active}
    for place_id in trip.rules.must_visit:
        if place_id not in visited:
            fail("must_visit", f"must-visit place {place_id} is not in the plan", agent="itinerary")
    for item in trip.items:
        if item.active and item.mode in trip.rules.forbidden_modes:
            fail("forbidden_mode", f"{item.id} uses a {item.mode}, which is not allowed", item)


def _disruptions(trip, fail):
    for item in trip.items:
        if item.status in ("cancelled", "at_risk"):
            fail("unresolved", f"{item.id} ({item.name}) is still {item.status}", item)
        elif item.active:
            for event in trip.disruptions:
                if blocked_by(item, event):
                    fail("unresolved", f"{item.id} still runs into: {event.reason}", item)


def _dependencies(trip, fail):
    by_id = {i.id: i for i in trip.items}
    for item_id in in_cycle(trip):
        fail("dependency", f"{item_id} is in a dependency loop", by_id[item_id])
    for item in trip.items:
        if not item.active:
            continue
        for parent_id in item.depends_on:
            parent = by_id.get(parent_id)
            if parent is None or not parent.active:
                fail("dependency", f"{item.id} depends on {parent_id}, which is not happening", item)
            elif item.type == "hotel":
                # A hotel's start is when check-in opens, so arriving later is
                # fine until check-in shuts.
                if parent.end > (item.latest_checkin or item.end):
                    fail("dependency", f"{parent_id} arrives after check-in closes at {item.id}", item)
                elif item.source == "estimated" and first_night(parent.end) < item.start.date():
                    fail("hotel_night", f"no hotel for the night of {first_night(parent.end):%d %b}", item)
            elif parent.end > item.start:
                fail("dependency", f"{item.id} starts before {parent_id} ends", item)


def _nights(trip, fail):
    """A hotel may only be dropped when nobody sleeps in that city any more."""
    for hotel in trip.items:
        if hotel.type != "hotel" or hotel.status != "dropped" or not hotel.depends_on:
            continue
        ride = next((i for i in trip.items if i.id == hotel.depends_on[0]), None)
        if ride is None or not ride.active:
            continue
        night = first_night(ride.end) if hotel.source == "estimated" else ride.end.date()
        leaving = [i.start.date() for i in trip.items
                   if i.type == "transport" and i.active and i.from_city == hotel.city and i.start >= ride.end]
        if night < min([hotel.end.date(), *leaving]) and not any(
                h.type == "hotel" and h.active and h.city == hotel.city and h.start.date() <= night < h.end.date() for h in trip.items):
            fail("hotel_night", f"no hotel for the night of {night:%d %b}", hotel)


def _schedule(trip, fail):
    timed = sorted((i for i in trip.items if i.active and i.type != "hotel"),
                   key=lambda i: (i.starts, i.ends))
    if not timed:
        return
    first_ride = next((i for i in timed if i.type == "transport"), None)
    here = first_ride.from_city if first_ride else timed[0].city
    previous = None
    for item in timed:
        needed_city = item.from_city if item.type == "transport" else item.city
        if needed_city != here:
            fail("location", f"{item.id} is in {needed_city} but the traveller is in {here}", item)
        if previous:
            # Activities are easier to shift than a train, so blame those first.
            blame = previous if item.type == "transport" and previous.type == "activity" else item
            gap = item.starts - previous.ends
            if gap < timedelta(0):
                fail("overlap", f"{item.id} overlaps {previous.id}", blame)
            elif gap < timedelta(minutes=travel_minutes(previous, item)):
                fail("travel_time", f"not enough time from {previous.id} to {item.id}", blame)
        here = item.city
        if previous is None or item.ends > previous.ends:
            previous = item


def _opening_hours(trip, places, fail, report):
    for item in trip.items:
        if item.type != "activity" or not item.active:
            continue
        place = places.get(item.place_id)
        if place is None:
            fail("unknown_place", f"{item.place_id} is not in our data", item)
            continue
        if place.city != item.city:
            fail("unknown_place", f"{place.name} is in {place.city}, not {item.city}", item)
        reason = place.problem_at(item.start, item.end)
        if reason:
            fail("opening_hours", reason, item)
        if place.opening_hours is None:
            report.warnings.append(f"Opening hours of {place.name} are unknown")
        elif not place.verified:
            report.warnings.append(f"Opening hours of {place.name} are not verified")
