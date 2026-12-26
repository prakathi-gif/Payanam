"""City places. Unknown values stay None: we never guess hours or fees."""
import json
from datetime import date, datetime, time
from typing import Literal

from pydantic import Field

from ..config import DATA
from .models import Strict
from .world import FOLDER, saved_places

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class Place(Strict):
    id: str
    city: str
    name: str
    type: Literal["temple", "museum", "nature", "history", "shopping", "food", "boat", "landmark"]
    opening_hours: list[tuple[time, time]] | None = None
    closed_days: list[str] | None = None
    entry_fee: float | None = Field(default=None, ge=0)
    visit_minutes: int | None = Field(default=None, gt=0)
    outdoor: bool
    lat: float | None = None
    lon: float | None = None
    source_url: str | None = None
    sources: dict[str, str] = {}  # field name -> page that states it
    checked_on: date | None = None
    verified: bool = False
    note: str = ""

    def problem_at(self, start: datetime, end: datetime) -> str | None:
        """Why a visit cannot happen then, or None if nothing we know blocks it."""
        day = DAYS[start.weekday()]
        if self.closed_days and day in self.closed_days:
            return f"{self.name} is closed on {day}"
        if self.opening_hours is not None:
            fits = start.date() == end.date() and any(
                a <= start.time() and end.time() <= b for a, b in self.opening_hours)
            if not fits:
                return f"{self.name} is not open for the whole visit"
        return None


def load_places(city: str | None = None) -> dict[str, Place]:
    places = {}
    for path in sorted((DATA / "cities").glob("*.json")):
        for raw in json.loads(path.read_text(encoding="utf-8"))["places"]:
            place = Place.model_validate(raw)
            if city is None or place.city.lower() == city.lower():
                places[place.id] = place
    # Our own cities have a few sights checked by hand. These fill longer stays.
    more = json.loads((FOLDER / "home_places.json").read_text(encoding="utf-8"))["places"]
    for raw in [*more, *saved_places()]:
        if city is None or raw["city"].lower() == city.lower():
            places[raw["id"]] = Place.model_validate(raw)
    return places
