"""Finds free time for a visit. Used for the first plan and for repairs."""
from datetime import date, datetime, time, timedelta

from .changes import blocked_by
from .models import Item, Trip
from .places import Place
from .verifier import travel_minutes
from .world import is_home, local_time, offset

DEFAULT_VISIT_MINUTES = 90  # our assumption when the visit length is unknown
DAY = (time(8), time(20))
CAUTIOUS_DAY = (time(9), time(17))  # used when opening hours are unknown
STEP = timedelta(minutes=30)
AFTER_ARRIVAL = timedelta(minutes=30)


def place_value(place: Place, likes: list[str], must_visit: list[str]) -> float:
    """How much a visit counts in the loss. Set by code, never by a model."""
    if place.id in must_visit:
        return 1.5
    liked = 1.0 if not likes or place.type in likes else 0.5
    # In our own cities the few sights checked by hand are the ones people come for.
    return liked * 0.7 if place.id.startswith("wd-") and is_home(place.city) else liked


def make_activity(item_id: str, place: Place, start: datetime, trip: Trip, depends_on: list[str]) -> Item:
    return Item(
        id=item_id, type="activity", name=place.name, city=place.city, place_id=place.id,
        start=start, end=start + timedelta(minutes=place.visit_minutes or DEFAULT_VISIT_MINUTES),
        cost=(place.entry_fee or 0) * trip.people, outdoor=place.outdoor, lat=place.lat, lon=place.lon,
        value=place_value(place, trip.likes, trip.rules.must_visit), depends_on=depends_on, source="replay",
        start_offset=offset(place.city, start), end_offset=offset(place.city, start))


def stays(trip: Trip, city: str) -> list[tuple[datetime, datetime, str | None]]:
    """When the traveller is in a city: (from, until, id of the ride in)."""
    rides = sorted((i for i in trip.items if i.type == "transport" and i.active), key=lambda i: i.starts)
    if not rides:
        timed = [i for i in trip.items if i.type == "activity" and i.city == city]
        if not timed:
            return []
        return [(datetime.combine(min(i.start for i in timed).date(), time(0)),
                 datetime.combine(max(i.end for i in timed).date(), time(23, 59)), None)]
    found = []
    for i, ride in enumerate(rides):
        if ride.city == city and i + 1 < len(rides):
            found.append((ride.end + AFTER_ARRIVAL, rides[i + 1].start - AFTER_ARRIVAL, ride.id))
    return found


def find_slot(trip: Trip, place: Place, item_id: str, days: list[date] | None = None,
              avoid: tuple[datetime, datetime] | None = None) -> Item | None:
    """The first time this visit fits: open, free, reachable and not disrupted."""
    others = [i for i in trip.items if i.active and i.type != "hotel" and i.id != item_id]
    now = max((e.known_at for e in trip.disruptions if e.known_at), default=None)  # no visits in the past
    opens, closes = DAY if place.opening_hours else CAUTIOUS_DAY
    now = now and local_time(now, place.city)
    for arrive, leave, ride_id in stays(trip, place.city):
        for day in (arrive.date() + timedelta(days=n) for n in range((leave.date() - arrive.date()).days + 1)):
            if days is not None and day not in days:
                continue
            start = datetime.combine(day, opens)
            same_day = [i for i in others if i.type == "activity" and i.start.date() == day]
            usable = len(same_day) < trip.per_day
            while usable and start < datetime.combine(day, closes):
                visit = make_activity(item_id, place, start, trip, [ride_id] if ride_id else [])
                if (start >= arrive and (now is None or start >= now) and visit.end <= min(leave, datetime.combine(day, closes))
                        and place.problem_at(visit.start, visit.end) is None
                        and not (avoid and visit.start < avoid[1] and visit.end > avoid[0])
                        and not any(blocked_by(visit, e) for e in trip.disruptions)
                        and all(_apart(visit, o) for o in others)):
                    return visit
                start += STEP
    return None


def _apart(visit: Item, other: Item) -> bool:
    if other.type == "activity" and other.city != visit.city:
        return True  # the ride between the two cities is checked instead
    first, second = (visit, other) if visit.start <= other.start else (other, visit)
    return second.start - first.end >= timedelta(minutes=travel_minutes(first, second))
