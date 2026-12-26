"""MCP server: transport, hotels and places.

Our five cities use SIMULATED data. Every other city uses open data with ESTIMATED
times and prices, see core/world.py.

Read-only on purpose: there is no tool to book, pay or send anything.
"""
import json
from datetime import date, datetime, time, timedelta

from mcp.server import MCPServer

from ..config import DATA
from ..core import world
from ..core.places import load_places

mcp = MCPServer("travel-data")


def _load(name: str) -> dict:
    return json.loads((DATA / "simulated" / f"{name}.json").read_text(encoding="utf-8"))


@mcp.tool()
def search_transport(from_city: str, to_city: str, day: date, people: int,
                     modes: list[str] | None = None) -> list[dict]:
    """Trains, buses and flights leaving on a day, simulated or estimated. Cost is for everyone."""
    if people < 1:
        raise ValueError("people must be at least 1")
    if not (world.is_home(from_city) and world.is_home(to_city)):
        return world.rides(from_city, to_city, day, people, modes or ["train", "bus", "flight"])
    found = []
    for s in _load("transport")["services"]:
        if (s["from_city"].lower(), s["to_city"].lower()) != (from_city.lower(), to_city.lower()):
            continue
        if modes and s["mode"] not in modes:
            continue
        start = datetime.combine(day, time.fromisoformat(s["depart"]))
        found.append({
            "service_id": s["service_id"], "mode": s["mode"],
            "from_city": s["from_city"], "to_city": s["to_city"],
            "start": start.isoformat(), "end": (start + timedelta(minutes=s["minutes"])).isoformat(),
            "cost": s["price_per_person"] * people, "source": "simulated"})
    return found


@mcp.tool()
def search_hotels(city: str, checkin: date, nights: int, rooms: int = 1,
                  level: int | None = None) -> list[dict]:
    """Simulated or estimated hotels. Level 1 is budget, 2 mid-range, 3 comfort. Cost is the full stay."""
    if nights < 1 or rooms < 1:
        raise ValueError("nights and rooms must be at least 1")
    if not world.is_home(city):
        return _typical_hotels(city, checkin, nights, rooms, level)
    found = []
    for h in _load("hotels")["hotels"]:
        if h["city"].lower() != city.lower() or (level is not None and h["level"] != level):
            continue
        at = lambda day, field: datetime.combine(day, time.fromisoformat(h[field])).isoformat()
        found.append({
            "hotel_id": h["hotel_id"], "name": h["name"], "city": h["city"], "level": h["level"],
            "start": at(checkin, "checkin"), "latest_checkin": at(checkin, "latest_checkin"),
            "end": at(checkin + timedelta(days=nights), "checkout"),
            "cost": h["price_per_room_night"] * nights * rooms,
            "late_arrival_fee": h["late_arrival_fee"], "source": "simulated"})
    return found


def _typical_hotels(city: str, checkin: date, nights: int, rooms: int, level: int | None) -> list[dict]:
    """No free source has real room prices, so these are typical ranges, not real hotels."""
    if world.find(city) is None:
        return []
    found = []
    for n, name in world.LEVELS.items():
        if level in (None, n):
            low, middle, high = world.room_price(city, n)
            found.append({
                "hotel_id": f"EST-HOTEL-{n}", "name": f"{name} hotel in {city}", "city": city, "level": n,
                "start": datetime.combine(checkin, time(14)).isoformat(),
                "latest_checkin": datetime.combine(checkin + timedelta(days=1), time(6)).isoformat(),
                "end": datetime.combine(checkin + timedelta(days=nights), time(11)).isoformat(),
                "cost": middle * nights * rooms, "late_arrival_fee": 0, "source": "estimated",
                "price_note": f"₹{low:,} to ₹{high:,} a room a night, {rooms} room{'s' * (rooms > 1)}"})
    return found


@mcp.tool()
def find_routes(from_city: str, to_city: str) -> list[dict]:
    """Ways between two cities, direct first, then with changes. Prices are estimates for one person."""
    if world.is_home(from_city) and world.is_home(to_city):
        return []
    return world.ways(from_city, to_city)


@mcp.tool()
def list_places(city: str, type: str | None = None) -> list[dict]:
    """Places to visit. A null value means unknown: say so, do not guess."""
    if not world.is_home(city.title()):
        world.places_of(city)  # looked up once, then saved
    return [p.model_dump(mode="json") for p in load_places(city).values()
            if type is None or p.type == type]


if __name__ == "__main__":
    mcp.run()
