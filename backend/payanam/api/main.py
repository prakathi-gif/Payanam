"""The web API. Run it:  python -m payanam.api.main   then open http://127.0.0.1:8000

It has no login, so it only listens on this computer. With PUBLIC=on it accepts
visitors, and a cookie lets each of them open only their own trips.
"""
import re
import secrets
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Any, Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..agents.disruption import make_disruption
from ..config import ROOT, mode, public, setting
from ..core.models import STYLES, Disruption, Trip, Weights
from ..core import world
from ..core.changes import accept
from ..core.names import hotels_for
from ..core.overview import overview
from ..core.plans import choose, compare
from ..core.famous import famous_in
from ..core.photos import credits, photos_of
from ..core.places import load_places
from ..core.trust import to_check, trust
from ..llm.provider import LLM
from ..pdf import trip_pdf
from ..risk import risk
from ..tools import ToolError, call_tool
from ..workflow.store import StaleTrip
from ..workflow.service import NotWaiting, Service


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "service"):
        app.state.service = Service()
    app.state.service.resume_unfinished()
    yield


app = FastAPI(title="Payanam", lifespan=lifespan)


MOST_AT_ONCE = 6  # runs working at the same time on the public website, so a small server stays up


def visitor(request: Request, response: Response) -> str | None:
    """Who is asking, on the public website. The cookie is random and says nothing about the person."""
    if not public():
        return None
    who = request.cookies.get("visitor", "")
    if not re.fullmatch(r"[\w-]{43}", who):
        who = secrets.token_urlsafe(32)
        response.set_cookie("visitor", who, max_age=365 * 24 * 3600, httponly=True, secure=True, samesite="lax")
    return who


Visitor = Annotated[str | None, Depends(visitor)]


def service(request: Request, who: Visitor) -> Service:
    """Every route that touches trips goes through here, so none can forget to check the owner."""
    svc = request.app.state.service
    if who:
        trip_id = request.path_params.get("trip_id")
        if run_id := request.path_params.get("run_id"):
            trip_id = (svc.store.run(run_id) or {}).get("trip_id") or ""
        if trip_id is not None and not svc.store.owns(who, trip_id):
            raise HTTPException(404, "We could not find that trip.")
        if request.method == "POST" and len(svc.busy) >= MOST_AT_ONCE:
            raise HTTPException(503, "Many people are planning right now. Please try again in a minute.")
    return svc


Svc = Annotated[Service, Depends(service)]


class NewPlan(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class PlanReply(BaseModel):
    just_plan: bool = False
    action: Literal["approve", "edit"] = "edit"
    patch: dict[str, Any] = {}
    plan: Literal["seats", "stay", "saver"] | None = None


class PlanChoice(BaseModel):
    plan: Literal["seats", "stay", "saver"]
    version: int  # the version the traveller was looking at


class Trigger(BaseModel):
    """Either typed text, or a kind and an item from a button."""
    text: str | None = Field(default=None, max_length=500)
    kind: Literal["transport_cancelled", "transport_delayed", "place_closed", "bad_weather"] | None = None
    item_id: str | None = None
    delay_minutes: int = Field(default=0, ge=0, le=2880)
    preview: bool = False


class RepairReply(BaseModel):
    action: Literal["accept", "reject", "weights", "choose", "relax", "stop"]
    option: int | None = None  # which offer the user was looking at
    weights: Weights | None = None
    id: str | None = None


def _trip(svc: Service, trip_id: str) -> Trip:
    trip = svc.store.trip(trip_id)
    if trip is None:
        raise HTTPException(404, "We could not find that trip.")
    return trip


def _view(svc: Service, run_id: str) -> dict:
    try:
        return svc.view(run_id)
    except KeyError:
        raise HTTPException(404, "We could not find that run.") from None


@app.get("/api/status")
def status():
    llm = LLM()
    return {"mode": mode(), "llm": llm.provider, "model": None if llm.provider == "rules" else llm.model}


@app.get("/api/places")
def places():
    return [p.model_dump(mode="json") for p in load_places().values()]


@app.get("/api/cities")
def cities():
    """Names for the search boxes. Any other city can still be typed."""
    return world.suggestions()


@app.get("/api/famous")
def famous(city: Annotated[list[str], Query(max_length=12)]):
    """What each place is famous for, and what to eat and buy in its city."""
    return {name: famous_in(name) for name in dict.fromkeys(city)}


@app.get("/api/photos")
def photos(city: Annotated[list[str], Query(max_length=12)]):
    """A cover for each city and a photo for each place, with the people to credit."""
    found = {name: photos_of(name) for name in dict.fromkeys(city)}
    return {"covers": {n: f["cover"] for n, f in found.items() if f["cover"]},
            "places": {i: p for f in found.values() for i, p in f["places"].items()}}


@app.get("/api/hotels")
def hotels(city: str, level: int = Query(ge=1, le=3)):
    """Real hotel names, apart from the plan, because the lookup of a new city can be slow."""
    known = world.find(city)
    return hotels_for(known.name, level, look=True) if known else []


@app.get("/api/photo-credits")
def photo_credits():
    return credits()


@app.post("/api/plans", status_code=201)
def new_plan(body: NewPlan, svc: Svc, who: Visitor):
    return {"id": svc.new_plan(body.text, wait=False, owner=who)}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, svc: Svc):
    return _view(svc, run_id)


