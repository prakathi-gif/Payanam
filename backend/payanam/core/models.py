"""The data every part of Payanam shares. All times are Indian local time."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Source = Literal["live", "replay", "simulated"]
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

    # transport
    from_city: str | None = None
    mode: Literal["train", "bus", "flight"] | None = None
    service_id: str | None = None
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
        if self.end <= self.start:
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
    def active(self) -> bool:
        return self.status in ("planned", "delayed")


class FixedRules(Strict):
    budget: float = Field(gt=0)
    must_visit: list[str] = []  # place ids
    forbidden_modes: list[Literal["train", "bus", "flight"]] = []


class Weights(Strict):
    activity: float = Field(default=5, ge=0)
    hotel: float = Field(default=3, ge=0)
    arrival: float = Field(default=4, ge=0)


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


class Trip(Strict):
    request: str
    rules: FixedRules
    weights: Weights = Weights()
    items: list[Item]
    reserve: float = Field(default=0, ge=0)  # planned safety money
    people: int = Field(default=1, ge=1, le=20)
    likes: list[str] = []  # place types
    per_day: int = Field(default=3, ge=1, le=6)  # activities a day, from the pace
    version: int = 1
    disruptions: list[Disruption] = []  # kept, so later repairs respect them
    history: list[HistoryEntry] = []

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [i.id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("item ids must be unique")
        return self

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
