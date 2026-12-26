"""Step C: each agent finds possible fixes in Python, then picks 2 to 3 to offer."""
from datetime import datetime, time, timedelta

from ..core.changes import apply_offers
from ..core.models import Change, Item, Offer, Problem, Trip
from ..core.places import Place
from ..core.plans import fare_in, seat
from ..core.scheduler import find_slot, make_activity
from ..core.verifier import travel_minutes
from ..core.world import first_night, is_home, local_time
from ..llm.provider import LLM
from ..tools import call_tool
from .base import pick
from .planning import hotel_item, ride_item
from .request import rooms_for

KNOWN_BEFORE = timedelta(hours=12)  # we assume a cancellation is known 12 hours ahead
Found = tuple[dict[str, Offer], dict[str, Item]]  # possible offers, and the options they use


def transport_fixes(before: Trip, damaged: Trip) -> Found:
    event = damaged.disruptions[-1]
    if not event.item_id:
        return {}, {}
    old = before.item(event.item_id)
    earliest = max(old.start - KNOWN_BEFORE, local_time(event.known_at, old.from_city) if event.known_at else datetime.min)
    if not old.depends_on:  # nobody can leave home before the day they planned to
        earliest = max(earliest, datetime.combine(old.start.date(), time(0)))
    allowed = [m for m in ("train", "bus", "flight") if m not in damaged.rules.forbidden_modes]
    rides = []
    for days in (-1, 0, 1):
        rides += call_tool("transport", "search_transport", from_city=old.from_city, to_city=old.city,
                           day=old.start.date() + timedelta(days=days), people=before.people, modes=allowed)
    options, offers = {}, {}
    # The cancelled departure itself is out, but the same service may run on another day.
    rides = [r for r in rides if datetime.fromisoformat(r["start"]) >= earliest
             and not (r["service_id"] == old.service_id and r["start"][:10] == old.start.date().isoformat())]
    rides.sort(key=lambda r: abs((datetime.fromisoformat(r["end"]) - old.end).total_seconds()) / 3600 * 100 + fare_in(r["mode"], r["cost"], before.cabin))
    for ride in rides[:6]:
        when = f"{ride['start'][8:10]}-{ride['start'][11:16]}"
        option_id = f"{ride['service_id']}@{when}"
        new = seat(ride_item(old.id, ride, []), before.cabin)
        if ride["service_id"] == old.service_id:  # say plainly that it is another departure
            new.service_id += f"/{ride['start'][:10]}"
        options[option_id] = new
        change = Change(item_id=old.id, action="replace", option_id=option_id)
        late = (new.end - old.end).total_seconds() / 3600
        text = f"{new.mode.title()}{' via ' + ' and '.join(new.via) if new.via else ''}{', ' + new.cabin.lower() + ',' if new.cabin else ''} {new.start:%d %b %H:%M} to {new.end:%d %b %H:%M}, ₹{new.cost:,.0f}"
        offers[option_id] = Offer(agent="transport", offer_id=option_id, description=text, source=new.source,
                                  changes=[change], cost_delta=new.cost - old.cost, arrival_delay_hours=max(0, late))
        missed = _missed(damaged, new)
        if missed:
            offers[option_id + "+miss"] = Offer(
                agent="transport", offer_id=option_id + "+miss",
                description=f"{text}, missing {_names(missed)}", source=new.source,
                changes=[change, *(Change(item_id=i.id, action="miss") for i in missed)],
                cost_delta=new.cost - old.cost, arrival_delay_hours=max(0, late))
    if event.kind == "transport_delayed":
        missed = _missed(damaged, damaged.item(old.id))
        if missed:
            offers["wait+miss"] = Offer(agent="transport", offer_id="wait+miss",
                                        description=f"Keep the late {old.mode} and miss {_names(missed)}",
                                        changes=[Change(item_id=i.id, action="miss") for i in missed])
    return offers, options


def _names(items: list[Item]) -> str:
    return " and ".join(i.name for i in items)


def _missed(trip: Trip, ride: Item) -> list[Item]:
    """Visits that cannot happen if we take this ride."""
    gap = lambda a, b: timedelta(minutes=travel_minutes(a, b))
    old = trip.item(ride.id)
    out = []
    for i in trip.items:
        if i.type != "activity" or not i.active:
            continue
        if old.id in i.depends_on and i.start < ride.end + gap(ride, i):
            out.append(i)  # we arrive too late for it
        elif i.city == ride.from_city and old.id not in i.depends_on and i.end + gap(i, ride) > ride.start:
            out.append(i)  # we have to leave before it ends
    return out


