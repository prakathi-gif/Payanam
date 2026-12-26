"""How far each part of a plan can be trusted. Facts about the data, not a made-up score."""
from .models import Trip
from .places import Place

WHY = {
    "live": ("Live", "Checked with the provider"),
    "replay": ("Saved", "Recorded earlier, not live"),
    "estimated": ("Estimated", "Worked out from distance and price levels, not a real fare or room"),
    "simulated": ("Simulated", "Sample data for the demo"),
}


def trust(trip: Trip, places: dict[str, Place]) -> dict:
    active = [i for i in trip.items if i.active]
    rows = []
    for kind, name in (("transport", "Travel"), ("hotel", "Hotels")):
        for source, (label, why) in WHY.items():
            cost = sum(i.cost for i in active if i.type == kind and i.source == source)
            if any(i.type == kind and i.source == source for i in active):
                rows.append({"part": name, "label": label, "why": why, "cost": cost})
    visits = [places[i.place_id] for i in active if i.place_id in places]
    if visits:
        known = sum(p.opening_hours is not None for p in visits)
        checked = sum(p.verified for p in visits)
        rows.append({"part": "Places", "label": "Confirmed" if checked == len(visits) else "Real places",
                     "why": f"Opening hours known for {known} of {len(visits)}, and checked by a person for {checked}", "cost": 0})
    priced = [i for i in active if i.type != "activity"]
    total = sum(i.cost for i in priced)
    live = sum(i.cost for i in priced if i.source == "live")
    return {"rows": rows, "live_share": round(100 * live / total) if total else 0}


def to_check(trip: Trip, places: dict[str, Place], warnings: list[str] = ()) -> dict:
    """What the traveller must find out before leaving, shown as the note at the top of a plan."""
    visits = [places[i.place_id] for i in sorted(trip.items, key=lambda i: i.start) if i.active and i.place_id in places]
    return {"fees": [p.name for p in visits if p.entry_fee is None], "hours": [p.name for p in visits if not p.verified],
            "other": [w for w in warnings if not w.startswith(("Opening hours", "Entry fee of"))]}
