"""The repair flow. LangGraph saves the state after every step, so a paused or
crashed run continues from the last finished step, even after a restart."""
import math
import operator
from datetime import datetime
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from ..agents import repair as fixes
from ..core.changes import accept, apply_disruption
from ..core.coordinator import MAX_ROUNDS, Candidate, choose, diagnose, feedback_from, trade_off
from ..core.graph import affected_items
from ..core.models import AGENT_FOR, STYLES, Disruption, Item, Offer, Problem, Trip, Weights
from ..core.places import load_places
from ..core.plans import fare_in
from ..llm.provider import LLM, QuotaReached
from ..tools import call_tool
from ..tracing import observe
from .store import StaleTrip, Store
from .supervisor import dependants, first_agent, for_feedback, helpers

SHOWN = 5  # how many valid options we keep for "show me the next one"


class State(TypedDict, total=False):
    """Plain JSON only, so any checkpoint can be read back."""
    trip_id: str
    preview: bool  # "What if?": never saved to the trip
    before: dict
    damaged: dict
    event: dict
    hit: list[str]  # items the disruption hit directly
    affected: list[str]  # those, and everything that depends on them
    queue: list[str]  # agents still to call
    round: int
    helped: bool  # the supervisor has looked for helpers this round
    offers: dict[str, list[dict]]
    catalogue: dict[str, dict]
    feedback: list[dict]
    diagnosis: dict | None  # why nothing fits
    valid: list[dict]
    shown: int
    question: dict | None  # a trade-off only the traveller can settle
    asked: bool  # one such question is enough
    rechecks: int
    refused: list[list[str]]  # combinations the user said no to
    more_asked: bool  # after a no, every agent gets one more turn
    status: str
    result: dict
    log: Annotated[list[dict], operator.add]
    calls: Annotated[list[str], operator.add]  # agents called, in order
    llm_calls: Annotated[int, operator.add]
    llm_tokens: Annotated[int, operator.add]
    llm_seconds: Annotated[float, operator.add]


def note(who: str, text: str) -> dict:
    return {"at": datetime.now().isoformat(timespec="seconds"), "who": who, "text": text}


