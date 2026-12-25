"""Turns TripTide records into our cases.

UNVERIFIED: on 2026-12-25 the TripTide repository was not public (GitHub 404)
and the authors' review copy had expired. This follows the example records
printed in the appendix of the paper (arXiv 2510.21329). Check it against the
real files, and their licence, before trusting any score.
"""
import json
import re
from datetime import datetime, time, timedelta
from pathlib import Path

from .core.models import Disruption, FixedRules, Item, Trip
from .core.places import Place
from .core.verifier import verify

VISIT = re.compile(r"^\s*(?P<name>.+?),\s*(?P<what>stay|visit|breakfast|lunch|dinner|attend)\s+from\s+"
                   r"(?P<a>\d{1,2}:\d{2})\s+to\s+(?P<b>\d{1,2}:\d{2})")


class CannotConvert(ValueError):
    pass


def _get(record: dict, *names):
    flat = {re.sub(r"[^a-z]", "", k.lower()): v for k, v in record.items()}
    return next((flat[n] for n in names if flat.get(n) not in (None, "", "-")), None)


def convert(record: dict):
    from .evaluation import Case
    head, days = record.get("JSON") or {}, record.get("plan") or []
    info = _get(record, "disruptioninfo", "disruption") or {}
    if not head.get("date") or not days or not isinstance(info, dict):
        raise CannotConvert("the record has no dates, plan or disruption")
    category = str(_get(info, "disruptioncategory", "category") or "").lower()
    if not category.startswith(("attraction", "restaurant")):
        raise CannotConvert(f"category '{category or 'missing'}' needs rides, rooms or events that we have no options for")
    target = str(_get(info, "attraction", "restaurant", "affecteditem", "item") or "")
    if not target:
        raise CannotConvert("the disrupted place is not named")

    items, places = [], {}
    for day in days:
        number = int(day.get("days") or 0)
        if not 1 <= number <= len(head["date"]):
            raise CannotConvert("a day has no date")
        on = datetime.combine(datetime.fromisoformat(head["date"][number - 1]).date(), time(0))
        city = re.sub(r"^from .+? to ", "", str(day.get("current_city") or ""))
        for part in re.split(r";", str(day.get("point_of_interest_list") or "")):
            m = VISIT.match(part)
            if not m or m["what"] == "stay":
                continue  # nights have no price or check-in time in the record
            clock = lambda t: timedelta(hours=int(t.split(":")[0]), minutes=int(t.split(":")[1]))
            start, end = on + clock(m["a"]), on + clock(m["b"])
            if end <= start:
                raise CannotConvert("a visit ends before it starts")
            key = re.sub(r"[^a-z0-9]+", "-", f"{city} {m['name']}".lower()).strip("-")
            food = m["what"] in ("breakfast", "lunch", "dinner")
            places[key] = Place(id=key, city=city, name=m["name"], type="food" if food else "history", outdoor=False,
                                visit_minutes=max(1, int((end - start).total_seconds() // 60)))
            items.append(Item(id=f"v{len(items) + 1}", type="activity", name=m["name"], city=city, place_id=key, start=start,
                              end=end, cost=0, value=0.5 if food else 1.0, source="simulated"))
    words = set(re.findall(r"[a-z]{3,}", target.lower()))
    scores = [(len(words & set(re.findall(r"[a-z]{3,}", i.name.lower()))), i) for i in items]
    best = max(scores, key=lambda s: s[0], default=(0, None))
    if not best[0]:
        raise CannotConvert("the disrupted place is not in the plan")
    hit = best[1]
    on = datetime.combine(hit.start.date(), time(0))
    # City changes have no usable ride in the record, so a trip covers one city.
    items = [i for i in items if i.city == hit.city]
    trip = Trip(request=f"TripTide {_get(record, 'idx')}", items=items, people=head.get("people_number") or 1, per_day=6,
                rules=FixedRules(budget=head.get("budget") or 1))
    if not verify(trip, places).ok:
        raise CannotConvert("the original plan already breaks our rules")
    event = Disruption(kind="place_closed", place_id=hit.place_id, start=on, end=on + timedelta(hours=23, minutes=59),
                       reason=str(_get(info, "reason") or f"{hit.name} is closed"), source="simulated")
    return Case(id=f"triptide-{_get(record, 'idx')}", trip=trip, events=[event], places=places)


def load(folder: Path):
    cases, skipped = [], []
    for path in sorted([*folder.glob("*.json"), *folder.glob("*.jsonl")]):
        text = path.read_text(encoding="utf-8")
        records = [json.loads(x) for x in text.splitlines() if x.strip()] if path.suffix == ".jsonl" else json.loads(text)
        for n, record in enumerate(records if isinstance(records, list) else [records]):
            try:
                cases.append(convert(record))
            except (CannotConvert, ValueError, KeyError, TypeError) as error:
                skipped.append(f"{path.name} #{n}: {str(error).splitlines()[0]}")
    return cases[:50], skipped
