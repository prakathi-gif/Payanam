"""Tries every combination of offers and picks the valid one with least loss."""
from collections.abc import Callable
from itertools import product
from typing import Literal

from pydantic import BaseModel

from .changes import OfferError, apply_offers
from .models import Item, Offer, Problem, Trip, Weights
from .places import Place
from .verifier import verify

MAX_ROUNDS = 3
Offers = dict[str, list[Offer]]  # agent name -> its offers


class Loss(BaseModel):
    activity_value_lost: float
    hotel_levels_dropped: int
    arrival_delay_hours: float
    total: float


class Candidate(BaseModel):
    """One combination, with every number recomputed from the trip itself."""
    offers: list[Offer]
    trip: Trip | None = None
    cost: float | None = None
    cost_delta: float | None = None
    loss: Loss | None = None
    problems: list[Problem] = []
    warnings: list[str] = []

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def offer_ids(self) -> list[str]:
        return [o.offer_id for o in self.offers if o.changes]

    @property
    def changed_items(self) -> int:
        return sum(len(o.changes) for o in self.offers)


class Outcome(BaseModel):
    status: Literal["found", "ask_user"]
    rounds: int
    valid: list[Candidate]  # best first, so valid[1] is the next-best option
    rejected: list[Candidate]
    feedback: list[Problem] = []


def calculate_loss(before: Trip, after: Trip, w: Weights) -> Loss:
    """Compare the plan before the disruption with the repaired plan."""
    total_value = lost_value = delay = 0.0
    levels = 0
    for old in before.items:
        if not old.active:
            continue
        new = after.item(old.id)
        if old.type == "activity":
            total_value += old.value
            lost_value += max(0, old.value - (new.value if new.active else 0))
        elif old.type == "hotel":
            levels = max(levels, old.level - new.level)
        elif new.active:
            delay = max(delay, (new.end - old.end).total_seconds() / 3600)
    share = lost_value / total_value if total_value else 0.0
    total = w.activity * share + w.hotel * min(levels, 1) + w.arrival * min(delay / 10, 1)
    return Loss(activity_value_lost=round(share, 6), hotel_levels_dropped=levels,
                arrival_delay_hours=round(delay, 6), total=round(total, 6))


def evaluate(before: Trip, damaged: Trip, offers: list[Offer],
             catalogue: dict[str, Item], places: dict[str, Place]) -> Candidate:
    try:
        after = apply_offers(damaged, offers, catalogue)
    except OfferError as error:
        return Candidate(offers=offers, problems=[Problem(rule="bad_offer", message=str(error))])
    report = verify(after, places)
    loss = calculate_loss(before, after, before.weights)
    if loss.hotel_levels_dropped > 1:
        # The loss formula caps at one level, so a bigger drop would look free.
        report.problems.append(Problem(rule="hotel_level", agent="hotel",
                                       message="a repair may drop the hotel by one level at most"))
    return Candidate(offers=offers, trip=after, cost=after.total,
                     cost_delta=after.total - before.total, loss=loss,
                     problems=report.problems, warnings=report.warnings)


def choose(before: Trip, damaged: Trip, offers: Offers, catalogue: dict[str, Item],
           places: dict[str, Place]) -> tuple[list[Candidate], list[Candidate]]:
    """Return (valid combinations best first, rejected combinations)."""
    per_agent = [
        # Every agent may also leave things as they are. If that does not
        # work, the verifier rejects it like any other combination.
        [Offer(agent=agent, offer_id=f"{agent}-no-change", description="No change"), *own]
        for agent, own in offers.items()
    ]
    results = [evaluate(before, damaged, list(combo), catalogue, places)
               for combo in product(*per_agent)]
    valid = [c for c in results if c.ok]
    valid.sort(key=lambda c: (c.loss.total, c.changed_items, c.cost))
    return valid, [c for c in results if not c.ok]


def feedback_from(rejected: list[Candidate]) -> list[Problem]:
    """What to tell the agents: the problems of the closest failed attempt."""
    usable = [c for c in rejected if c.trip is not None] or rejected
    if not usable:
        return []
    return min(usable, key=lambda c: (len(c.problems), sum(p.shortfall for p in c.problems))).problems


