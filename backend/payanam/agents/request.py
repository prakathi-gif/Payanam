"""Step A: understand the request, then ask, assume or refuse in plain Python."""
import math
import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ..config import setting
from ..core.models import Strict, Style
from ..core import world
from ..core.places import load_places
from ..llm.provider import LLM, LLMUnavailable
from ..mcp_servers.http import ApiError
from .base import SAFETY, data

CITIES = world.HOME
IDEAS = ["Singapore", "Dubai", "Paris", "Tokyo", "London"]
AIRPORTS = {"CJB": "Coimbatore", "IXM": "Madurai", "MAA": "Chennai", "COK": "Kochi"}
TYPES = ["temple", "museum", "nature", "history", "shopping", "food", "landmark"]
MAX_LENGTH = 1000
STANDARD_DAYS = 30
MAX_DAYS = 90  # a "longer trip", for example the 90 days many visas allow
LONG_TRIP = 21  # from here on we add advice, but never refuse
MAX_CITIES = 5
Mode = Literal["train", "bus", "flight"]
MODES = ["train", "bus", "flight"]
_WORDS = {"train": r"trains?|railways?|rail", "bus": r"bus(?:es)?|by road|by car", "flight": r"flights?|planes?|aeroplanes?|by air|fly(?:ing)?"}
_ANY = "|".join(_WORDS.values())
_NOT = (r"(?:\b(?:no|not|avoid|without|never|dont|except)\b|n't\b)"
        rf"(?:\s+(?:want|like|to|go|going|travel|travelling|by|through|the|a|any|in|on|take|taking|via|use|using|or|and|{_ANY}))*?\s+(?:{{}})\b")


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
    likes: list[Literal["temple", "museum", "nature", "history", "shopping", "food", "landmark"]]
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
    skip: list[str] = []  # place ids the traveller removed
    forbidden_modes: list[Mode] = []
    hotel_level: int | None = Field(default=None, ge=1, le=3)
    pace: Literal["relaxed", "packed"] | None = None
    food: str | None = None
    style: Style | None = None  # what hurts most when a trip must change
    not_before: date | None = None  # rides must leave on this day or later
    assumptions: dict[str, str] = {}  # field -> what we assumed, in words
    notes: list[str] = []

    @field_validator("origin")
    @classmethod
    def known_origin(cls, value):
        return None if value is None else known_city(value)

    @field_validator("destinations")
    @classmethod
    def known_destinations(cls, value):
        return list(dict.fromkeys(known_city(v) for v in value))

    @field_validator("must_visit", "skip")
    @classmethod
    def known_places(cls, value):
        if value and set(value) - set(load_places()):
            raise ValueError("unknown place")
        return value


def known_city(name: str) -> str:
    city = world.find(name)
    if city is None:
        raise ValueError(f"we could not find a city called {name[:40]}")
    return city.name


def look_up(cities: list[str]) -> None:
    """Get the sights of new cities, so must-visit wishes can be matched."""
    for c in cities:
        if not world.is_home(c):
            try:
                world.places_of(c)
            except ApiError:
                pass  # planning tries again, and says so if it still fails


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
            "must_visit are the traveller's own words. Write cities in English, with the country only if the "
            "traveller names both. If they name only a country, use the country. start_date is YYYY-MM-DD; today is "
            f"{today} ({today:%A}). {SAFETY}"), data(text), Extracted)
    except LLMUnavailable as error:
        found, how = read_with_rules(text, today), f"simple rules ({error})"
    return to_brief(found, text, today, how)


MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"


def read_date(low: str, today: date) -> tuple[date | None, str]:
    """A typed date such as 2027-01-07, 7/1/2027, 7 January or Jan 7th, and the text without it."""
    for pattern, order in ((r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", "ymd"), (r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b", "dmy"),
                           (rf"\b{_DAY}\s+(?:of\s+)?{_MONTH}(?:\s+(\d{{4}}))?\b", "dmy"), (rf"\b{_MONTH}\s+{_DAY}(?:\s+(\d{{4}}))?\b", "mdy")):
        m = re.search(pattern, low)
        if not m:
            continue
        part = dict(zip(order, m.groups()))
        month = MONTHS.index(part["m"]) + 1 if part["m"] in MONTHS else int(part["m"])
        try:
            found = date(int(part["y"] or today.year), month, int(part["d"]))
            if not part["y"] and found < today:  # no year means the next time it comes round
                found = found.replace(year=today.year + 1)
        except ValueError:
            continue
        return found, low[:m.start()] + " " + low[m.end():]
    return None, low


