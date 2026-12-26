"""Cities, flights, roads, places and price levels for the whole world.

Real open data: cities, airports, which airports are linked (up to 2014),
road times and places. Our own estimates: departure times, fares and hotel
prices. Everything built here is therefore labelled "estimated".
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from zoneinfo import ZoneInfo

from ..config import DATA, setting
from ..mcp_servers.http import ApiError, get_json
from .models import HOME_OFFSET, Strict

FOLDER = DATA / "world"
CACHE = DATA / "cache" / "world"
HOME = ["Coimbatore", "Madurai", "Rameswaram", "Chennai", "Kochi"]  # our own city data and simulated rides
OLD_NAMES = {
    "bangalore": "bengaluru", "bombay": "mumbai", "calcutta": "kolkata", "madras": "chennai", "cochin": "kochi",
    "trivandrum": "thiruvananthapuram", "trichy": "tiruchirappalli", "pondicherry": "puducherry", "mysore": "mysuru",
    "new york": "new york city", "nyc": "new york city", "bali": "denpasar", "goa": "panjim", "panaji": "panjim",
    "saigon": "ho chi minh city", "peking": "beijing", "washington dc": "washington", "macau": "macau", "vizag": "visakhapatnam",
    "delhi": "new delhi", "la": "los angeles", "kl": "kuala lumpur", "phuket": "phuket", "maldives": "male", "benares": "varanasi"}
OTHER_COUNTRY_NAMES = {"usa": "US", "us": "US", "america": "US", "uk": "GB", "england": "GB", "britain": "GB", "scotland": "GB",
                       "uae": "AE", "holland": "NL", "korea": "KR", "czech republic": "CZ", "turkey": "TR", "vietnam": "VN"}
# Where a visitor usually lands, when that is not the capital.
MODERN = {"Madras": "Chennai", "Calcutta": "Kolkata", "Bangalore": "Bengaluru", "Cochin": "Kochi", "Milano": "Milan"}  # in the airport list
MAIN_CITY = {"US": "New York City", "AU": "Sydney", "CA": "Toronto", "BR": "Rio de Janeiro", "CH": "Zurich", "TR": "Istanbul",
             "AE": "Dubai", "ZA": "Cape Town", "NZ": "Auckland", "MA": "Marrakesh", "GB": "London", "VN": "Hanoi", "TZ": "Arusha"}

FLIGHT_KMH = 800
BEFORE_FLIGHT = 150  # minutes to reach the airport and check in
AFTER_FLIGHT = 75
CHANGE_OF_PLANE = 120
HOTEL_BASE = {1: 1200, 2: 3000, 3: 7000}  # our guess for a room and night in India
LEVELS = {1: "Budget", 2: "Mid-range", 3: "Luxury"}
INDIA_PRICES = 0.229  # World Bank price level, in the same scale as countries.json


class City(Strict):
    name: str  # unique: "Paris", or "Paris, United States"
    country: str
    code: str
    lat: float
    lon: float
    tz: str


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9, ]+", " ", text.lower().replace("'", "").replace(".", "")).strip()


@lru_cache
def _file(name: str):
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


@lru_cache
def _index() -> dict[str, list]:
    """Name -> rows, biggest city first."""
    found: dict[str, list] = {}
    for row in _file("cities"):
        for key in {plain(row[0]), plain(row[1])}:
            found.setdefault(key, []).append(row)
    return found


@lru_cache
def _countries() -> dict[str, str]:
    return {**{plain(c["name"]): code for code, c in _file("countries").items()}, **OTHER_COUNTRY_NAMES}


def country_code(name: str) -> str | None:
    return _countries().get(plain(name))


@lru_cache(maxsize=4096)
def find(name: str) -> City | None:
    """The city a traveller means. A country means its main city."""
    key = " ".join(plain(name).split())
    if not key:
        return None
    first, _, rest = (part.strip() for part in key.partition(","))
    first = OLD_NAMES.get(first, first)
    rows = _index().get(first, [])
    if rest:
        code = country_code(rest) or (rest.upper() if rest.upper() in _file("countries") else None)
        rows = [r for r in rows if r[2] == code]
    elif first in _countries() and not any(plain(r[1]) == first and r[2] == _countries()[first] for r in rows):
        code = _countries()[first]
        main = MAIN_CITY.get(code) or _file("countries")[code]["capital"]
        rows = [r for r in _index().get(plain(main), []) if r[2] == code]
    if not rows:
        return None
    row = rows[0]
    plain_name = unicodedata.normalize("NFKD", row[0]).encode("ascii", "ignore").decode()
    title, code = plain_name if len(plain_name) == len(row[0]) else row[1], row[2]
    biggest = _index()[plain(title)][0]
    home = next((h for h in HOME if plain(h) == plain(title) and code == "IN"), None)
    country = _file("countries")[code]["name"]
    return City(name=home or (title if biggest is row else f"{title}, {country}"),
                country=country, code=code, lat=row[3], lon=row[4], tz=row[5])


def first_night(arrival: datetime):
    """The night a traveller needs a bed for. Landing at 1 am still needs the night before."""
    return (arrival - timedelta(hours=6)).date()


def is_home(name: str) -> bool:
    return name in HOME


@lru_cache(maxsize=4096)
def _offset(tz: str, day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=ZoneInfo(tz)).utcoffset().total_seconds() // 60)


def offset(city: str, at: datetime) -> int:
    """Minutes ahead of UTC on that day. Unknown cities count as India."""
    found = None if is_home(city) else find(city)
    return _offset(found.tz, f"{at:%Y-%m-%d}T12:00") if found else HOME_OFFSET


def local_time(at_home: datetime, city: str) -> datetime:
    """This computer's clock is Indian time. What time is it in that city?"""
    return at_home + timedelta(minutes=offset(city, at_home) - HOME_OFFSET)


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1, lon1, lat2, lon2 = map(radians, (lat1, lon1, lat2, lon2))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


