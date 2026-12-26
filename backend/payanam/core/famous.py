"""What a place is famous for, from Wikipedia (CC BY-SA 4.0), and what to eat and buy in its city.

Only shown to the traveller. It never affects a plan.
"""
import json
import re
import time

from ..config import setting
from ..mcp_servers.http import ApiError, get_json
from . import world
from .photos import _batches
from .places import load_places

SHIPPED = world.FOLDER / "famous.json"
SPECIALS = world.FOLDER / "specials.json"  # our own list of well-known things
WIKI = "https://en.wikipedia.org/w/api.php"
NOTABLE = [r"famous|best known|well[- ]known|known for|renowned|noted for|most visited|most popular|iconic|symbol of",
           r"largest|oldest|tallest|longest|biggest|only|World Heritage", r"houses|contains|collection|built|designed|founded|dedicated|commissioned"]
LONGEST = 210


def _clean(text: str) -> str:
    text = re.sub(r"[\u2000-\u200b\u202f\u00a0]", " ", text)
    while re.search(r"\([^()]*\)|\[[^\[\]]*\]", text):  # sounds, other spellings and dates
        text = re.sub(r"\s*(\([^()]*\)|\[[^\[\]]*\])", "", text)
    return re.sub(r"\s+([,.;])", r"\1", re.sub(r"\s+", " ", text)).strip()


def best_line(intro: str) -> str | None:
    """The sentence that says why people go there, or else the first one. Never rewritten, only shortened in brackets."""
    parts = re.split(r"(?<!\bSt\.)(?<!\bDr\.)(?<!\bMt\.)(?<=[a-z0-9%\"”’)][.!])\s+(?=[A-Z])", _clean(intro))
    # A sentence that starts with "This" or "He" makes no sense alone.
    good = [s for s in parts[:7] if 35 <= len(s) <= LONGEST and s.endswith(".") and "prostitut" not in s
            and not re.match(r"(This|These|That|Those|He|She|They|His|Her|However|But|Also|In addition|As a result|Although|While|After|Since then|No)\b", s)]
    for words in NOTABLE:
        for s in good:
            if re.search(rf"\b({words})\b", s):
                return s
    return good[0] if good else None


def fetch(titles: dict[str, str]) -> dict[str, dict]:
    """Place id -> {text, page}, for places with an English article."""
    found = {}
    for batch in _batches(sorted(set(titles.values())), 20):
        reply = get_json(WIKI, {"action": "query", "format": "json", "prop": "extracts|info", "inprop": "url", "exintro": 1, "explaintext": 1,
                                "exlimit": 20, "redirects": 1, "titles": "|".join(batch)}, timeout=40)["query"]
        moved = {r["from"]: r["to"] for key in ("normalized", "redirects") for r in reply.get(key, [])}
        pages = {p["title"]: p for p in reply["pages"].values()}
        for place, title in titles.items():
            if title not in batch:
                continue
            while title in moved:
                title = moved[title]
            line = best_line(pages.get(title, {}).get("extract", ""))
            if line:
                found[place] = {"text": line, "page": pages[title]["fullurl"]}
    return found


def titles_of(place_ids: list[str]) -> dict[str, str]:
    found = {}
    for batch in _batches([p for p in place_ids if p.startswith("wd-")]):
        reply = get_json("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "ids": "|".join(p[3:] for p in batch),
                                                                "props": "sitelinks", "sitefilter": "enwiki", "format": "json"}, timeout=40)
        for qid, entity in reply.get("entities", {}).items():
            if title := entity.get("sitelinks", {}).get("enwiki", {}).get("title"):
                found[f"wd-{qid}"] = title
    return found


def _read(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def famous_in(name: str) -> dict:
    """{"places": {place id: {text, page}}, "eat": [...], "buy": [...]} for a city. Empty where we know nothing."""
    city = world.find(name)
    if city is None:
        return {"places": {}, "eat": [], "buy": []}
    special = _read(SPECIALS).get(city.name, {"eat": [], "buy": []})
    ids = [p.id for p in load_places().values() if p.city == city.name]
    shipped = _read(SHIPPED)
    if shipped.get("cities") and city.name in shipped["cities"]:
        return {"places": {i: shipped["places"][i] for i in ids if i in shipped["places"]}, **special}
    path = world.CACHE / "famous" / f"{world._slug(city.name)}.json"
    if path.exists():
        return {"places": _read(path), **special}
    if setting("WORLD_LOOKUP", "on").lower() == "off" or not ids:
        return {"places": {}, **special}
    try:
        places = fetch(titles_of(ids))
    except (ApiError, KeyError, TypeError):
        return {"places": {}, **special}  # not saved, so it is tried again later
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(places, ensure_ascii=False), encoding="utf-8")
    return {"places": places, **special}


def save_popular(names: list[str], extra: dict[str, str]) -> None:
    """Save the facts for our popular cities. Extra gives the article of places without a Wikidata id."""
    ids = [p.id for p in load_places().values() if p.city in names]
    titles = titles_of(ids)
    time.sleep(1)
    places = fetch({**titles, **extra})
    SHIPPED.write_text(json.dumps({"source": "Wikipedia, CC BY-SA 4.0", "cities": sorted(names), "places": places}, ensure_ascii=False, indent=0), encoding="utf-8")
