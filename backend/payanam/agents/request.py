"""Step A: understand the request, then ask, assume or refuse in plain Python."""
import math
import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ..config import setting
from ..core.models import Strict
from ..core.places import load_places
from ..llm.provider import LLM, LLMUnavailable
from .base import SAFETY, data

CITIES = ["Coimbatore", "Madurai", "Rameswaram", "Chennai", "Kochi"]
AIRPORTS = {"CJB": "Coimbatore", "IXM": "Madurai", "MAA": "Chennai", "COK": "Kochi"}
TYPES = ["temple", "museum", "nature", "history", "shopping", "food"]
MAX_LENGTH = 1000
MAX_DAYS = 3
Mode = Literal["train", "bus", "flight"]


class Extracted(BaseModel):
    """What the traveller actually said. Null or empty means they did not say."""
    origin: str | None
    destinations: list[str]
    start_date: str | None
    days: int | None
    people: int | None
    children: int | None
    elderly: int | None
    accessibility: str | None
    budget: float | None
    likes: list[Literal["temple", "museum", "nature", "history", "shopping", "food"]]
    must_visit: list[str]
    avoid: list[str]
    forbidden_modes: list[Mode]
    hotel_level: Literal["budget", "mid-range", "comfort"] | None
    pace: Literal["relaxed", "packed"] | None
    food: str | None


class Brief(Strict):
    """The complete, checked request that planning works from."""
    text: str = ""
    origin: str | None = None
    destinations: list[str] = []
    start_date: date | None = None
    days: int | None = Field(default=None, ge=1)
    people: int | None = Field(default=None, ge=1, le=20)
    children: int = Field(default=0, ge=0)
    elderly: int = Field(default=0, ge=0)
    accessibility: str | None = None
    budget: float | None = Field(default=None, gt=0)
    likes: list[str] | None = None
    must_visit: list[str] = []  # place ids
    avoid: list[str] = []  # place types
    forbidden_modes: list[Mode] = []
    hotel_level: int | None = Field(default=None, ge=1, le=3)
    pace: Literal["relaxed", "packed"] | None = None
    food: str | None = None
    not_before: date | None = None  # rides must leave on this day or later
    assumptions: dict[str, str] = {}  # field -> what we assumed, in words
    notes: list[str] = []

    @field_validator("origin")
    @classmethod
    def known_origin(cls, value):
        if value is not None and value not in CITIES:
            raise ValueError(f"we only cover {', '.join(CITIES)}")
        return value

    @field_validator("destinations")
    @classmethod
    def known_destinations(cls, value):
        if any(v not in CITIES for v in value):
            raise ValueError(f"we only cover {', '.join(CITIES)}")
        return list(dict.fromkeys(value))

    @field_validator("must_visit")
    @classmethod
    def known_places(cls, value):
        if any(v not in load_places() for v in value):
            raise ValueError("unknown place")
        return value


def understand(llm: LLM, text: str, today: date) -> Brief:
    text = text.strip()
    if not text:
        raise ValueError("Please describe the trip you want.")
    if len(text) > MAX_LENGTH:
        raise ValueError(f"Please keep the request under {MAX_LENGTH} characters.")
    how = "the language model"
    try:
        found = llm.ask("request", (
            "Extract trip details as JSON. Copy only what the traveller said. Use null or an empty list for "
            "anything not said; never guess. budget is the total in rupees. likes are place types. avoid and "
            "must_visit are the traveller's own words. start_date is YYYY-MM-DD; today is "
            f"{today} ({today:%A}). {SAFETY}"), data(text), Extracted)
    except LLMUnavailable as error:
        found, how = read_with_rules(text, today), f"simple rules ({error})"
    return to_brief(found, text, today, how)


