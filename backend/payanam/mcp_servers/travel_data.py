"""MCP server: SIMULATED transport and hotels, plus our city places.

Read-only on purpose: there is no tool to book, pay or send anything.
"""
import json
from datetime import date, datetime, time, timedelta

from mcp.server import MCPServer

from ..config import DATA
from ..core.places import load_places

mcp = MCPServer("travel-data")


def _load(name: str) -> dict:
    return json.loads((DATA / "simulated" / f"{name}.json").read_text(encoding="utf-8"))


@mcp.tool()
def search_transport(from_city: str, to_city: str, day: date, people: int,
                     modes: list[str] | None = None) -> list[dict]:
    """Simulated trains, buses and flights leaving on a day. Cost is for everyone."""
    if people < 1:
        raise ValueError("people must be at least 1")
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
    """Simulated hotels. Level 1 is budget, 2 mid-range, 3 comfort. Cost is the full stay."""
    if nights < 1 or rooms < 1:
        raise ValueError("nights and rooms must be at least 1")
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


@mcp.tool()
def list_places(city: str, type: str | None = None) -> list[dict]:
    """Places to visit. A null value means unknown: say so, do not guess."""
    return [p.model_dump(mode="json") for p in load_places(city).values()
            if type is None or p.type == type]


if __name__ == "__main__":
    mcp.run()
