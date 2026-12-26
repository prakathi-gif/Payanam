"""The planning flow: understand, ask, plan, and wait for approval."""
import operator
from datetime import date
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from ..agents.planning import propose, ways_out
from ..agents.request import MODES, Brief, fill_in, questions, understand
from ..core.models import Trip
from ..core.overview import overview
from ..core.places import load_places
from ..core.plans import choose, compare
from ..core.trust import to_check, trust
from ..llm.provider import LLM
from .repair_graph import note
from .store import Store

EDITABLE = {"origin", "destinations", "start_date", "days", "people", "children", "elderly", "budget", "likes",
            "must_visit", "skip", "avoid", "forbidden_modes", "hotel_level", "pace", "style"}
MOVES_THE_COST = {"origin", "destinations", "days", "people", "forbidden_modes", "hotel_level"}


class PlanState(TypedDict, total=False):
    trip_id: str
    text: str
    today: str
    brief: dict
    questions: list[dict]
    trip: dict | None
    trust: dict | None
    overview: dict | None
    check: dict | None
    plans: list[dict]
    problem: str | None
    choices: list[dict]
    warnings: list[str]
    error: str | None
    status: str
    log: Annotated[list[dict], operator.add]
    llm_calls: Annotated[int, operator.add]
    llm_tokens: Annotated[int, operator.add]


def patched(brief: Brief, patch: dict, today: date) -> Brief:
    """Apply the user's edits. Unknown fields and bad values are refused."""
    patch = dict(patch)
    if "travel_by" in patch:  # "by train" is easier to say than "not by bus and not by flight"
        wanted = patch.pop("travel_by")
        if not isinstance(wanted, list) or set(wanted) - set(MODES):
            raise ValueError("unknown kind of transport")
        patch["forbidden_modes"] = [m for m in MODES if wanted and m not in wanted]
    if "budget" in brief.assumptions and "budget" not in patch and MOVES_THE_COST & set(patch):
        patch["budget"] = None  # our own guess was for another trip, so it is made again
    if "style" in brief.assumptions and "style" not in patch and {"children", "elderly"} & set(patch):
        patch["style"] = None  # children or elders joined or left, so our guess is made again
    extra = set(patch) - EDITABLE
    if extra:
        raise ValueError(f"cannot change {', '.join(sorted(extra))}")
    keep = {k: v for k, v in brief.assumptions.items() if k not in patch}
    new = Brief.model_validate({**brief.model_dump(mode="json"), **patch, "assumptions": keep})
    # The newest wish wins, and a city that was left out takes its places with it.
    if "must_visit" in patch:
        new.skip = [p for p in new.skip if p not in new.must_visit]
    places = load_places() if new.must_visit else {}
    new.must_visit = [p for p in new.must_visit if p not in new.skip and places[p].city in new.destinations]
    if new.start_date and new.start_date < today:
        raise ValueError("the start date is in the past")
    return new


class Planner:
    def __init__(self, store: Store | None, make_llm=LLM):
        self.store, self.make_llm = store, make_llm

    def understand(self, state: PlanState) -> dict:
        llm, today = self.make_llm(), date.fromisoformat(state["today"])
        try:
            brief = understand(llm, state["text"], today)
        except ValueError as error:
            return {"status": "failed", "error": str(error), "log": []}
        asked = questions(brief, today)
        return {"brief": brief.model_dump(mode="json"), "questions": asked, "status": "asking" if asked else "planning",
                "error": None, "log": [note("request", n) for n in brief.notes],
                "llm_calls": llm.calls, "llm_tokens": llm.tokens}

    def ask(self, state: PlanState) -> dict:
        reply = interrupt({"type": "questions", "questions": state["questions"]})
        return self._edit(state, {} if reply.get("just_plan") else reply.get("patch", {}), "asking")

    def _edit(self, state: PlanState, patch: dict, stay: str) -> dict:
        try:
            brief = patched(Brief.model_validate(state["brief"]), patch, date.fromisoformat(state["today"]))
        except (ValidationError, ValueError) as error:
            text = error.errors()[0]["msg"] if isinstance(error, ValidationError) else str(error)
            return {"status": stay, "error": f"Not changed: {text}"}
        if not brief.destinations:
            return {"status": stay, "error": "Please choose where to go. That is the one thing we cannot assume."}
        return {"brief": brief.model_dump(mode="json"), "status": "planning", "error": None}

    def plan(self, state: PlanState) -> dict:
        llm = self.make_llm()
        brief = fill_in(Brief.model_validate(state["brief"]), date.fromisoformat(state["today"]))
        log = []
        try:
            made = propose(brief, llm, lambda agent, text: log.append(note(agent, f"Ordered its options by {text}")))
        except Exception as error:  # one clean retry with plain rules
            log.append(note("supervisor", f"Planning failed ({type(error).__name__}). Trying again with plain rules."))
            made = propose(brief, LLM(provider="rules"))
        out = {"brief": brief.model_dump(mode="json"), "log": log, "llm_calls": llm.calls, "llm_tokens": llm.tokens}
        if made.trip:
            log.append(note("verifier", "The plan passed every check."))
            return {**out, "trip": made.trip.model_dump(mode="json"), "trust": trust(made.trip, load_places()),
                    "overview": overview(made.trip), "plans": compare(made.trip), "check": to_check(made.trip, load_places(), made.warnings), "warnings": made.warnings, "problem": None,
                    "choices": [], "status": "approving"}
        return {**out, "trip": None, "problem": made.problem, "choices": ways_out(brief, made.budget_gap) if made.can_change else [], "warnings": [], "status": "impossible"}

    def approve(self, state: PlanState) -> dict:
        reply = interrupt({"type": "approve_plan"})
        if reply.get("action") == "approve":
            out = {"status": "accepted"}
            if reply.get("plan"):
                try:
                    out["trip"] = choose(Trip.model_validate(state["trip"]), reply["plan"]).model_dump(mode="json")
                except ValueError as error:
                    return {"status": "approving", "error": str(error)}
            return out
        return self._edit(state, reply.get("patch", {}), "approving")

    def impossible(self, state: PlanState) -> dict:
        reply = interrupt({"type": "impossible", "choices": state["choices"]})
        return self._edit(state, reply.get("patch", {}), "impossible")

    def save(self, state: PlanState) -> dict:
        if self.store:
            self.store.save_trip(state["trip_id"], Trip.model_validate(state["trip"]))
        return {"status": "saved"}

    def build(self, checkpointer):
        g = StateGraph(PlanState)
        for name in ("understand", "ask", "plan", "approve", "impossible", "save"):
            g.add_node(name, getattr(self, name))
        where = lambda s: {"asking": "ask", "planning": "plan", "approving": "approve", "impossible": "impossible",
                           "accepted": "save"}.get(s["status"], END)
        g.add_edge(START, "understand")
        for name in ("understand", "ask", "plan", "approve", "impossible"):
            g.add_conditional_edges(name, where, ["ask", "plan", "approve", "impossible", "save", END])
        g.add_edge("save", END)
        return g.compile(checkpointer=checkpointer)