def read_with_rules(text: str, today: date) -> Extracted:
    """The stand-in without a model. Covers plain phrasing only."""
    low = text.lower().replace(",", "")
    order = sorted((m.start(), c) for c in CITIES if (m := re.search(rf"\b{c.lower()}\b", low)))
    cities = [c for _, c in order]
    origin = next((c for c in cities if re.search(rf"from {c.lower()}", low)), None)
    if origin is None and len(cities) > 1 and re.search(rf"{cities[0].lower()}\s+to\s", low):
        origin = cities[0]

    def number(pattern, cast=int):
        m = re.search(pattern, low)
        return cast(m.group(1)) if m else None
    budget = number(r"(?:budget(?: of| is)?|rs\.?|₹|inr|under|within)\s*₹?\s*(\d{3,8})", float) or \
        number(r"\b(\d{4,8})\b(?!-)", float)
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", low)
    start = iso.group(1) if iso else None
    if not start and "tomorrow" in low:
        start = (today + timedelta(days=1)).isoformat()
    if not start and "weekend" in low:
        start = next_weekend(today).isoformat()
    words = {"temple": "temple", "museum": "museum", "nature": "nature|beach|sea", "history": "histor|fort|palace",
             "shopping": "shop", "food": "food|eat"}
    return Extracted(
        origin=origin, destinations=[c for c in cities if c != origin], start_date=start,
        days=number(r"(\d+)[\s-]*days?\b"), people=number(r"(\d+)\s*(?:people|persons|adults|of us|friends)"),
        children=number(r"(\d+)\s*(?:child|kid)"), elderly=number(r"(\d+)\s*(?:elderly|senior)"),
        accessibility="wheelchair" if "wheelchair" in low else None, budget=budget,
        likes=[k for k, v in words.items() if re.search(v, re.sub(r"(?:no|avoid) \w+", "", low))],
        must_visit=[p.name for p in load_places().values() if p.name.lower().split(",")[0] in low],
        avoid=[k for k in words if re.search(rf"(?:no|avoid) {k}", low)],
        forbidden_modes=[m for m in ("train", "bus", "flight") if re.search(rf"(?:no|avoid|without) {m}", low)],
        hotel_level="budget" if "cheap hotel" in low or "budget hotel" in low else
        "comfort" if "luxury" in low or "comfort" in low else None,
        pace="packed" if "packed" in low else "relaxed" if "relaxed" in low else None,
        food=next((f for f in ("vegetarian", "vegan", "jain", "halal") if f in low), None))


def to_brief(found: Extracted, text: str, today: date, how: str) -> Brief:
    """Turn words into checked values. Anything we cannot use becomes a note."""
    notes = [f"Request read by {how}"]
    by_lower = {c.lower(): c for c in CITIES}

    def city(name):
        known = by_lower.get((name or "").strip().lower())
        if name and not known:
            notes.append(f"We do not cover {name[:40]} yet")
        return known
    origin = city(found.origin)
    destinations = [c for c in map(city, found.destinations) if c and c != origin]

    start = None
    if found.start_date:
        try:
            start = date.fromisoformat(found.start_date)
            if start < today:
                notes.append(f"{start} is in the past, so please choose another date")
                start = None
        except ValueError:
            notes.append("The start date was not clear")

    must = []
    for wanted in found.must_visit:
        words = set(re.findall(r"[a-z]{4,}", wanted.lower())) - {"temple", "museum", "beach", "amman"}
        hits = [p.id for p in load_places().values()
                if words & set(re.findall(r"[a-z]{4,}", p.name.lower())) and p.city in destinations]
        if hits:
            must += hits[:1]
        else:
            notes.append(f"\"{wanted[:60]}\" is not in our data, so it cannot be planned")
    avoid = [t for t in TYPES if any(t in a.lower() for a in found.avoid)]
    for word in found.avoid:
        if not any(t in word.lower() for t in TYPES):
            notes.append(f"We cannot check \"avoid {word[:40]}\"")
    if found.food:
        notes.append("We have no restaurant data, so your food wish is noted but not checked")
    if found.accessibility:
        notes.append("We have no accessibility data, so please call each place before you go")
    positive = lambda n, top: n if n and 0 < n <= top else None
    return Brief(
        text=text, origin=origin, destinations=destinations, start_date=start,
        days=positive(found.days, 60), people=positive(found.people, 20),
        children=max(0, min(found.children or 0, 20)), elderly=max(0, min(found.elderly or 0, 20)),
        accessibility=found.accessibility, budget=positive(found.budget, 1e8), likes=list(found.likes) or None,
        must_visit=list(dict.fromkeys(must)), avoid=avoid, forbidden_modes=found.forbidden_modes,
        hotel_level={"budget": 1, "mid-range": 2, "comfort": 3}.get(found.hotel_level),
        pace=found.pace, food=found.food, notes=notes)


