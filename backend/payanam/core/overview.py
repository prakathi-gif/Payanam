"""The trip at a glance: nights in each city, and travel days counted apart from days to explore."""
from datetime import date, timedelta

from .models import Trip


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def overview(trip: Trip) -> dict:
    rides = sorted((i for i in trip.items if i.type == "transport" and i.active), key=lambda i: i.starts)
    hotels = [i for i in trip.items if i.type == "hotel" and i.active]
    visited = {i.start.date() for i in trip.items if i.type == "activity" and i.active}
    travel = {d for r in rides for d in _days(r.start.date(), r.end.date())}
    stops, explore = [], set()
    for ride, onward in zip(rides, rides[1:]):
        here = _days(ride.end.date(), onward.start.date())
        hotel = next((h for h in hotels if ride.id in h.depends_on), None)
        stops.append({"city": ride.city, "arrive": ride.end.date(), "leave": onward.start.date(),
                      "nights": (hotel.end.date() - hotel.start.date()).days if hotel else 0})
        explore |= set(here) - travel
    return {"stops": [{**s, "arrive": s["arrive"].isoformat(), "leave": s["leave"].isoformat()} for s in stops],
            "travel_days": len(travel), "stay_days": len(explore),
            "free_days": [d.isoformat() for d in sorted(explore - visited)]}