@app.get("/api/waiting-repairs")
def waiting_repairs(svc: Svc, who: Visitor):
    """Real repairs that need an answer, for the Telegram bot."""
    if who:
        return []  # the bot belongs to one person, so the public website has none
    runs = [r for r in svc.store.recent_runs() if r["kind"] == "repair"]
    return [{"id": r["id"]} for r in runs if (svc.view(r["id"])["waiting_for"] or {}).get("type") == "approve_repair"]


@app.post("/api/plans/{run_id}/reply")
def reply_plan(run_id: str, body: PlanReply, svc: Svc):
    if _view(svc, run_id)["graph"] != "plan":
        raise HTTPException(409, "That run is not a plan.")
    return _answer(svc, run_id, body.model_dump())


@app.post("/api/repairs/{run_id}/reply")
def reply_repair(run_id: str, body: RepairReply, svc: Svc):
    view = _view(svc, run_id)
    waiting = view["waiting_for"] or {}
    expected = "relax" if body.action == "relax" else "approve_repair"
    if view["graph"] != "repair" or (body.action != "stop" and waiting.get("type") != expected):
        raise HTTPException(409, "That answer does not fit what we asked.")
    if body.action in ("accept", "reject") and body.option != waiting.get("option"):
        raise HTTPException(409, "The offer has changed. Please look again before you decide.")
    if body.action == "choose" and body.option not in [c["option"] for c in waiting.get("question", {}).get("choices", [])]:
        raise HTTPException(409, "That choice is no longer open. Please look again.")
    if body.action == "weights" and body.weights is None and body.id not in STYLES:
        raise HTTPException(422, "Please send the weights.")
    return _answer(svc, run_id, body.model_dump(exclude_none=True))


def _answer(svc: Service, run_id: str, answer: dict) -> dict:
    try:
        svc.reply(run_id, answer, wait=False)
    except NotWaiting as error:
        raise HTTPException(409, str(error)) from None
    return {"id": run_id}


@app.get("/api/trips")
def trips(svc: Svc, who: Visitor):
    return [{"id": i, "request": t.request, "version": t.version, "total": t.total, "budget": t.rules.budget,
             "cities": list(dict.fromkeys(x.city for x in t.items if x.type == "activity")),
             "start": min(x.start for x in t.items), "updated": u} for i, t, u in svc.store.trips(who)]


@app.get("/api/trips/{trip_id}")
def get_trip(trip_id: str, svc: Svc):
    trip = _trip(svc, trip_id)
    return {"id": trip_id, "trip": trip.model_dump(mode="json"), "total": trip.total,
            "trust": trust(trip, load_places()), "overview": overview(trip), "check": to_check(trip, load_places()),
            "plans": compare(trip)}