def read_modes(text: str) -> tuple[list[str], list[str]]:
    """The transport the traveller asked for, and the transport they refused."""
    low = re.sub(r"\b(train|rail|railway|bus)\s+(museum|station|stand|stop)\b", " ", text.lower().replace("\u2019", "'"))
    refused = [m for m in MODES if re.search(_NOT.format(_WORDS[m]), low)]
    wanted = [m for m in MODES if m not in refused and re.search(rf"\b(?:{_WORDS[m]})\b", low)]
    return wanted, refused


def not_these(wanted: list[str], refused: list[str]) -> list[str]:
    """Someone who asks for a train does not want a flight."""
    return [m for m in MODES if m in refused or (wanted and m not in wanted)]


def read_with_rules(text: str, today: date) -> Extracted:
    """The stand-in without a model. Covers plain phrasing only."""
    low = text.lower().replace(",", "")
    spots = _cities_in(text)
    cities = list(dict.fromkeys(c for _, _, c in spots))
    origin = next((c for a, _, c in spots if re.search(r"\bfrom\s*$", text[:a].lower())), None)
    if origin is None and len(cities) > 1 and re.match(r"\s+to\s", text[spots[0][1]:].lower()):
        origin = cities[0]
    look_up([c for c in cities if c != origin])

    day, low = read_date(low, today)

    def number(pattern, cast=int):
        m = re.search(pattern, low)
        return cast(m.group(1)) if m else None
    budget = number(r"(?:budget(?: of| is)?|rs\.?|₹|inr|under|within)\s*₹?\s*(\d{3,8})", float) or \
        number(r"\b(\d{4,8})\b(?!-)", float)
    start = day.isoformat() if day else None
    if not start and "tomorrow" in low:
        start = (today + timedelta(days=1)).isoformat()
    if not start and "weekend" in low:
        start = next_weekend(today).isoformat()
    words = {"temple": "temple", "museum": "museum", "nature": "nature|beach|sea", "history": "histor|fort|palace",
             "shopping": "shop", "food": "food|eat", "landmark": "landmark|sightseeing|famous"}
    length = number(r"(\d+)[\s-]*days?\b")
    for word, size in (("week", 7), ("month", 30)):
        if length is None and (m := re.search(rf"\b(\d+|an?|one|two|three)[\s-]+{word}s?\b", low)):
            length = size * int({"a": 1, "an": 1, "one": 1, "two": 2, "three": 3}.get(m.group(1), m.group(1)))
    return Extracted(
        origin=origin, destinations=[c for c in cities if c != origin], start_date=start,
        days=length, people=number(r"(\d+)\s*(?:people|persons|adults|of us|friends)"),
        children=number(r"(\d+)\s*(?:child|kid)"), elderly=number(r"(\d+)\s*(?:elderly|senior)"),
        accessibility="wheelchair" if "wheelchair" in low else None, budget=budget,
        likes=[k for k, v in words.items() if re.search(v, re.sub(r"(?:no|avoid) \w+", "", low))],
        must_visit=[p.name for c in cities if c != origin for p in load_places(c).values()
                    if re.search(rf"\b{re.escape(p.name.lower().split(',')[0])}\b", low)],
        avoid=[k for k in words if re.search(rf"(?:no|avoid) {k}", low)],
        forbidden_modes=not_these(*read_modes(text)),
        hotel_level="budget" if "cheap hotel" in low or "budget hotel" in low else
        "comfort" if "luxury" in low or "comfort" in low else None,
        pace="packed" if "packed" in low else "relaxed" if "relaxed" in low else None,
        food=next((f for f in ("vegetarian", "vegan", "jain", "halal") if f in low), None))


def _cities_in(text: str) -> list[tuple[int, int, str]]:
    ours = [(m.start(), m.end(), c) for c in CITIES for m in re.finditer(rf"\b{c}\b", text, re.IGNORECASE)]
    others = [x for x in world.mentioned(text) if not any(x[0] < b and x[1] > a for a, b, _ in ours)]
    return sorted(ours + others)


