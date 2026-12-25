"""Applying disruptions and offers to a copy of the trip. Never edits in place."""
from datetime import timedelta

from .models import AGENT_FOR, Change, Disruption, HistoryEntry, Item, Offer, Trip


class OfferError(ValueError):
    """An offer that cannot be applied at all."""


def apply_disruption(trip: Trip, event: Disruption) -> tuple[Trip, list[str]]:
    """Return the damaged trip and the ids of the items hit directly."""
    trip = trip.model_copy(deep=True)
    event = event.model_copy()
    hit = []

    if event.kind.startswith("transport"):
        item = trip.item(event.item_id)
        if item.type != "transport":
            raise ValueError(f"{item.id} is not transport")
        event.service_id = item.service_id
        hit.append(item.id)
        if event.kind == "transport_cancelled":
            item.status = "cancelled"
            item.cost *= 1 - event.refund_share
        else:
            delay = timedelta(minutes=event.delay_minutes)
            item.start += delay
            item.end += delay
            item.status = "delayed"
    else:
        for item in trip.items:
            if item.active and blocked_by(item, event):
                hit.append(item.id)
                if event.kind == "place_closed":
                    item.status = "cancelled"
                    item.cost *= 1 - event.refund_share
                else:
                    item.status = "at_risk"

    trip.disruptions.append(event)
    return trip, hit


def blocked_by(item: Item, event: Disruption) -> bool:
    """Would this item still run into the disruption?"""
    if event.kind == "transport_cancelled":
        return item.type == "transport" and item.service_id == event.service_id \
            and item.id == event.item_id
    if event.kind == "transport_delayed" or item.type != "activity":
        return False
    overlaps = item.start < event.end and item.end > event.start
    if event.kind == "place_closed":
        return overlaps and item.place_id == event.place_id
    return overlaps and item.outdoor and item.city == event.city


def apply_offers(trip: Trip, offers: list[Offer], catalogue: dict[str, Item]) -> Trip:
    """Apply one offer per agent. Raises OfferError if they clash."""
    trip = trip.model_copy(deep=True)
    touched = set()
    for offer in offers:
        for change in offer.changes:
            if change.item_id in touched:
                raise OfferError(f"two changes to {change.item_id}")
            touched.add(change.item_id)
            _apply(trip, offer, change, catalogue)
    return trip


def _apply(trip: Trip, offer: Offer, change: Change, catalogue: dict[str, Item]) -> None:
    try:
        old = trip.item(change.item_id)
    except KeyError:
        raise OfferError(f"unknown item {change.item_id}") from None

    owner = AGENT_FOR[old.type]
    # Transport may say "arriving late means missing this", nothing more.
    late_miss = offer.agent == "transport" and change.action == "miss"
    if owner != offer.agent and not late_miss:
        raise OfferError(f"{offer.agent} may not change {old.id}, it belongs to {owner}")
    if old.status in ("dropped", "missed"):
        raise OfferError(f"{old.id} is already {old.status}")
    if change.action == "miss" and old.type != "activity":
        raise OfferError("only an activity can be missed")

    # A cancelled item was already refunded. Otherwise we get back our share.
    kept_cost = old.cost if old.status == "cancelled" else old.cost * (1 - old.refund_share)

    if change.action == "miss":
        old.status = "missed"  # the money is gone
    elif change.action == "drop":
        old.status = "dropped"
        old.cost = kept_cost
    elif change.action == "move":
        if old.type != "activity":
            raise OfferError("only an activity can be moved")
        length = old.end - old.start
        old.start, old.end = change.new_start, change.new_start + length
        if old.status == "cancelled":
            old.cost = old.price + kept_cost
        old.status = "planned"
    else:
        option = catalogue.get(change.option_id)
        if option is None:
            raise OfferError(f"unknown option {change.option_id}")
        if option.type != old.type:
            raise OfferError(f"{change.option_id} is not a {old.type}")
        new = option.model_copy(deep=True, update={
            "id": old.id, "depends_on": list(old.depends_on),
            "cost": option.cost + kept_cost, "status": "planned",
        })
        trip.items[trip.items.index(old)] = new


def accept(before: Trip, repaired: Trip, reason: str) -> Trip:
    """Save the repaired plan as a new version and keep the old one in history."""
    new = repaired.model_copy(deep=True)
    new.history.append(HistoryEntry(
        version=before.version, reason=reason, items=[i.model_copy(deep=True) for i in before.items]))
    new.version = before.version + 1
    return new