class Repair:
    """The nodes. make_llm and places can be swapped for tests and evaluation."""

    def __init__(self, store: Store | None, make_llm=LLM, places=None, first_choice_only=False, strict=False):
        self.store, self.make_llm, self.places = store, make_llm, places
        self.first_choice_only = first_choice_only  # evaluation version B
        self.strict = strict

    def _places(self):
        return self.places if self.places is not None else load_places()

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _load(state) -> tuple[Trip, Trip, dict[str, list[Offer]], dict[str, Item]]:
        return (Trip.model_validate(state["before"]), Trip.model_validate(state["damaged"]),
                {a: [Offer.model_validate(o) for o in os] for a, os in state.get("offers", {}).items()},
                {k: Item.model_validate(v) for k, v in state.get("catalogue", {}).items()})

    def _choose(self, state):
        before, damaged, offers, catalogue = self._load(state)
        valid, rejected = choose(before, damaged, offers, catalogue, self._places())
        kept = []  # best first, so a plainer version of the same fix is already in here
        for c in valid:
            ids = set(c.offer_ids)
            if not any(set(k.offer_ids) < ids and k.cost <= c.cost and k.loss.total <= c.loss.total for k in kept):
                kept.append(c)
        return [c for c in kept if c.offer_ids not in state.get("refused", [])], rejected

    # -- nodes ------------------------------------------------------------
    def begin(self, state: State) -> dict:
        before = Trip.model_validate(state["before"])
        damaged, hit = apply_disruption(before, Disruption.model_validate(state["event"]))
        affected = affected_items(before, hit)
        log = [note("graph", f"Hit: {', '.join(hit) or 'nothing'}. May be affected: {', '.join(affected) or 'nothing'}.")]
        base = {"damaged": damaged.model_dump(mode="json"), "hit": hit, "affected": hit + affected, "log": log,
                "round": 1, "helped": False, "queue": [], "offers": {}, "catalogue": {}, "feedback": [],
                "valid": [], "shown": 0, "rechecks": 0, "refused": [], "more_asked": False,
                "question": None, "asked": False, "status": "working"}
        return base if hit else {**base, "status": "nothing_affected"}

    def supervise(self, state: State) -> dict:
        if state["queue"]:
            return {}
        event = Disruption.model_validate(state["event"])
        first, why = first_agent(event)
        if self.first_choice_only:  # version B: everyone affected speaks once
            if state["offers"]:
                return {}
            owners = {AGENT_FOR[i.type] for i in Trip.model_validate(state["before"]).items if i.id in state["affected"]}
            return {"queue": [first, *sorted(owners - {first})]}
        if state["round"] == 1 and first not in state["offers"]:
            return {"queue": [first], "log": [note("supervisor", f"Calling {first}: {why}.")]}
        if state["helped"]:
            return {}
        if state["round"] == 1:
            needed = helpers(first, *self._choose(state))
            needed = {a: w for a, w in needed.items() if a not in state["offers"]}
        else:
            needed = for_feedback([Problem.model_validate(p) for p in state["feedback"]])
        log = [note("supervisor", f"Calling {a}: {w}.") for a, w in needed.items()]
        skipped = [a for a in ("transport", "hotel", "itinerary") if a not in needed and a not in state["offers"]]
        if skipped:
            log.append(note("supervisor", f"Not needed: {', '.join(skipped)}."))
        # Transport goes first, because the others plan around its rides.
        return {"queue": [a for a in ("transport", "hotel", "itinerary") if a in needed], "helped": True, "log": log}

    def agent(self, state: State) -> dict:
        """Run one agent. Try twice, then use plain rules, then go on without it."""
        name, rest = state["queue"][0], state["queue"][1:]
        log = []
        for attempt, llm in enumerate((self.make_llm(), self.make_llm(), LLM(provider="rules")), 1):
            try:
                with observe(f"agent:{name}"):
                    offers, catalogue, how = self._ask(name, state, llm)
                break
            except QuotaReached:
                raise
            except Exception as error:  # an agent must never stop the whole repair
                log.append(note(name, f"Try {attempt} failed ({type(error).__name__}). "
                                      + ("Retrying only this agent." if attempt < 3 else "Going on without it.")))
        else:
            offers, catalogue, how = [], {}, "failed"
        log += [note(name, f"Offer {o.offer_id}: {o.description}") for o in offers]
        log.append(note(name, f"Chosen by {how}" if offers else "No new offer"))
        mine = state["offers"].get(name, []) + [o.model_dump(mode="json") for o in offers]
        return {"queue": rest, "offers": {**state["offers"], name: mine}, "log": log, "calls": [name],
                "catalogue": {**state["catalogue"], **{k: v.model_dump(mode="json") for k, v in catalogue.items()}},
                "llm_calls": llm.calls, "llm_tokens": llm.tokens, "llm_seconds": llm.seconds}

    def _ask(self, name: str, state: State, llm: LLM):
        before, damaged, offers, catalogue = self._load(state)
        feedback = [Problem.model_validate(p) for p in state["feedback"]]
        rides = offers.get("transport", [])
        if name == "transport":
            found, options = fixes.transport_fixes(before, damaged)
        elif name == "hotel":
            found, options = fixes.hotel_fixes(before, damaged, rides, catalogue, feedback)
        else:
            found, options = fixes.itinerary_fixes(before, damaged, rides, catalogue, feedback, self._places())
        old = {o.offer_id for o in offers.get(name, [])}
        found = {k: o for k, o in found.items() if k not in old}  # only new ideas
        picked, how = fixes.choose_offers(llm, name, found, feedback, 1 if self.first_choice_only else 3, self.strict)
        used = {c.option_id for o in picked for c in o.changes}
        return picked, {k: v for k, v in options.items() if k in used}, how

    def select(self, state: State) -> dict:
        valid, rejected = self._choose(state)
        if valid:
            best = valid[0]
            shown, question = valid[:SHOWN], None
            if not state.get("asked") and not state.get("refused"):
                question = trade_off(Trip.model_validate(state["before"]), valid)
            if question:  # keep the second choice on the list, so it can be picked
                other = next(c for c in valid if c.offer_ids == question["choices"][1]["offer_ids"])
                shown = shown if other in shown else [*shown[:-1], other]
                question["choices"][0]["option"], question["choices"][1]["option"] = 0, shown.index(other)
            return {"valid": [c.model_dump(mode="json") for c in shown], "shown": 0, "status": "found", "question": question,
                    "log": [note("coordinator", f"Best of {len(valid)} valid and {len(rejected)} rejected combinations: "
                                                f"{' + '.join(best.offer_ids) or 'no change'}, loss {best.loss.total:g}.")]}
        if state.get("more_asked"):
            return {"status": "ask_user", "feedback": [], "diagnosis": None, "log": [note("coordinator", "No other combination fits.")]}
        feedback = feedback_from(rejected)
        said = "; ".join(p.message for p in feedback) or "no offers"
        out: dict[str, Any] = {"feedback": [p.model_dump(mode="json") for p in feedback]}
        if self.first_choice_only or state["round"] >= MAX_ROUNDS:
            found = diagnose(rejected)
            gap = found["budget_gap"]
            return {**out, "status": "ask_user", "diagnosis": found, "log": [note("verifier", f"Nothing valid: {said}."), note(
                "coordinator", f"Unsolvable with these rules after {found['tried']} combinations. "
                + (f"The smallest budget gap is ₹{gap:,.0f}." if gap else "More money alone would not fix it."))]}
        return {**out, "round": state["round"] + 1, "helped": False, "status": "working",
                "log": [note("verifier", f"Round {state['round']} failed: {said}. Asking again.")]}

    def recheck(self, state: State) -> dict:
        """Look the chosen ride up again. If it was wrong, redo only what used it."""
        best = Candidate.model_validate(state["valid"][state["shown"]])
        before = Trip.model_validate(state["before"])
        for item in best.trip.items:
            old = before.item(item.id)
            if item.type != "transport" or not item.active or item.service_id == old.service_id:
                continue
            rides = call_tool("supervisor", "search_transport", from_city=item.from_city, to_city=item.city,
                              day=item.start.date(), people=before.people)
            fact = next((r for r in rides if r["service_id"] == item.service_id.split("/")[0]), None)
            if fact and (datetime.fromisoformat(fact["start"]), datetime.fromisoformat(fact["end"])) == (item.start, item.end) \
                    and fare_in(item.mode, fact["cost"], before.cabin) == item.price:
                continue
            if state["rechecks"] >= 1:
                return {"status": "ask_user", "log": [note("supervisor", f"{item.id} is still wrong after a second look.")]}
            types = {i.id: AGENT_FOR[i.type] for i in before.items}
            again = ["transport", *dependants([item.id], affected_items(before, [item.id]),
                                              [a for a in state["offers"] if a != "transport"], types)]
            kept = {a: o for a, o in state["offers"].items() if a not in again}
            return {"status": "working", "queue": again, "offers": kept, "rechecks": state["rechecks"] + 1,
                    "log": [note("supervisor", f"The details of {item.id} were wrong. Redoing only {', '.join(again)}.")]}
        return {"rechecks": state["rechecks"]}

    def approve(self, state: State) -> dict:
        question = state.get("question")
        reply = interrupt({"type": "approve_repair", "option": state["shown"], **({"question": question} if question else {})})
        action = reply.get("action")
        if action == "accept":
            return {"status": "accepted"}
        if action == "choose":  # the traveller settled the trade-off
            picked = next(c for c in question["choices"] if c["option"] == reply["option"])
            return {"shown": picked["option"], "question": None, "asked": True, "status": "found",
                    "log": [note("you", f"Prefer to {' and '.join(picked['gives_up']) or 'keep everything'}.")]}
        if action == "weights":  # change a preference and compare the same offers again
            weights = (Weights.model_validate(reply["weights"]) if reply.get("weights") else STYLES[reply["id"]]).model_dump()
            again = {**state, "before": {**state["before"], "weights": weights},
                     "damaged": {**state["damaged"], "weights": weights}}
            valid, _ = self._choose(again)
            return {"before": again["before"], "damaged": again["damaged"], "shown": 0, "question": None, "asked": True, "status": "found",
                    "valid": [c.model_dump(mode="json") for c in valid[:SHOWN]],
                    "log": [note("you", "Changed what matters most. Compared the offers again.")]}
        if action == "stop":
            return {"status": "stopped", "log": [note("you", "Stopped. The trip was not changed.")]}
        no = [*state["refused"], Candidate.model_validate(state["valid"][state["shown"]]).offer_ids]
        if state["shown"] + 1 < len(state["valid"]):
            return {"shown": state["shown"] + 1, "question": None, "refused": no, "status": "found", "log": [note("you", "Rejected. Showing the next best option.")]}
        if not state["more_asked"]:
            return {"refused": no, "question": None, "more_asked": True, "helped": True, "status": "working", "feedback": [],
                    "queue": ["transport", "hotel", "itinerary"],
                    "log": [note("you", "Rejected."), note("supervisor", "Asking every agent for new ideas.")]}
        return {"refused": no, "status": "ask_user", "feedback": [], "diagnosis": None, "log": [note("you", "Rejected the last option.")]}

    def ask_user(self, state: State) -> dict:
        trip = Trip.model_validate(state["damaged"])
        options = relax_options(trip, [Problem.model_validate(p) for p in state["feedback"]], state.get("diagnosis"))
        reply = interrupt({"type": "relax", "options": options})
        chosen = next((o for o in options if o["id"] == reply.get("id")), None)
        if chosen is None:
            return {"status": "stopped", "log": [note("you", "Stopped. The trip was not changed.")]}
        rules = {**state["damaged"]["rules"], **chosen["rules"]}
        return {"before": {**state["before"], "rules": rules}, "damaged": {**state["damaged"], "rules": rules},
                "round": 1, "helped": False, "queue": [], "offers": {}, "catalogue": {}, "feedback": [], "status": "working",
                "refused": [], "more_asked": False, "log": [note("you", f"Allowed: {chosen['label']}")]}

    def save(self, state: State) -> dict:
        before, best = Trip.model_validate(state["before"]), Candidate.model_validate(state["valid"][state["shown"]])
        event = Disruption.model_validate(state["event"])
        new = accept(before, best.trip, event.reason)
        if state.get("preview"):
            return {"status": "previewed", "result": new.model_dump(mode="json")}
        if self.store:
            try:
                self.store.save_trip(state["trip_id"], new, replaces=before.version)
            except StaleTrip as error:
                return {"status": "stale", "log": [note("supervisor", str(error))]}
        return {"status": "saved", "result": new.model_dump(mode="json"),
                "log": [note("supervisor", f"Saved version {new.version}.")]}

    def build(self, checkpointer):
        g = StateGraph(State)
        for name in ("begin", "supervise", "agent", "select", "recheck", "approve", "ask_user", "save"):
            g.add_node(name, getattr(self, name))
        g.add_edge(START, "begin")
        g.add_conditional_edges("begin", lambda s: END if s["status"] == "nothing_affected" else "supervise", ["supervise", END])
        g.add_conditional_edges("supervise", lambda s: "agent" if s["queue"] else "select", ["agent", "select"])
        g.add_edge("agent", "supervise")
        g.add_conditional_edges("select", lambda s: {"found": "recheck", "working": "supervise"}.get(s["status"], "ask_user"),
                                ["recheck", "supervise", "ask_user"])
        g.add_conditional_edges("recheck", lambda s: {"found": "approve", "working": "supervise"}.get(s["status"], "ask_user"),
                                ["approve", "supervise", "ask_user"])
        g.add_conditional_edges("approve", lambda s: {"accepted": "save", "found": "recheck", "working": "supervise", "ask_user": "ask_user"}.get(s["status"], END),
                                ["save", "recheck", "supervise", "ask_user", END])
        g.add_conditional_edges("ask_user", lambda s: "supervise" if s["status"] == "working" else END, ["supervise", END])
        g.add_edge("save", END)
        return g.compile(checkpointer=checkpointer)


def relax_options(trip: Trip, feedback: list[Problem], diagnosis: dict | None = None) -> list[dict]:
    """Fixed rules the user could loosen. Only the user may do this."""
    gap = (diagnosis or {}).get("budget_gap")
    if gap:
        by = math.ceil(gap / 100) * 100
        budget = trip.rules.budget + by
        first = {"id": "budget", "label": f"Add ₹{by:,.0f} to the budget (new budget ₹{budget:,.0f})", "rules": {"budget": budget}, "sure": True}
    short = max((p.shortfall for p in feedback), default=0)
    if not gap:
        budget = trip.rules.budget + max(short, round(trip.rules.budget * 0.2, -2))
    options = [first if gap else {"id": "budget", "label": f"Raise the budget to ₹{budget:,.0f}", "rules": {"budget": budget}}]
    if trip.rules.forbidden_modes:
        options.append({"id": "modes", "label": "Allow every kind of transport", "rules": {"forbidden_modes": []}})
    names = {i.place_id: i.name for i in trip.items if i.place_id}
    if trip.rules.must_visit:
        options.append({"id": "must_visit", "rules": {"must_visit": []}, "label":
                        "Make these optional: " + ", ".join(names.get(p, p) for p in trip.rules.must_visit)})
    return options
