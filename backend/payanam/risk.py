"""Add-on 1: how fragile is this trip? A simple simulation, no language model.

ASSUMPTIONS, not data: we found no open source of delay figures to cite, so the
numbers below are our own guesses. Change them here if you find real ones.
"""
import random
from datetime import timedelta

from .core.models import Trip
from .core.verifier import travel_minutes

CHANCE_LATE = {"train": 0.35, "bus": 0.30, "flight": 0.20}
AVERAGE_DELAY_MINUTES = {"train": 50, "bus": 35, "flight": 45}  # when it is late
CHANCE_CANCELLED = {"train": 0.01, "bus": 0.01, "flight": 0.01}
SOURCE = "Our own assumptions, not measured data"


def risk(trip: Trip, runs: int = 2000, seed: int = 7) -> dict:
    rng = random.Random(seed)
    items = sorted((i for i in trip.items if i.active), key=lambda i: i.starts)
    broken = {i.id: 0 for i in items}
    trouble = 0
    for _ in range(runs):
        shift, bad = {}, set()
        for item in items:
            if item.type == "transport":
                delay = 0.0
                if rng.random() < CHANCE_CANCELLED[item.mode]:
                    bad.add(item.id)
                elif rng.random() < CHANCE_LATE[item.mode]:
                    delay = rng.expovariate(1 / AVERAGE_DELAY_MINUTES[item.mode])
                shift[item.id] = timedelta(minutes=delay)
            for parent_id in item.depends_on:
                parent = trip.item(parent_id)
                arrives = parent.end + shift.get(parent_id, timedelta())
                if parent_id in bad:
                    bad.add(item.id)
                elif item.type == "hotel":
                    if arrives > (item.latest_checkin or item.end):
                        bad.add(item.id)
                elif arrives + timedelta(minutes=0 if item.type == "transport" else travel_minutes(parent, item)) > item.start:
                    bad.add(item.id)
        for item_id in bad:
            broken[item_id] += 1
        trouble += bool(bad)
    weak = [{"item_id": i.id, "name": i.name, "chance": round(broken[i.id] / runs, 3)} for i in items if broken[i.id]]
    weak.sort(key=lambda w: -w["chance"])
    return {"chance_of_trouble": round(trouble / runs, 3), "weak_points": weak[:5], "runs": runs, "assumptions": SOURCE}
