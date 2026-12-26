"""The data every part of Payanam shares. Times are local to the city they are in."""
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Source = Literal["live", "replay", "simulated", "estimated"]
HOME_OFFSET = 330  # Indian time, in minutes ahead of UTC
AgentName = Literal["transport", "hotel", "itinerary"]
ItemType = Literal["transport", "hotel", "activity"]
Status = Literal["planned", "delayed", "cancelled", "at_risk", "dropped", "missed"]

AGENT_FOR: dict[str, AgentName] = {
    "transport": "transport", "hotel": "hotel", "activity": "itinerary",
}


class Strict(BaseModel):
    """Reject unknown fields, so a misspelt field from an LLM is an error."""
    model_config = ConfigDict(extra="forbid")


class Item(Strict):
    id: str
    type: ItemType
    name: str
    city: str  # for transport, the arrival city
    start: datetime
    end: datetime
    cost: float = Field(ge=0)  # money currently spent on this item
    price: float | None = Field(default=None, ge=0)  # full price, set from cost
    refund_share: float = Field(default=1.0, ge=0, le=1)  # refunded if we cancel
    status: Status = "planned"
    depends_on: list[str] = []
    source: Source
    start_offset: int = HOME_OFFSET  # minutes ahead of UTC where it starts
    end_offset: int = HOME_OFFSET
    price_note: str | None = None  # a price range, when the price is an estimate

    # transport
    via: list[str] = []  # cities where you change planes
    airports: list[str] = []
    from_city: str | None = None
    mode: Literal["train", "bus", "flight"] | None = None
    service_id: str | None = None
    cabin: str | None = None  # "Business class", when it is not a normal seat
    normal_cost: float | None = None  # what the normal seats would cost
    # hotel
    level: int | None = None
    latest_checkin: datetime | None = None
    # activity
    place_id: str | None = None
    value: float = Field(default=0, ge=0)  # how much the traveller cares
    outdoor: bool = False
    lat: float | None = None
    lon: float | None = None

    @model_validator(mode="after")
    def check(self):
        if self.ends <= self.starts:
            raise ValueError(f"{self.id}: end must be after start")
        if self.type == "transport" and not (self.from_city and self.mode and self.service_id):
            raise ValueError(f"{self.id}: transport needs from_city, mode and service_id")
        if self.type == "hotel" and self.level is None:
            raise ValueError(f"{self.id}: hotel needs a level")
        if self.type == "activity" and not self.place_id:
            raise ValueError(f"{self.id}: activity needs a place_id")
        if self.price is None:
            self.price = self.cost
        return self

    @property
    def starts(self) -> datetime:
        """In UTC, so times in different countries can be compared."""
        return self.start - timedelta(minutes=self.start_offset)

    @property
    def ends(self) -> datetime:
        return self.end - timedelta(minutes=self.end_offset)

    @property
    def active(self) -> bool:
        return self.status in ("planned", "delayed")


class FixedRules(Strict):
    budget: float = Field(gt=0)
    must_visit: list[str] = []  # place ids
    skip: list[str] = []  # place ids the traveller removed
    forbidden_modes: list[Literal["train", "bus", "flight"]] = []


class Weights(Strict):
    activity: float = Field(default=5, ge=0)
    hotel: float = Field(default=3, ge=0)
    arrival: float = Field(default=4, ge=0)


Style = Literal["balanced", "business", "budget", "family"]
# What hurts each traveller most. Our own assumptions, easy to change.
STYLES: dict[str, Weights] = {
    "balanced": Weights(),
    "business": Weights(activity=3, hotel=4, arrival=10),  # arriving late is worst
    "budget": Weights(activity=6, hotel=1, arrival=3),  # a simpler hotel is fine, missing sights is not
    "family": Weights(activity=4, hotel=6, arrival=6),  # a good bed and no late nights
}