# -- flights ---------------------------------------------------------------
@lru_cache(maxsize=1024)
def airports_near(name: str) -> list[str]:
    """Airports with known routes, near enough to use, busiest first."""
    city = find(name)
    if city is None:
        return []
    far = {a: km(city.lat, city.lon, x[2], x[3]) for a, x in _file("airports").items()}
    routes = _file("routes")
    own = {a for a, x in _file("airports").items() if country_code(x[1]) == city.code}
    for reach, usable in ((120, own), (250, own), (120, far)):  # another country's airport is the last choice
        near = [a for a, d in far.items() if d <= reach and a in routes and a in usable]
        if near:
            size = {a: len(routes[a]) for a in near}
            most = max(size.values())
            return sorted((a for a in near if size[a] >= most / 10), key=lambda a: -size[a])[:4]
    return []


def _hop(a: str, b: str) -> float:
    x, y = _file("airports")[a], _file("airports")[b]
    return km(x[2], x[3], y[2], y[3])


@lru_cache(maxsize=2048)
def flight_routes(origin: str, destination: str) -> list[dict]:
    """Direct links if there are any, then the best ways with 1 stop, or 2."""
    routes, here, there = _file("routes"), airports_near(origin), airports_near(destination)
    if not here or not there or set(here) & set(there):
        return []
    into: dict[str, set] = {b: {a for a, to in routes.items() if b in to} for b in there}
    airlines = lambda path: min(routes[a][b] for a, b in zip(path, path[1:]))
    length = lambda path: sum(_hop(a, b) for a, b in zip(path, path[1:]))
    # A link that several airlines fly is a safer suggestion than a rare one.
    score = lambda path: length(path) + 900 / airlines(path)
    direct = [(a, b) for a in here for b in there if b in routes[a]]
    one = [(a, h, b) for a in here for b in there for h in routes[a] if h in into[b] and h not in (*here, *there)]
    two = []
    if not direct and not one:
        two = [(a, h, g, b) for a in here for b in there for h in routes[a] if h in routes and h not in (*here, *there)
               for g in routes[h] if g in into[b] and g not in (*here, *there, h)]
    found, seen = [], set()
    for paths, most in ((direct, 1), (one, 3), (two, 3)):
        taken = 0
        for path in sorted(paths, key=score):
            stops = tuple(city_of(a) for a in path[1:-1])
            if stops in seen or taken == most:
                continue
            seen.add(stops)
            taken += 1
            flown = length(path)
            found.append({"airports": list(path), "via": list(stops), "km": round(flown), "airlines": airlines(path),
                          "flying_minutes": round(flown / FLIGHT_KMH * 60 + 30 * (len(path) - 1)),
                          "fare": round((2000 + 3.5 * flown) / 100) * 100})
    return found


def city_of(airport: str) -> str:
    name = _file("airports")[airport][0]
    return MODERN.get(name, name)