@app.post("/api/trips/{trip_id}/plan")
def change_plan(trip_id: str, body: PlanChoice, svc: Svc):
    """Switch a saved trip to another plan. The old one stays in the history."""
    trip = _trip(svc, trip_id)
    if trip.version != body.version:
        raise HTTPException(409, "Your trip has changed. Please open it again before you choose.")
    try:
        svc.store.save_trip(trip_id, accept(trip, choose(trip, body.plan), "You chose another plan"), replaces=trip.version)
    except StaleTrip:
        raise HTTPException(409, "Your trip has changed. Please open it again before you choose.") from None
    return {"id": trip_id}


@app.get("/api/trips/{trip_id}/pdf")
def get_pdf(trip_id: str, svc: Svc):
    return Response(trip_pdf(_trip(svc, trip_id)), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="payanam-{trip_id}.pdf"'})


@app.get("/api/trips/{trip_id}/risk")
def get_risk(trip_id: str, svc: Svc):
    return risk(_trip(svc, trip_id))


@app.post("/api/trips/{trip_id}/repairs", status_code=201)
def new_repair(trip_id: str, body: Trigger, svc: Svc):
    trip = _trip(svc, trip_id)
    try:
        if body.text:
            event: Disruption | str = body.text
        elif body.kind and body.item_id:
            event = make_disruption(trip, body.kind, body.item_id, body.delay_minutes)
        else:
            raise ValueError("Please describe the problem or pick one.")
        return {"id": svc.new_repair(trip_id, event, preview=body.preview, wait=False)}
    except KeyError:
        raise HTTPException(422, "That item is not in this trip.") from None
    except ValueError as error:
        raise HTTPException(422, str(error).splitlines()[0]) from None


@app.post("/api/trips/{trip_id}/check")
def check_now(trip_id: str, svc: Svc):
    """Look for real trouble. Finds it, but never starts a repair by itself."""
    trip, found, checked = _trip(svc, trip_id), [], []
    seen = set()
    for item in trip.items:
        if not item.active:
            continue
        try:
            if item.type == "activity" and item.outdoor and (item.city, item.start.date()) not in seen:
                seen.add((item.city, item.start.date()))
                w = call_tool("disruption", "daily_forecast", city=item.city, day=item.start.date())
                text = "no forecast for this day" if not w["available"] else \
                    f"{w['precipitation_sum']:g} mm rain, gusts {w['wind_gusts_10m_max']:g} km/h"
                checked.append({"what": f"Weather in {item.city} on {item.start:%d %b}", "result": text, "source": w["source"],
                                "attribution": w["attribution"], "warning": w.get("fallback_reason")})
                if w.get("bad_weather"):
                    found.append({"kind": "bad_weather", "item_id": item.id, "delay_minutes": 0,
                                  "text": f"Bad weather in {item.city}: {text}"})
            elif item.mode == "flight" and item.service_id.startswith(("SIM-", "EST-")):
                checked.append({"what": item.name, "result": f"{item.source} flight, so there is no live status", "source": item.source})
            elif item.mode == "flight":
                f = call_tool("disruption", "flight_status", flight_number=item.service_id.split("/")[0], day=item.start.date())
                checked.append({"what": item.name, "result": f["status"].replace("_", " "), "source": f["source"],
                                "attribution": f.get("attribution"), "warning": f.get("fallback_reason")})
                if f["status"] in ("cancelled", "delayed"):
                    found.append({"kind": f"transport_{f['status']}", "item_id": item.id,
                                  "delay_minutes": f.get("delay_minutes") or 0, "text": f"{item.name} is {f['status']}"})
        except ToolError as error:
            checked.append({"what": item.name, "result": "could not be checked", "source": "none", "warning": str(error)})
    rides = sum(i.type == "transport" and i.mode != "flight" and i.active for i in trip.items)
    if rides:
        checked.append({"what": f"{rides} train, bus or road trips", "result": "not real bookings, so there is no live status", "source": "simulated"})
    return {"checked_at": date.today(), "checked": checked, "found": found}


_built = ROOT / "frontend" / "dist"
if _built.exists():
    app.mount("/", StaticFiles(directory=_built, html=True), name="app")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0" if public() else "127.0.0.1", port=int(setting("PORT") or 8000))