class Disruption(Strict):
    kind: Literal["transport_cancelled", "transport_delayed", "place_closed", "bad_weather"]
    reason: str
    source: Source
    item_id: str | None = None  # transport disruptions
    service_id: str | None = None  # filled in by apply_disruption
    known_at: datetime | None = None  # when we learned of it: rides before then are gone
    delay_minutes: int = Field(default=0, ge=0)
    refund_share: float = Field(default=1.0, ge=0, le=1)
    place_id: str | None = None  # place_closed
    city: str | None = None  # bad_weather
    start: datetime | None = None
    end: datetime | None = None

    @model_validator(mode="after")
    def check(self):
        if self.kind.startswith("transport") and not self.item_id:
            raise ValueError("a transport disruption needs item_id")
        if self.kind == "transport_delayed" and not self.delay_minutes:
            raise ValueError("a delay needs delay_minutes")
        if self.kind == "place_closed" and not self.place_id:
            raise ValueError("a closure needs place_id")
        if self.kind == "bad_weather" and not self.city:
            raise ValueError("bad weather needs a city")
        if self.kind in ("place_closed", "bad_weather"):
            if not (self.start and self.end and self.end > self.start):
                raise ValueError("a closure or bad weather needs a start and a later end")
        return self


class HistoryEntry(Strict):
    version: int
    reason: str
    items: list[Item]


class WayThere(Strict):
    """One possible route between two cities, for the traveller to compare."""
    from_city: str
    to_city: str
    mode: Literal["flight", "train", "bus"]
    via: list[str] = []
    airports: list[str] = []
    minutes: int
    price_low: float
    price_high: float


class Trip(Strict):
    request: str
    rules: FixedRules
    weights: Weights = Weights()
    style: Style = "balanced"
    items: list[Item]
    reserve: float = Field(default=0, ge=0)  # planned safety money
    people: int = Field(default=1, ge=1, le=20)
    likes: list[str] = []  # place types
    per_day: int = Field(default=3, ge=1, le=6)  # activities a day, from the pace
    version: int = 1
    disruptions: list[Disruption] = []  # kept, so later repairs respect them
    history: list[HistoryEntry] = []
    ways: list[WayThere] = []  # what we compared for each journey
    tips: list[str] = []  # things to check before leaving
    plan: Literal["seats", "stay", "saver"] = "saver"  # which plan the traveller chose, see core/plans.py
    cabin: Literal["economy", "business"] = "economy"
    food: Literal["simple", "good"] = "simple"
    base_level: int | None = None  # the hotel level of the lowest-price plan

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [i.id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("item ids must be unique")
        return self

    def shown_start(self, item: Item) -> datetime:
        """A hotel opens in the afternoon, but the traveller may get there later."""
        rides = [i for i in self.items if i.id in item.depends_on and i.active] if item.type == "hotel" else []
        return max([item.start, *(r.end for r in rides)])

    @property
    def total(self) -> float:
        return sum(i.cost for i in self.items)

    def item(self, item_id: str) -> Item:
        for i in self.items:
            if i.id == item_id:
                return i
        raise KeyError(item_id)


class Change(Strict):
    """One edit. A replacement points at a catalogue option, so an agent can
    never invent a price, a time or a place."""
    item_id: str
    action: Literal["replace", "move", "drop", "miss"]
    option_id: str | None = None
    new_start: datetime | None = None

    @model_validator(mode="after")
    def check(self):
        if (self.action == "replace") != (self.option_id is not None):
            raise ValueError("replace, and only replace, needs option_id")
        if (self.action == "move") != (self.new_start is not None):
            raise ValueError("move, and only move, needs new_start")
        return self


class Offer(Strict):
    agent: AgentName
    offer_id: str
    description: str
    changes: list[Change] = []
    source: Source | None = None  # where its price and times come from
    # The agent's own estimates. Shown for comparison, never used to choose.
    cost_delta: float = 0
    arrival_delay_hours: float = 0
    activity_value_lost: float = 0
    hotel_levels_dropped: int = 0


class Problem(Strict):
    """A broken rule: which item, which rule, and which agent should fix it."""
    rule: str
    message: str
    item_id: str | None = None
    agent: AgentName | None = None  # None when any agent could help (budget)
    shortfall: float = 0