# -- roads -------------------------------------------------------------------
@lru_cache(maxsize=1024)
def road(origin: str, destination: str) -> dict | None:
    """Real road distance and time from OpenStreetMap data, for nearby cities."""
    a, b = find(origin), find(destination)
    if a is None or b is None or km(a.lat, a.lon, b.lat, b.lon) > 600:
        return None

    def fetch():
        reply = get_json(f"https://router.project-osrm.org/route/v1/driving/{a.lon},{a.lat};{b.lon},{b.lat}", {"overview": "false"})
        found = (reply or {}).get("routes") or [None]
        return found[0] and {"km": round(found[0]["distance"] / 1000), "minutes": round(found[0]["duration"] / 60)}
    try:
        return _saved(f"roads/{_slug(origin)}_{_slug(destination)}", fetch)
    except ApiError:
        return None


# -- trains ------------------------------------------------------------------
NO_TRAINS = {"Imphal"}  # has a station building, but the line there is not finished


@lru_cache(maxsize=1024)
def has_station(name: str) -> bool:
    """A real railway station near the city, from OpenStreetMap. We only have the stations of India."""
    city = find(name)
    if city is None or city.code != "IN" or city.name in NO_TRAINS:
        return False
    return any(abs(lat - city.lat) < .2 and abs(lon - city.lon) < .2 and km(city.lat, city.lon, lat, lon) <= 15
               for lat, lon in _file("stations")["IN"])


def rail(origin: str, destination: str) -> dict | None:
    """Both cities have a station. Whether one train links them is not known, so the traveller must check."""
    a, b = find(origin), find(destination)
    if a is None or b is None or not (has_station(origin) and has_station(destination)):
        return None
    length = km(a.lat, a.lon, b.lat, b.lon) * 1.3  # a railway is about a third longer than a straight line
    return None if length < 30 else {"km": round(length), "minutes": round(length / 55 * 60 + 45), "fare": round((150 + 1.3 * length) / 50) * 50}


# -- places --------------------------------------------------------------------
PLACES_QUERY = """SELECT ?item ?name ?loc ?links (GROUP_CONCAT(DISTINCT ?kind;separator="|") AS ?kinds) WHERE {
 SERVICE wikibase:around { ?item wdt:P625 ?loc. bd:serviceParam wikibase:center "Point(%s %s)"^^geo:wktLiteral; wikibase:radius "%s". }
 ?item wikibase:sitelinks ?links. FILTER(?links >= %s)
 ?item wdt:P31 ?t. ?t rdfs:label ?kind. FILTER(lang(?kind)="en")
 ?item rdfs:label ?name. FILTER(lang(?name)="en")
} GROUP BY ?item ?name ?loc ?links ORDER BY DESC(?links) LIMIT 400"""
# First match wins: (words in Wikidata's own description of the kind, our type, outdoors?)
KINDS = [
    (r"museum|art gallery|planetarium", "museum", False),
    (r"temple|dargah|cathedral|basilica|church building|mosque|shrine|synagogue|gurdwara|pagoda|monastery|abbey|wat", "temple", False),
    (r"national park|urban park|park|garden|zoo|beach|botanical garden|lake|waterfall|nature reserve|aquarium", "nature", True),
    (r"market|marketplace|bazaar|souq|souk|shopping mall|shopping center|shopping street|department store", "shopping", False),
    (r"palace|castle|fort|fortress|mausoleum|archaeological site|ruins|roman amphitheatre|city gate|citadel|triumphal arch|tomb|world heritage site", "history", True),
    (r"observation tower|lattice tower|clock tower|tourist attraction|theme park|amusement park|ferris wheel|opera house|square|town square"
     r"|monument|colossal statue|landmark|architectural landmark|suspension bridge|bascule bridge|bridge|boulevard|avenue|fountain|monumental staircase|parliament building", "landmark", True)]
NEVER = re.compile(r"station|airport|aerodrome|attack|battle|crash|proposed|demolished|destroyed|abandoned|stock exchange|embassy|hospital"
                   r"|car park|business park|summit|official residence|presidential|cemetery|prison|big city|sovereign state|commune")
UNLESS_A_SIGHT = re.compile(r"organi[sz]ation|company|publishing|university|school|stadium|event|district")  # many museums are also these
NOT_BUILT = {"Dubailand", "Mall of Arabia"}  # planned, never opened, but listed like the rest
FAMOUS_TOWER = 60  # a skyscraper is a sight only when this many Wikipedias describe it
MOST_PLACES = 40


def fetch_places(name: str) -> dict:
    """Well-known sights near the centre, most famous first. Wikidata, CC0."""
    city = find(name)
    rows = []
    for links in (10, 3):  # small towns have less famous sights
        reply = get_json("https://query.wikidata.org/sparql",
                         {"query": PLACES_QUERY % (city.lon, city.lat, _reach(city), links), "format": "json"}, timeout=60)
        rows = _choose_places(city, reply["results"]["bindings"])
        if len(rows) >= 8:
            break
    return {"city": name, "source": "Wikidata, CC0", "fetched_on": f"{datetime.now():%Y-%m-%d}", "places": rows}


