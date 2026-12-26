"""Real airline and hotel names to look up. Suggestions only: we never check seats, rooms or prices."""
import json
import math
import re
import time

from ..config import setting
from ..mcp_servers.http import ApiError, get_json
from . import world

SHIPPED = world.FOLDER / "hotels.json"
FAILED: dict[str, float] = {}
SERVER = "https://overpass-api.de/api/interpreter"
QUERY = """[out:json][timeout:40];
nwr(around:{reach},{lat},{lon})[tourism=hotel][name][stars];out tags center 500;
nwr(around:{reach},{lat},{lon})[tourism=hotel][name][!stars][~"^(wikidata|brand|website|contact:website)$"~"."];out tags center 150;"""


def _good(label: str) -> bool:
    """Only hotels, and only names most readers can type."""
    return (bool(world.plain(label)) and len(label) <= 60 and all(ord(c) < 0x250 or c in "’–" for c in label)
            and not re.search(r"\b(restaurant|hostel|hospital)\b", label, re.IGNORECASE))


def _stars(tags: dict) -> int | None:
    digits = "".join(c for c in tags.get("stars", "")[:1] if c.isdigit())
    return int(digits) if digits and 1 <= int(digits) <= 5 else None


def fetch_hotels(name: str) -> dict[str, list]:
    """Hotels near the centre, by our level: 1 budget, 2 mid-range, 3 luxury, 0 when no stars are known."""
    city = world.find(name)
    for reach in (7000, 20000):  # some cities, such as Dubai, are spread out
        reply = get_json(SERVER, {"data": QUERY.format(reach=reach, lat=city.lat, lon=city.lon)}, timeout=25)
        if sum("stars" in e["tags"] for e in reply["elements"]) >= 8:
            break
        time.sleep(1)
    found: dict[str, dict] = {"0": {}, "1": {}, "2": {}, "3": {}}
    for e in reply["elements"]:
        tags, at = e["tags"], e.get("center", e)
        label = tags.get("name:en") or tags["name"]
        if not _good(label):
            continue
        stars = _stars(tags)
        level = "0" if stars is None else "1" if stars < 3 else "2" if stars == 3 else "3"
        far = math.hypot(at["lat"] - city.lat, (at["lon"] - city.lon) * math.cos(math.radians(city.lat)))
        # Well-known first: five stars, then hotels with their own Wikidata entry, then the nearest.
        rank = (-(stars or 0) if level == "3" else 0, "wikidata" not in tags, "website" not in tags, far)
        found[level].setdefault(world.plain(label), (rank, {"name": label, "stars": stars}))
    return {k: [h for _, h in sorted(v.values(), key=lambda x: x[0])[:6]] for k, v in found.items()}


def hotels_of(name: str, look: bool = False) -> dict[str, list]:
    """Saved names. With look, new cities are looked up, which can take a while."""
    shipped = json.loads(SHIPPED.read_text(encoding="utf-8")) if SHIPPED.exists() else {}
    if name in shipped:
        return shipped[name]
    path = world.CACHE / "hotels" / f"{world._slug(name)}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if not look or setting("WORLD_LOOKUP", "on").lower() == "off":
        return {}
    if time.monotonic() - FAILED.get(name, -1e9) < 300:
        return {}
    try:
        found = fetch_hotels(name)
    except (ApiError, KeyError, AttributeError):
        FAILED[name] = time.monotonic()  # tried again after five minutes, so a slow service is not asked again and again
        return {}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    return found


def hotels_for(name: str, level: int, most: int = 4, look: bool = False) -> list[dict]:
    """Hotels of this level, then some without a known star rating."""
    found = hotels_of(name, look)
    return [h for h in found.get(str(level), []) + found.get("0", []) if _good(h["name"])][:most]


def airlines_between(a: str, b: str) -> list[str]:
    """Airlines listed on this link in 2014 that still fly, as far as we know."""
    data = world._file("airlines")
    return [data["names"][c] for c in data["links"].get(a, {}).get(b, "").split() if c in data["names"]]


def save_popular(names: list[str]) -> None:
    done = json.loads(SHIPPED.read_text(encoding="utf-8")) if SHIPPED.exists() else {}
    for name in names:
        for wait in (0, 15, 30, 45):
            if name in done:
                break
            time.sleep(wait)
            try:
                done[name] = fetch_hotels(name)
                print(name, {k: len(v) for k, v in done[name].items()}, [h["name"] for h in done[name]["3"][:3]], flush=True)
            except ApiError as error:
                print(name, error, flush=True)
        SHIPPED.write_text(json.dumps(done, ensure_ascii=False, indent=0), encoding="utf-8")
        time.sleep(3)