def to_brief(found: Extracted, text: str, today: date, how: str) -> Brief:
    """Turn words into checked values. Anything we cannot use becomes a note."""
    notes = [f"Request read by {how}"]
    def city(name):
        known = world.find(name or "")
        if name and not known:
            notes.append(f"We could not find a city called {name[:40]}")
        if known and world.country_code(name) and world.plain(name) != world.plain(known.name):
            notes.append(f"You named a country, so we chose {known.name} for {name[:40]}")
        return known and known.name
    origin = city(found.origin)
    destinations = [c for c in map(city, found.destinations) if c and c != origin]
    look_up(destinations)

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
        shared = {p.id: len(words & set(re.findall(r"[a-z]{4,}", world.plain(p.name)))) for c in destinations for p in load_places(c).values()}
        hits = sorted((i for i in shared if shared[i]), key=lambda i: -shared[i])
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
    # The words decide. A model may miss "by train", which would break a clear wish.
    wanted, refused = read_modes(text)
    forbidden = not_these(wanted, refused) or [m for m in MODES if m in found.forbidden_modes and m not in wanted]
    positive = lambda n, top: n if n and 0 < n <= top else None
    return Brief(
        text=text, origin=origin, destinations=destinations, start_date=start,
        days=positive(found.days, 365), people=positive(found.people, 20),
        children=max(0, min(found.children or 0, 20)), elderly=max(0, min(found.elderly or 0, 20)),
        accessibility=found.accessibility, budget=positive(found.budget, 1e8), likes=list(found.likes) or None,
        must_visit=list(dict.fromkeys(must)), avoid=avoid, forbidden_modes=forbidden,
        hotel_level={"budget": 1, "mid-range": 2, "comfort": 3}.get(found.hotel_level),
        pace=found.pace, food=found.food, style=read_style(text), notes=notes)


def read_style(text: str) -> str | None:
    low = text.lower()
    if re.search(r"\b(business|work trip|conference|client)\b", low):
        return "business"
    if re.search(r"\b(backpack\w*|budget travell?ers?|low[- ]cost|cheapest|student trip)\b", low):
        return "budget"
    return "family" if re.search(r"\b(family|kids?|children|parents|grandparents|elderly|wheelchair)\b", low) else None


def next_weekend(today: date) -> date:
    return today + timedelta(days=(5 - today.weekday()) % 7 or 7)


def questions(brief: Brief, today: date) -> list[dict]:
    """Only about things that change the whole plan. Every one can be skipped, except where to go."""
    asked = []
    if not brief.destinations:
        asked.append({"field": "destinations", "text": "Where would you like to go?", "options": [
            {"label": c, "patch": {"destinations": [c]}} for c in [*IDEAS, *CITIES] if c != brief.origin], "any_city": True})
    if brief.start_date is None or brief.days is None:
        first = brief.start_date or next_weekend(today)
        lengths = [brief.days] if brief.days else [1, 2, 3] if all(map(world.is_home, brief.destinations)) else [3, 5, 7]
        asked.append({"field": "dates", "text": "When do you start, and for how many days?", "options": [
            {"label": f"{d:%a %d %b}, {n} day{'s' * (n > 1)}", "patch": {"start_date": d.isoformat(), "days": n}}
            for d in ([first] if brief.start_date else [first, first + timedelta(days=7)]) for n in lengths]})
    if brief.people is None:
        asked.append({"field": "people", "text": "How many people, and are there children or elderly travellers?",
                      "options": [{"label": "1 adult", "patch": {"people": 1}},
                                  {"label": "2 adults", "patch": {"people": 2}},
                                  {"label": "2 adults, 1 child", "patch": {"people": 3, "children": 1}},
                                  {"label": "2 adults, 2 elderly", "patch": {"people": 4, "elderly": 2}}]})
    if asked and not brief.forbidden_modes:
        asked.append({"field": "travel", "text": "How do you want to travel?", "help": "Skip this and we choose the best way.", "many": True, "options": [
            {"label": label, "patch": {"travel_by": [m]}} for m, label in (("train", "Train"), ("bus", "Bus or car"), ("flight", "Flight"))]})
    if asked and brief.budget is None:
        asked.append({"field": "budget", "text": "How much do you want to spend?", "help": "Pick one and we work out the amount, or type your own.",
                      "options": [{"label": "Low cost", "patch": {"hotel_level": 1}}, {"label": "Normal", "patch": {"hotel_level": 2}},
                                  {"label": "Comfortable", "patch": {"hotel_level": 3}}]})
    if brief.likes is None:
        asked.append({"field": "likes", "text": "What do you like?", "options": [
            {"label": t.title(), "patch": {"likes": [t]}} for t in TYPES], "many": True})
    return asked[:5]