def _reach(city: City) -> int:
    """Kilometres from the centre. Very big cities are wider."""
    people = max((r[6] for r in _index().get(plain(city.name.split(",")[0]), []) if r[2] == city.code), default=0)
    return 20 if people > 3_000_000 else 15


def _choose_places(city: City, rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for row in rows:
        kinds, name = row["kinds"]["value"].lower(), row["name"]["value"]
        qid = row["item"]["value"].rsplit("/", 1)[1]
        if NEVER.search(kinds) or name in seen or name in NOT_BUILT or name in (city.name, f"{city.name} Island"):
            continue
        match = next(((t, out_) for words, t, out_ in KINDS if re.search(rf"\b(?:{words})\b", kinds)), None)
        if match is None and "skyscraper" in kinds and int(row["links"]["value"]) >= FAMOUS_TOWER:
            match = ("landmark", False)
        if match is None or (UNLESS_A_SIGHT.search(kinds) and match[0] not in ("museum", "temple", "history")):
            continue
        lon, lat = map(float, row["loc"]["value"][6:-1].split())
        seen.add(name)
        out.append({"id": f"wd-{qid}", "city": city.name, "name": name[0].upper() + name[1:], "type": match[0], "outdoor": match[1],
                    "lat": round(lat, 5), "lon": round(lon, 5), "source_url": f"https://www.wikidata.org/wiki/{qid}"})
    return out[:MOST_PLACES]


def ship(names: list[str]) -> None:
    """Save popular cities with the project, so they work without a lookup."""
    for name in names:
        path = FOLDER / "places" / f"{_slug(find(name).name)}.json"
        if not path.exists():
            path.write_text(json.dumps(fetch_places(find(name).name), ensure_ascii=False, indent=1), encoding="utf-8")


def places_of(name: str) -> list[dict]:
    """Saved places, or looked up once and then saved."""
    shipped = FOLDER / "places" / f"{_slug(name)}.json"
    if shipped.exists():
        return json.loads(shipped.read_text(encoding="utf-8"))["places"]
    return _saved(f"places/{_slug(name)}", lambda: fetch_places(name))["places"]


def saved_places() -> list[dict]:
    """Every world place looked up so far. The verifier checks against these."""
    return [p for folder in (FOLDER / "places", CACHE / "places") for path in sorted(folder.glob("*.json"))
            for p in _read(path, path.stat().st_mtime_ns)["places"]]


@lru_cache(maxsize=512)
def _read(path, changed):
    return json.loads(path.read_text(encoding="utf-8"))


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", plain(name)).strip("-")


def _saved(key: str, fetch):
    path = CACHE / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if setting("WORLD_LOOKUP", "on").lower() == "off":
        raise ApiError("looking up new cities is switched off")
    value = fetch()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return value


# -- prices ----------------------------------------------------------------------
def cost_factor(name: str) -> float:
    """How expensive the country is compared with India (World Bank price levels)."""
    city = find(name)
    level = _file("countries")[city.code]["price_level"] if city else None
    return max(0.5, (level or 0.45) / INDIA_PRICES)  # 0.45 is a middle value for countries without data


def room_price(name: str, level: int) -> tuple[int, int, int]:
    """(low, middle, high) for a room and night, in rupees. A rough estimate."""
    middle = HOTEL_BASE[level] * cost_factor(name)
    return tuple(round(middle * x / 100) * 100 for x in (0.7, 1, 1.4))


# -- rides, in the same shape as the simulated ones ---------------------------
def rides(origin: str, destination: str, day, people: int, modes: list[str]) -> list[dict]:
    """Door to door. Nobody publishes free timetables, so the hours are examples."""
    a, b = find(origin), find(destination)
    if a is None or b is None or a.name == b.name:
        return []
    found = []

    def add(service, mode, hour, minutes, fare, **extra):
        start = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour)
        leaves = offset(a.name, start)
        end = start + timedelta(minutes=round(minutes / 5) * 5 - leaves)
        lands = offset(b.name, end)
        found.append({"service_id": f"EST-{service}-{hour:02d}00", "mode": mode, "from_city": a.name, "to_city": b.name,
                      "start": start.isoformat(), "end": (end + timedelta(minutes=lands)).isoformat(),
                      "start_offset": leaves, "end_offset": lands, "cost": fare * people, "source": "estimated", **extra})
    if "flight" in modes:
        for r in flight_routes(a.name, b.name):
            stops = len(r["via"])
            total = BEFORE_FLIGHT + r["flying_minutes"] + CHANGE_OF_PLANE * stops + AFTER_FLIGHT
            for hour in (9, 19, 14, 5)[:r["airlines"]]:  # one airline on a link: one flight a day
                add("-".join(r["airports"]), "flight", hour, total, r["fare"], via=r["via"], airports=r["airports"])
    if "train" in modes and (by_rail := rail(a.name, b.name)):
        for hour in (6, 14, 21):
            add(f"RAIL-{_slug(a.name)}-{_slug(b.name)}".upper(), "train", hour, by_rail["minutes"], by_rail["fare"])
    if "bus" in modes and (by_road := road(a.name, b.name)):
        factor = (cost_factor(a.name) + cost_factor(b.name)) / 2
        for hour in (7, 13, 21):
            add(f"ROAD-{_slug(a.name)}-{_slug(b.name)}".upper(), "bus", hour, by_road["minutes"] * 1.2,
                round(by_road["km"] * 2 * factor / 50 + 1) * 50)
    return found