def next_weekend(today: date) -> date:
    return today + timedelta(days=(5 - today.weekday()) % 7 or 7)


def questions(brief: Brief, today: date) -> list[dict]:
    """At most three, and only about things that change the whole plan."""
    asked = []
    if not brief.destinations:
        asked.append({"field": "destinations", "text": "Where would you like to go?", "options": [
            {"label": c, "patch": {"destinations": [c]}} for c in CITIES if c != brief.origin]})
    if brief.start_date is None or brief.days is None:
        first = brief.start_date or next_weekend(today)
        lengths = [brief.days] if brief.days else [1, 2, 3]
        asked.append({"field": "dates", "text": "When do you start, and for how many days?", "options": [
            {"label": f"{d:%a %d %b}, {n} day{'s' * (n > 1)}", "patch": {"start_date": d.isoformat(), "days": n}}
            for d in ([first] if brief.start_date else [first, first + timedelta(days=7)]) for n in lengths]})
    if brief.people is None:
        asked.append({"field": "people", "text": "How many people, and are there children or elderly travellers?",
                      "options": [{"label": "1 adult", "patch": {"people": 1}},
                                  {"label": "2 adults", "patch": {"people": 2}},
                                  {"label": "2 adults, 1 child", "patch": {"people": 3, "children": 1}},
                                  {"label": "2 adults, 2 elderly", "patch": {"people": 4, "elderly": 2}}]})
    if brief.likes is None:
        asked.append({"field": "likes", "text": "What do you like?", "options": [
            {"label": t.title(), "patch": {"likes": [t]}} for t in TYPES], "many": True})
    return asked[:3]


def fill_in(brief: Brief, today: date) -> Brief:
    """Assume the rest, and write down every assumption so the user can edit it."""
    b = brief.model_copy(deep=True)
    b.not_before = today + timedelta(days=1)  # today's rides may already have left
    said = b.assumptions

    def assume(field, value, words):
        if getattr(b, field) in (None, []):
            setattr(b, field, value)
            said[field] = words
    assume("days", 2, "2 days")
    assume("start_date", next_weekend(today), f"Starting {next_weekend(today):%a %d %b %Y}")
    assume("people", 2, "2 people")
    if b.origin is None:
        home = AIRPORTS.get(setting("DEFAULT_ORIGIN_IATA").upper(), "Chennai")
        home = next(c for c in [home, *CITIES] if c not in b.destinations)
        assume("origin", home, f"Starting from {home}")
    assume("hotel_level", 2, "Mid-range hotel")
    assume("pace", "relaxed", "Relaxed pace")
    if b.likes is None:
        b.likes = []
        said["likes"] = "A mix of popular places"
    if b.budget is None:
        guess = 4000 * b.people * b.days
        assume("budget", guess, f"Budget of ₹{guess:,}")
    said["budget_scope"] = "The budget is for everyone and includes the return trip"
    said["transport"] = "Cheapest sensible transport" + (
        ", without " + " or ".join(b.forbidden_modes) if b.forbidden_modes else "")
    if b.food is None:
        said["food"] = "No food restriction"
    return b


def obvious_problem(b: Brief) -> str | None:
    if b.days > MAX_DAYS:
        return f"We plan trips of up to {MAX_DAYS} days, and you asked for {b.days}."
    if len(b.destinations) > b.days:
        return f"{len(b.destinations)} cities in {b.days} day{'s' * (b.days > 1)} leaves no time to see them."
    if b.origin in b.destinations:
        return "The start city and the destination are the same."
    return None


def rooms_for(people: int) -> int:
    return math.ceil(people / 2)
