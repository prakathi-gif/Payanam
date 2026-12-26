"""Photos of places from Wikimedia Commons, always with their author and licence.

Kept apart from the place data: a photo is decoration and never affects a plan.
"""
import json
import re
import time
from html import unescape

from ..config import setting
from ..mcp_servers.http import ApiError, get_json
from . import world
from .world import FOLDER, _slug, find, is_home, places_of

SHIPPED = FOLDER / "photos.json"
FREE = re.compile(r"^(cc0|cc by|public domain|pd|fal|attribution|gfdl|no restrictions)", re.IGNORECASE)
COMMONS = "https://commons.wikimedia.org/w/api.php"


def _batches(items: list, size: int = 40):
    for i in range(0, len(items), size):
        if i:
            time.sleep(1)  # be polite: this is a free public service
        yield items[i:i + size]


def files_of(place_ids: list[str]) -> dict[str, str]:
    """Wikidata place id -> the file name of its main picture."""
    found = {}
    for batch in _batches([p for p in place_ids if p.startswith("wd-")]):
        reply = get_json("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "ids": "|".join(p[3:] for p in batch),
                                                                "props": "claims", "format": "json"}, timeout=40)
        for qid, entity in reply.get("entities", {}).items():
            for claim in entity.get("claims", {}).get("P18", [])[:1]:
                if "datavalue" in claim["mainsnak"]:
                    found[f"wd-{qid}"] = claim["mainsnak"]["datavalue"]["value"]
    return found


def describe(files: list[str]) -> dict[str, dict]:
    """File name -> links, author and licence. Files without a free licence are left out."""
    found = {}
    for batch in _batches(files):
        reply = get_json(COMMONS, {
            "action": "query", "titles": "|".join(f"File:{f}" for f in batch), "prop": "imageinfo", "iiprop": "url|extmetadata|size",
            "iiurlwidth": 960, "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl", "format": "json"}, timeout=40)
        for page in reply.get("query", {}).get("pages", {}).values():
            image = page.get("imageinfo", [None])[0]
            text = lambda key: " ".join(unescape(re.sub(r"<[^>]+>", " ", image["extmetadata"].get(key, {}).get("value", ""))).split())
            if image and FREE.match(text("LicenseShortName")) and image.get("thumburl"):
                found[page["title"].removeprefix("File:")] = {
                    "url": image["thumburl"].split("?")[0], "page": image["descriptionurl"], "by": text("Artist")[:80] or "Unknown author",
                    "license": text("LicenseShortName"), "wide": image["width"] >= image["height"] * 1.2}
    return found


def fetch(place_ids: list[str]) -> dict[str, dict]:
    files = files_of(place_ids)
    known = describe(sorted(set(files.values())))
    return {p: known[f.replace("_", " ")] for p, f in files.items() if f.replace("_", " ") in known}


def photos_of(name: str) -> dict:
    """{"cover": photo or None, "places": {place id: photo}} for a city. Empty when we have none."""
    shipped = json.loads(SHIPPED.read_text(encoding="utf-8")) if SHIPPED.exists() else {}
    city = find(name)
    if city is None:
        return {"cover": None, "places": {}}
    if city.name in shipped:
        return shipped[city.name]
    path = world.CACHE / "photos" / f"{_slug(city.name)}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if is_home(city.name) or setting("WORLD_LOOKUP", "on").lower() == "off":
        return {"cover": None, "places": {}}
    try:
        result = arrange(fetch([p["id"] for p in places_of(city.name)]), [p["id"] for p in places_of(city.name)])
    except (ApiError, KeyError):
        return {"cover": None, "places": {}}  # not saved, so it is tried again later
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def credits() -> list[dict]:
    """Everyone whose photo the app can show, city by city."""
    saved = json.loads(SHIPPED.read_text(encoding="utf-8")) if SHIPPED.exists() else {}
    for path in sorted((world.CACHE / "photos").glob("*.json")):
        saved.setdefault(path.stem.replace("-", " ").title(), json.loads(path.read_text(encoding="utf-8")))
    rows = []
    for city, entry in sorted(saved.items()):
        unique = {p["page"]: p for p in [entry["cover"], *entry["places"].values()] if p}
        if unique:
            rows.append({"city": city, "photos": [{k: p[k] for k in ("page", "by", "license")} for p in unique.values()]})
    return rows


def arrange(photos: dict[str, dict], order: list[str]) -> dict:
    """The cover is the most famous sight that has a wide photo."""
    cover = next((photos[i] for i in order if i in photos and photos[i]["wide"]), None)
    return {"cover": cover or next(iter(photos.values()), None), "places": photos}