def ways(origin: str, destination: str) -> list[dict]:
    """Every way we know between two cities, direct first, for one person."""
    found = [{"mode": "flight", "via": r["via"], "airports": r["airports"], "fare": r["fare"],
              "minutes": r["flying_minutes"] + CHANGE_OF_PLANE * len(r["via"])} for r in flight_routes(origin, destination)]
    if by_rail := rail(origin, destination):
        found.append({"mode": "train", "via": [], "airports": [], "fare": by_rail["fare"], "minutes": by_rail["minutes"]})
    if by_road := road(origin, destination):
        fare = by_road["km"] * (cost_factor(origin) + cost_factor(destination))
        found.append({"mode": "bus", "via": [], "airports": [], "fare": fare, "minutes": round(by_road["minutes"] * 1.2)})
    return [{**{k: v for k, v in w.items() if k != "fare"}, "from_city": origin, "to_city": destination,
             "price_low": round(w["fare"] * 0.75 / 100) * 100, "price_high": round(w["fare"] * 1.5 / 100) * 100} for w in found]


WORDS_NOT_CITIES = {"of", "and", "the", "a", "in", "is", "to", "from", "by", "no", "my", "we", "me", "for", "with", "budget", "trip", "plan",
                    "visit", "days", "day", "people", "temple", "museum", "nature", "history", "food", "hotel", "bus", "train", "flight", "date",
                    "beach", "sun", "sat", "mon", "may", "march", "january", "june", "july", "august", "of us", "us", "relaxed", "comfort", "central",
                    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "february", "april", "september", "october",
                    "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "most", "best", "home", "return", "start", "nature", "shopping", "adults", "kids", "friends", "family", "la", "male", "split", "same"}


def mentioned(text: str) -> list[tuple[int, int, str]]:
    """City and country names in a sentence: (from, to, city name). No model needed."""
    words = [(m.start(), m.end(), m.group()) for m in re.finditer(r"[^\W\d_][\w'.-]*", text)]
    found, i = [], 0
    while i < len(words):
        for size in (4, 3, 2, 1):
            chunk = words[i:i + size]
            if len(chunk) < size:
                continue
            start, end = chunk[0][0], chunk[-1][1]
            said = text[start:end].rstrip(".")
            before = text[:start].rstrip().lower()
            # "nice" is only a city after "to", "from" and the like, or in capitals mid-sentence.
            place_like = re.search(r"(\b(from|to|visit|and|via|in|see|then)|,)$", before) or \
                re.match(r"\s+to\s", text[end:].lower()) or (said[0].isupper() and i > 0)
            if "," in said or (plain(said) in WORDS_NOT_CITIES and said not in ("USA", "UK", "US", "UAE")) or not place_like:
                continue
            city = find(said)
            if city:
                after = re.match(r",\s*([A-Z][\w ]+?)(?=[,.]|$|\s+(?:to|for|and|with|on)\b)", text[end:])
                if after and country_code(after.group(1)) and find(f"{said}, {after.group(1)}"):
                    city, end = find(f"{said}, {after.group(1)}"), end + after.end()
                found.append((start, end, city.name))
                while i < len(words) and words[i][0] < end:
                    i += 1
                break
        else:
            i += 1
    return found


def suggestions() -> list[str]:
    """City names for the search boxes: ours first, then the biggest."""
    names = [c.name for row in _file("cities")[:4000] if (c := find(f"{row[1]}, {row[2]}"))]
    return list(dict.fromkeys([*HOME, *names]))
