"""The cancelled-train example from the specification. Everything is SIMULATED,
including the boat tour and the walk, which are not real places.

Run it:  python -m payanam.scenario
"""
from datetime import datetime

from .core.changes import apply_disruption
from .core.coordinator import Offers, choose
from .core.models import Change, Disruption, FixedRules, Item, Offer, Trip, Weights
from .core.places import Place


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, day, hour, minute)


def make_trip(activity_weight: float = 5) -> Trip:
    return Trip(
        request="Chennai to Madurai with a budget of 15,000",
        rules=FixedRules(budget=15000), reserve=2000,
        weights=Weights(activity=activity_weight, hotel=3, arrival=4),
        items=[
            Item(id="train", type="transport", name="Night train", city="Madurai", from_city="Chennai",
                 mode="train", service_id="SIM-T1", start=at(8, 22), end=at(9, 8), cost=3000, source="simulated"),
            Item(id="hotel", type="hotel", name="Mid-range hotel", city="Madurai", level=2,
                 start=at(9, 12), end=at(10, 11), latest_checkin=at(9, 23), cost=6000,
                 depends_on=["train"], source="simulated"),
            Item(id="walk", type="activity", name="Morning food walk", city="Madurai", place_id="sim-walk",
                 start=at(9, 9), end=at(9, 11, 30), cost=2500, refund_share=0, value=0.6,
                 depends_on=["train"], source="simulated"),
            Item(id="boat", type="activity", name="Boat tour", city="Madurai", place_id="sim-boat", outdoor=True,
                 start=at(9, 16), end=at(9, 17, 30), cost=1500, value=0.4,
                 depends_on=["train"], source="simulated"),
        ])


PLACES = {
    "sim-walk": Place(id="sim-walk", city="Madurai", name="Morning food walk", type="food", outdoor=False),
    "sim-boat": Place(id="sim-boat", city="Madurai", name="Boat tour", type="boat", outdoor=True),
}

CATALOGUE = {
    "flight": Item(id="flight", type="transport", name="Flight", city="Madurai", from_city="Chennai",
                   mode="flight", service_id="SIM-F1", start=at(9, 6, 40), end=at(9, 8), cost=6500, source="simulated"),
    "bus": Item(id="bus", type="transport", name="Bus", city="Madurai", from_city="Chennai",
                mode="bus", service_id="SIM-B1", start=at(9, 3), end=at(9, 13), cost=3800, source="simulated"),
    "cheaper-hotel": Item(id="cheaper-hotel", type="hotel", name="Budget hotel", city="Madurai", level=1,
                          start=at(9, 12), end=at(10, 11), latest_checkin=at(9, 23), cost=4500, source="simulated"),
}

CANCELLED = Disruption(kind="transport_cancelled", item_id="train", reason="The train was cancelled",
                       source="simulated")


def make_offers() -> Offers:
    return {
        "transport": [
            Offer(agent="transport", offer_id="T1", description="Flight instead of the train",
                  changes=[Change(item_id="train", action="replace", option_id="flight")]),
            Offer(agent="transport", offer_id="T2", description="Bus, missing the first morning",
                  changes=[Change(item_id="train", action="replace", option_id="bus"),
                           Change(item_id="walk", action="miss")]),
        ],
        "hotel": [Offer(agent="hotel", offer_id="H1", description="Hotel one level lower",
                        changes=[Change(item_id="hotel", action="replace", option_id="cheaper-hotel")])],
        "itinerary": [Offer(agent="itinerary", offer_id="I1", description="Skip the boat tour",
                            changes=[Change(item_id="boat", action="drop")])],
    }


def main() -> None:
    print("SIMULATED DATA: the cancelled train from the specification")
    for weight in (5, 10):
        trip = make_trip(weight)
        damaged, _ = apply_disruption(trip, CANCELLED)
        valid, rejected = choose(trip, damaged, make_offers(), CATALOGUE, PLACES)
        print(f"\nActivity weight {weight}")
        for i, c in enumerate(valid):
            print(f"  {'WINNER ' if i == 0 else 'valid  '} {'+'.join(c.offer_ids):10} "
                  f"total {c.cost:>7,.0f}  loss {c.loss.total:g}")
        for c in rejected:
            total = f"{c.cost:>7,.0f}" if c.cost is not None else "    n/a"
            print(f"  rejected {'+'.join(c.offer_ids) or 'no change':10} total {total}  {c.problems[0].message}")


if __name__ == "__main__":
    main()
