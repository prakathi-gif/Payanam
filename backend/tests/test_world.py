"""Trips anywhere. Uses the saved cities only: the network is blocked."""
from datetime import date, datetime, timedelta

import pytest

from payanam.agents.planning import propose
from payanam.agents.request import fill_in, understand
from payanam.core import world
from payanam.core.models import Item, Trip
from payanam.core.places import load_places
from payanam.core.verifier import verify
from payanam.llm.provider import LLM
from payanam.pdf import trip_pdf
from payanam.workflow.service import Service

TODAY = date(2026, 12, 26)
RULES = LLM(provider="rules")


def plan(text):
    return propose(fill_in(understand(RULES, text, TODAY), TODAY), RULES)


@pytest.mark.parametrize("said, name", [
    ("Paris", "Paris"), ("paris, us", "Paris, United States"), ("Japan", "Tokyo"), ("USA", "New York City"), ("bangalore", "Bengaluru"),
    ("Zürich", "Zurich"), ("Kochi", "Kochi"), ("Kochi, Japan", "Kochi, Japan"), ("Goa", "Panjim"), ("singapore", "Singapore")])
def test_city_names(said, name):
    assert world.find(said).name == name
    assert world.find(name).name == name  # a saved name always means the same city


def test_direct_flights_first_and_changes_only_when_needed():
    assert world.flight_routes("Chennai", "Singapore")[0]["via"] == []
    assert all(len(r["via"]) == 1 for r in world.flight_routes("Chennai", "Paris"))
    assert all(len(r["via"]) == 2 for r in world.flight_routes("Madurai", "New York City"))
    assert "CMB" not in {r["airports"][0] for r in world.flight_routes("Rameswaram", "Rome")}  # Sri Lanka is across the sea


@pytest.mark.parametrize("text, origin, places", [
    ("Chennai to Paris for 5 days", "Chennai", ["Paris"]), ("chennai to paris and rome", "Chennai", ["Paris", "Rome"]),
    ("I want a nice trip from Madurai to New York", "Madurai", ["New York City"]), ("Plan a trip to Japan", None, ["Tokyo"]),
    ("from delhi to singapore, budget 90000", "New Delhi", ["Singapore"]), ("plan me something nice", None, [])])
def test_cities_are_read_from_plain_text(text, origin, places):
    b = understand(RULES, text, TODAY)
    assert (b.origin, b.destinations) == (origin, places)


def test_an_international_plan_is_verified_and_labelled():
    trip = plan("Chennai to Paris on 2027-01-09 for 5 days, 2 people, 300000, Eiffel Tower").trip
    assert verify(trip, load_places()).ok
    assert "Eiffel Tower" in {i.name for i in trip.items}
    out = trip.item("leg-1")
    assert out.via and out.source == "estimated" and (out.start_offset, out.end_offset) == (330, 60)
    assert "a room a night" in trip.item("hotel-1").price_note
    assert trip.ways and any("visa" in t for t in trip.tips)
    assert trip_pdf(trip)[:5] == b"%PDF-"


def test_every_city_gets_visits_and_a_bed_each_night():
    trip = plan("Chennai to Paris and Rome on 2027-01-09 for 6 days, 2 people, 300000").trip
    visits = [i for i in trip.items if i.type == "activity"]
    assert min(sum(i.city == c for i in visits) for c in ("Paris", "Rome")) >= 4
    for n in (1, 2):
        ride, hotel = trip.item(f"leg-{n}"), trip.item(f"hotel-{n}")
        assert hotel.start.date() == world.first_night(ride.end) and hotel.end.date() == trip.item(f"leg-{n + 1}").start.date()


def test_the_guessed_budget_is_enough():
    for text in ("Madurai to Singapore", "Chennai to Tokyo", "Kochi to Dubai for 3 days"):
        assert plan(text).trip, text


def test_a_city_that_cannot_be_looked_up_says_so():
    made = plan("Chennai to Reykjavik for 5 days")
    assert made.trip is None and "internet" in made.problem and not made.can_change


def test_a_cancelled_international_flight_is_repaired(tmp_path):
    service = Service(tmp_path, lambda: LLM(provider="rules"), clock=lambda: datetime(2027, 1, 1, 9))
    trip = plan("Chennai to Paris on 2027-01-09 for 5 days, 2 people, 400000").trip
    service.store.save_trip("t", trip)
    run = service.new_repair("t", "our flight to Paris is cancelled")
    assert service.view(run)["waiting_for"]["type"] == "approve_repair"
    service.reply(run, {"action": "accept", "option": 0})
    fixed = service.store.trip("t")
    with pytest.raises(ValueError, match="could not tell"):  # never guess another place
        service.new_repair("t", "the Colosseum is closed")
    assert fixed.version == 2 and verify(fixed, load_places()).ok
    assert fixed.item("leg-1").start.date() >= trip.item("leg-1").start.date()
    assert fixed.item("hotel-1").start.date() == world.first_night(fixed.item("leg-1").end)  # no night without a bed
    assert fixed.item("leg-1").service_id != trip.item("leg-1").service_id and fixed.item("leg-1").mode == "flight"


def test_the_traveller_settles_a_trade_off(tmp_path):
    service = Service(tmp_path, lambda: LLM(provider="rules"), clock=lambda: datetime(2027, 1, 1, 9))
    service.store.save_trip("t", plan("Chennai to Paris on 7 January 2027 for 5 days, 2 people, budget 161400, museums").trip)
    run = service.new_repair("t", "our flight to Paris is cancelled")
    first, second = service.view(run)["waiting_for"]["question"]["choices"]
    assert first["gives_up"] == ["move to a simpler hotel"] and "hours later" in second["gives_up"][0]
    service.reply(run, {"action": "choose", "option": second["option"]})
    waiting = service.view(run)["waiting_for"]
    assert waiting == {"type": "approve_repair", "option": second["option"]}  # asked once, not again
    service.reply(run, {"action": "accept", "option": waiting["option"]})
    fixed = service.store.trip("t")
    assert fixed.item("hotel-1").level == 2 and verify(fixed, load_places()).ok


def test_times_in_different_countries_are_compared_in_utc():
    """Tokyo to Los Angeles lands "before" it leaves on the local clocks."""
    out = next(r for r in world.rides("Tokyo", "Los Angeles", date(2027, 1, 9), 1, ["flight"]) if not r["via"])
    ride = Item(id="r", type="transport", name="x", city="Los Angeles", mode="flight",
                **{k: out[k] for k in ("from_city", "service_id", "start", "end", "cost", "source", "start_offset", "end_offset")})
    assert ride.end < ride.start and ride.starts < ride.ends
    walk = Item(id="v", type="activity", name="Walk", city="Los Angeles", place_id="p", cost=0, source="replay", depends_on=["r"],
                start=ride.end + timedelta(hours=2), end=ride.end + timedelta(hours=3), start_offset=-480, end_offset=-480)
    report = verify(Trip(request="", rules={"budget": 1e6}, items=[ride, walk]), {})
    assert {p.rule for p in report.problems} == {"unknown_place"}


def test_the_clock_is_indian_time():
    assert world.local_time(datetime(2027, 1, 1, 12), "Paris") == datetime(2027, 1, 1, 7, 30)