def hotel_fixes(before: Trip, damaged: Trip, transport: list[Offer], catalogue: dict[str, Item],
                feedback: list[Problem]) -> Found:
    """Cheaper hotels, later check-in, and stays that match a new arrival."""
    offers, options = {}, {}
    rides = [damaged, *(_with(damaged, o, catalogue) for o in transport)]
    for old in (i for i in damaged.items if i.type == "hotel" and i.active):
        ride_id = old.depends_on[0] if old.depends_on else None
        for trip in rides:
            if ride_id is None or not trip.item(ride_id).active:
                arrive = old.start
            else:
                arrive = trip.item(ride_id).end
            checkin = max(old.start.date(), arrive.date())
            if arrive > (old.latest_checkin or arrive) and arrive.time() < time(6):
                checkin = max(old.start.date(), arrive.date() - timedelta(days=1))  # night already paid for
            if not is_home(old.city):  # the night we arrive, which may be earlier than planned
                checkin = first_night(arrive)
            nights = (old.end.date() - checkin).days
            if nights < 1:
                key = f"{old.id}-cancel"
                offers[key] = Offer(agent="hotel", offer_id=key, description=f"Cancel {old.name}, no night is left",
                                    changes=[Change(item_id=old.id, action="drop")])
                continue
            for level in (old.level, old.level - 1):
                if level < 1:
                    continue
                for h in call_tool("hotel", "search_hotels", city=old.city, checkin=checkin, nights=nights,
                                   rooms=rooms_for(damaged.people), level=level):
                    new = hotel_item(old.id, h, [])
                    late = arrive > new.latest_checkin
                    if late:
                        new = new.model_copy(update={"latest_checkin": datetime.combine(checkin + timedelta(days=1), time(10)),
                                                     "cost": new.cost + h["late_arrival_fee"],
                                                     "price": new.cost + h["late_arrival_fee"]})
                    if (new.level, new.start, new.cost) == (old.level, old.start, old.cost):
                        continue
                    key = f"{h['hotel_id']}@{checkin:%d}x{nights}{'-late' if late else ''}"
                    options[key] = new
                    offers[key] = Offer(
                        agent="hotel", offer_id=key, source=new.source, cost_delta=new.cost - old.cost,
                        hotel_levels_dropped=old.level - new.level, changes=[Change(item_id=old.id, action="replace", option_id=key)],
                        description=f"{new.name}, {nights} night{'s' * (nights > 1)}{', late check-in' if late else ''}, ₹{new.cost:,.0f}")
    # Keeping the level costs the traveller less than dropping it, unless money is short.
    short = any(p.rule == "budget" for p in feedback)
    ranked = sorted(offers.values(), key=lambda o: (o.cost_delta if short else 0, o.hotel_levels_dropped))
    return {o.offer_id: o for o in ranked}, options


def _with(trip: Trip, offer: Offer, catalogue: dict[str, Item]) -> Trip:
    return apply_offers(trip, [offer], catalogue)


