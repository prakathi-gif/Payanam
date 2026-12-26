"""Understands a typed disruption. Buttons send a ready-made one instead."""
import re
from datetime import datetime, time
from typing import Literal

from pydantic import BaseModel

from ..core.models import Disruption, Trip
from ..llm.provider import LLM, LLMUnavailable
from .base import SAFETY, data

MAX_LENGTH = 500


class Reading(BaseModel):
    kind: Literal["transport_cancelled", "transport_delayed", "place_closed", "bad_weather", "unclear"]
    item_id: str | None
    delay_minutes: int | None


def read_disruption(llm: LLM, trip: Trip, text: str) -> tuple[Disruption, str]:
    """Return the disruption and how it was read. Raises ValueError if unclear."""
    text = text.strip()
    if not text or len(text) > MAX_LENGTH:
        raise ValueError(f"Please describe the problem in 1 to {MAX_LENGTH} characters.")
    items = [i for i in trip.items if i.active and i.type != "hotel"]
    listed = "\n".join(f"{i.id}: {i.type}, {i.name}, {i.start:%a %d %b %H:%M}" for i in items)

    def check(r: Reading):
        if r.kind != "unclear" and r.item_id not in {i.id for i in items}:
            raise ValueError("item_id must be one of the listed ids")
    try:
        reading = llm.ask("disruption", (
            "Classify a travel problem and name the one planned item it hits. For bad weather, name an outdoor "
            f"activity on that day. Answer unclear if it is not a travel problem. {SAFETY}"),
            f"Plan:\n{data(listed)}\nThe traveller wrote:\n{data(text)}", Reading, check)
        how = "model"
    except LLMUnavailable as error:
        reading, how = _read_with_rules(text, items), f"rules ({error})"
    if reading.kind == "unclear":
        raise ValueError("I could not tell what went wrong. Try naming the train, bus, flight or place.")
    return make_disruption(trip, reading.kind, reading.item_id, reading.delay_minutes or 0, text), how


def make_disruption(trip: Trip, kind: str, item_id: str, delay: int = 0, reason: str = "") -> Disruption:
    """Dates and places come from the trip, never from a model."""
    item = trip.item(item_id)
    day = {"start": datetime.combine(item.start.date(), time(0)), "end": datetime.combine(item.start.date(), time(23, 59))}
    if kind.startswith("transport"):
        if item.type != "transport":
            raise ValueError(f"{item.name} is not a train, bus or flight.")
        if kind == "transport_delayed" and not 0 < delay <= 48 * 60:
            raise ValueError("How long is the delay? Please give a number of hours or minutes.")
        return Disruption(kind=kind, item_id=item_id, delay_minutes=delay if kind == "transport_delayed" else 0,
                          reason=reason or f"{item.name} {'is late' if delay else 'was cancelled'}", source="simulated")
    if item.type != "activity":
        raise ValueError(f"{item.name} is not a place to visit.")
    if kind == "place_closed":
        return Disruption(kind=kind, place_id=item.place_id, reason=reason or f"{item.name} is closed that day",
                          source="simulated", **day)
    return Disruption(kind=kind, city=item.city, reason=reason or f"Bad weather in {item.city}", source="simulated", **day)


def _read_with_rules(text: str, items) -> Reading:
    low = text.lower()
    words = set(re.findall(r"[a-z]{4,}", low))
    rides = [i for i in items if i.type == "transport"]
    visits = [i for i in items if i.type == "activity"]

    def best(options, must_match=False):
        def score(i):
            name = set(re.findall(r"[a-z]{4,}", i.name.lower())) - {"simulated", "temple", "museum"}
            return len(name & words) + (i.mode is not None and i.mode in low)
        found = max(options, key=score, default=None)
        return found if found and (score(found) or not must_match or len(options) == 1) else None
    unclear = Reading(kind="unclear", item_id=None, delay_minutes=None)
    ride = best(rides)
    if re.search(r"return|home|back", low) and rides:
        ride = rides[-1]
    if re.search(r"\brain|storm|cyclone|weather|flood", low):
        target = best([i for i in visits if i.outdoor])
        return Reading(kind="bad_weather", item_id=target.id, delay_minutes=None) if target else unclear
    if "clos" in low:  # guessing the wrong place would change a visit that is fine
        target = best(visits, must_match=True)
        return Reading(kind="place_closed", item_id=target.id, delay_minutes=None) if target else unclear
    if "cancel" in low and ride:
        return Reading(kind="transport_cancelled", item_id=ride.id, delay_minutes=None)
    if re.search(r"late|delay", low) and ride:
        amount = re.search(r"(\d+(?:\.\d+)?)\s*(h|m)", low)
        minutes = int(float(amount.group(1)) * (60 if amount.group(2) == "h" else 1)) if amount else 0
        return Reading(kind="transport_delayed", item_id=ride.id, delay_minutes=minutes)
    return unclear