def fill_in(brief: Brief, today: date) -> Brief:
    """Assume the rest, and write down every assumption so the user can edit it."""
    b = brief.model_copy(deep=True)
    b.not_before = today + timedelta(days=1)  # today's rides may already have left
    said = b.assumptions

    def assume(field, value, words):
        if getattr(b, field) in (None, []):
            setattr(b, field, value)
            said[field] = words
    usual = usual_days(b)
    assume("days", usual, f"{usual} days")
    assume("start_date", next_weekend(today), f"Starting {next_weekend(today):%a %d %b %Y}")
    assume("people", 2, "2 people")
    if b.origin is None:
        home = AIRPORTS.get(setting("DEFAULT_ORIGIN_IATA").upper(), "Chennai")
        home = next(c for c in [home, *CITIES] if c not in b.destinations)
        assume("origin", home, f"Starting from {home}")
    assume("hotel_level", 2, "Mid-range hotel")
    assume("pace", "relaxed", "Relaxed pace")
    with_care = b.children or b.elderly or b.accessibility
    assume("style", "family" if with_care else "balanced", "Family style: if something breaks, we protect your hotel and arrival time first"
           if with_care else "Balanced style: if something breaks, visits, hotel and time all count")
    if b.likes is None:
        b.likes = []
        said["likes"] = "A mix of popular places"
    if b.budget is None:
        guess = usual_budget(b)
        assume("budget", guess, f"Budget of ₹{guess:,}")
    said["budget_scope"] = "The budget is for everyone and includes the return trip"
    allowed = [{"bus": "bus or car"}.get(m, m) for m in MODES if m not in b.forbidden_modes]
    said["transport"] = f"Travel by {' or '.join(allowed)} only" if b.forbidden_modes else "Cheapest sensible transport"
    if b.food is None:
        said["food"] = "No food restriction"
    return b


def usual_days(b: Brief) -> int:
    away = [world.find(c) for c in b.destinations if not world.is_home(c)]
    if not away:
        return max(2, len(b.destinations))
    home = world.find(b.origin) if b.origin else None
    abroad = any(c.code != (home.code if home else "IN") for c in away)
    return min(STANDARD_DAYS, max(5 if abroad else 3, 2 * len(b.destinations)))


def usual_budget(b: Brief) -> int:
    """Estimated fares and hotels plus a quarter, or our flat guess at home."""
    if all(map(world.is_home, [b.origin, *b.destinations])):
        return {1: 2500, 3: 6500}.get(b.hotel_level, 4000) * b.people * b.days
    route = [b.origin, *b.destinations, b.origin]
    def fare(a, z):
        ways = [w for w in world.ways(a, z) if w["mode"] not in b.forbidden_modes]
        flies = any(w["mode"] == "flight" for w in ways)
        return min((w["price_high"] / 1.5 for w in ways if not (flies and w["mode"] == "train" and w["minutes"] > 14 * 60)), default=2000)
    fares = [fare(a, z) for a, z in zip(route, route[1:])]
    night = max(world.room_price(c, b.hotel_level)[1] for c in b.destinations)
    return math.ceil((sum(fares) * b.people + night * b.days * rooms_for(b.people)) * 1.25 / 5000) * 5000


def obvious_problem(b: Brief) -> str | None:
    if b.days > MAX_DAYS:
        return f"We plan trips of up to {MAX_DAYS} days, and you asked for {b.days}."
    if len(b.destinations) > MAX_CITIES:
        return f"We plan up to {MAX_CITIES} cities in one trip."
    if len(b.destinations) > b.days:
        return f"{len(b.destinations)} cities in {b.days} day{'s' * (b.days > 1)} leaves no time to see them."
    if b.origin in b.destinations:
        return "The start city and the destination are the same."
    return None


def rooms_for(people: int) -> int:
    return math.ceil(people / 2)