CLOSE = 2  # a loss difference this small is a matter of taste


def _given_up(before: Trip, c: Candidate) -> list[str]:
    """What this option costs the traveller, in words."""
    lost = [i.name for i in before.items if i.type == "activity" and i.active and not c.trip.item(i.id).active]
    parts = [f"skip {' and '.join(lost)}"] if lost else []
    if not lost and c.loss.activity_value_lost > 0:
        parts.append("swap a visit for one you care about less")
    if c.loss.hotel_levels_dropped > 0:
        parts.append("move to a simpler hotel")
    if c.loss.arrival_delay_hours >= 1:
        parts.append(f"arrive {c.loss.arrival_delay_hours:.0f} hours later")
    return parts


def trade_off(before: Trip, valid: list[Candidate]) -> dict | None:
    """Two options that are nearly as good but give up different things.
    Only then is it worth asking the traveller which one hurts less."""
    if not valid:
        return None
    best = valid[0]

    def differs(c: Candidate) -> bool:
        gaps = [(c.loss.activity_value_lost - best.loss.activity_value_lost, 0.05),
                (c.loss.hotel_levels_dropped - best.loss.hotel_levels_dropped, 1),
                (c.loss.arrival_delay_hours - best.loss.arrival_delay_hours, 2)]
        return any(g >= enough for g, enough in gaps) and any(-g >= enough for g, enough in gaps)
    other = next((c for c in valid[1:] if c.loss.total - best.loss.total <= CLOSE and differs(c)), None)
    if other is None:
        return None
    return {"choices": [{"offer_ids": c.offer_ids, "gives_up": _given_up(before, c), "cost": c.cost} for c in (best, other)]}


GROUPS = {"budget": "Budget", "must_visit": "Must-visit places", "forbidden_mode": "Transport you ruled out", "opening_hours": "Opening hours",
          "hotel_level": "Hotel level", "hotel_night": "A hotel for every night"}


def diagnose(rejected: list[Candidate]) -> dict:
    """Why nothing fits: the smallest budget gap, and how often each rule got in the way."""
    # Leaving the disruption in place is not a real try, so it is not counted.
    tries = [c for c in rejected if c.trip is not None and all(p.rule != "unresolved" for p in c.problems)]
    broken: dict[str, int] = {}
    for c in tries:
        for group in {GROUPS.get(p.rule, "Timing") for p in c.problems}:
            broken[group] = broken.get(group, 0) + 1
    # Money alone would make these work, so the gap is exact and not a guess.
    money = [c for c in tries if all(p.rule == "budget" for p in c.problems)]
    best = min(money, key=lambda c: sum(p.shortfall for p in c.problems), default=None)
    return {"tried": len(tries), "broken": [{"rule": k, "times": v} for k, v in sorted(broken.items(), key=lambda kv: -kv[1])],
            "budget_gap": sum(p.shortfall for p in best.problems) if best else None,
            "with": [o.description for o in best.offers if o.changes] if best else []}


def negotiate(before: Trip, damaged: Trip, catalogue: dict[str, Item], places: dict[str, Place],
              ask_agents: Callable[[int, list[Problem]], Offers]) -> Outcome:
    """Up to three rounds. Offers add up, so agents only send new ideas."""
    pool: Offers = {}
    feedback: list[Problem] = []
    rejected: list[Candidate] = []
    for round_number in range(1, MAX_ROUNDS + 1):
        for agent, new in ask_agents(round_number, feedback).items():
            known = {o.offer_id for o in pool.setdefault(agent, [])}
            for offer in new:
                if offer.agent != agent or offer.offer_id in known:
                    raise ValueError(f"bad agent name or repeated offer id: {offer.offer_id}")
                known.add(offer.offer_id)
                pool[agent].append(offer)
        valid, rejected = choose(before, damaged, pool, catalogue, places)
        if valid:
            return Outcome(status="found", rounds=round_number, valid=valid, rejected=rejected)
        feedback = feedback_from(rejected)
    return Outcome(status="ask_user", rounds=MAX_ROUNDS, valid=[], rejected=rejected, feedback=feedback)