def itinerary_fixes(before: Trip, damaged: Trip, transport: list[Offer], catalogue: dict[str, Item],
                    feedback: list[Problem], places: dict[str, Place]) -> Found:
    """Move, swap or drop visits, for the plan as it is and for each new ride."""
    offers, options = {}, {}
    # An offer that already gives up visits needs no second plan for them.
    versions = [(None, damaged)] + [(o, _with(damaged, o, catalogue)) for o in transport
                                    if all(c.action != "miss" for c in o.changes)]
    must = set(damaged.rules.must_visit)
    for offer, trip in versions:
        broken = _broken(trip)
        if not broken:
            continue
        moved, gave, dropped, names = [], [], [], {i.id: i.name for i in broken}
        work = trip.model_copy(deep=True)
        for item in broken:
            work.item(item.id).status = "dropped"
        for item in sorted(broken, key=lambda i: (i.place_id not in must, -i.value)):
            place = places.get(item.place_id)
            slot = find_slot(work, place, item.id) if place else None
            # The days are full: a lesser visit makes room, so a famous sight is not lost.
            lesser = sorted((i for i in work.items if place and not slot and i.type == "activity" and i.active
                             and i.city == item.city and i.value < item.value and i.id not in names and i.place_id not in must), key=lambda i: i.value)
            for other in lesser:
                status, other.status = other.status, "dropped"
                if slot := find_slot(work, place, item.id):
                    gave.append(Change(item_id=other.id, action="drop"))
                    names[other.id] = other.name
                    break
                other.status = status
            if slot:
                slot.depends_on = item.depends_on
                work.items[work.items.index(work.item(item.id))] = slot
                moved.append(Change(item_id=item.id, action="move", new_start=slot.start))
            else:
                dropped.append(Change(item_id=item.id, action="drop"))
        tag = offer.offer_id if offer else "now"
        name = names
        said = [f"move {name[c.item_id]} to {c.new_start:%d %b %H:%M}" for c in moved] + \
               [f"skip {name[c.item_id]}" for c in gave + dropped]
        _add(offers, f"fit:{tag}", moved + gave + dropped, " and ".join(said))

        # Swap what cannot be moved for a place we are not visiting yet.
        if dropped:
            swaps, text = moved + gave, said[:len(moved + gave)]
            used = set(work.rules.skip) | {i.place_id for i in work.items if i.active} | {i.place_id for i in broken} | {trip.item(c.item_id).place_id for c in gave}
            for change in dropped:
                item = trip.item(change.item_id)
                spare = sorted((p for p in places.values() if p.city == item.city and p.id not in used),
                               key=lambda p: bool(trip.likes) and p.type not in trip.likes)
                slot = next((s for p in spare if (s := find_slot(work, p, item.id))), None)
                if slot is None:
                    swaps.append(change)
                    text.append(f"skip {item.name}")
                    continue
                key = f"{slot.place_id}@{slot.start:%d-%H:%M}"
                options[key] = slot
                used.add(slot.place_id)
                work.items[work.items.index(work.item(item.id))] = slot
                swaps.append(Change(item_id=item.id, action="replace", option_id=key))
                text.append(f"visit {slot.name} instead of {item.name}")
            if swaps != moved + gave + dropped:
                _add(offers, f"swap:{tag}", swaps, " and ".join(text))
        _add(offers, f"skip:{tag}", [Change(item_id=i.id, action="drop") for i in broken], f"skip {_names(broken)}")

    # Dropping a paid visit saves money, whichever ride is chosen.
    for item in sorted((i for i in damaged.items if i.type == "activity" and i.active and i.cost * i.refund_share),
                       key=lambda i: (i.value, -i.cost)):
        if item.place_id not in must:
            _add(offers, f"save:{item.id}", [Change(item_id=item.id, action="drop")], f"skip {item.name}",
                 -item.cost * item.refund_share)
    if any(p.rule == "budget" for p in feedback):
        offers = dict(sorted(offers.items(), key=lambda kv: kv[1].cost_delta))
    return offers, options


def _add(offers, offer_id, changes, text, delta=0.0):
    if changes and all(changes != o.changes for o in offers.values()):
        offers[offer_id] = Offer(agent="itinerary", offer_id=offer_id, changes=changes, cost_delta=delta,
                                 description=text[:1].upper() + text[1:])


def _broken(trip: Trip) -> list[Item]:
    """Visits hit directly, plus those the current rides make impossible."""
    out = [i for i in trip.items if i.type == "activity" and i.status in ("cancelled", "at_risk")]
    for ride in (i for i in trip.items if i.type == "transport" and i.active):
        out += [i for i in _missed(trip, ride) if i not in out]
    return out


def choose_offers(llm: LLM, agent: str, found: dict[str, Offer], feedback: list[Problem],
                  most: int = 3, strict: bool = False) -> tuple[list[Offer], str]:
    if not found:
        return [], "nothing to offer"
    # Short keys keep the prompt small and leave nothing useful to imitate.
    keys = {f"{agent[0].upper()}{n}": offer for n, offer in enumerate(list(found.values())[:8], 1)}
    problem = "; ".join(p.message for p in feedback[:4])
    task = "The trip was disrupted. Offer fixes that keep most of the plan and stay cheap."
    if problem:
        task += f" The last try failed: {problem}."
    ids, note = pick(llm, agent, task, {k: f"{o.description} (cost {o.cost_delta:+g})" for k, o in keys.items()},
                     most, strict)
    return [keys[i] for i in ids], note
