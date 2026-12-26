from datetime import timedelta

import pytest
from pydantic import ValidationError

from payanam.core.changes import apply_disruption, apply_offers
from payanam.core.graph import affected_items, in_cycle
from payanam.core.models import Change, Disruption, Item, Offer
from payanam.core.places import Place, load_places
from payanam.core.verifier import travel_minutes, verify
from payanam.scenario import CATALOGUE, PLACES, at, make_trip


def rules(trip, places=PLACES):
    return {p.rule for p in verify(trip, places).problems}


def test_original_trip_is_valid():
    assert verify(make_trip(), PLACES).ok


def test_graph_finds_direct_and_indirect_items():
    trip = make_trip()
    trip.item("boat").depends_on = ["hotel"]
    assert set(affected_items(trip, ["train"])) == {"hotel", "walk", "boat"}
    assert affected_items(trip, ["boat"]) == []


def test_loops_are_found():
    trip = make_trip()
    trip.item("train").depends_on = ["boat"]
    assert {"train", "boat"} <= set(in_cycle(trip))
    assert "dependency" in rules(trip)


def test_budget_shortfall_is_exact():
    trip = make_trip()
    trip.item("train").cost = 6500
    assert verify(trip, PLACES).problems[0].shortfall == 1500


def test_using_the_reserve_is_only_a_warning():
    trip = make_trip()
    trip.item("train").cost = 4000
    report = verify(trip, PLACES)
    assert report.ok and any("reserve" in w for w in report.warnings)


def test_fixed_rules():
    trip = make_trip()
    trip.rules.forbidden_modes = ["train"]
    trip.rules.must_visit = ["sim-boat"]
    trip.item("boat").status = "dropped"
    assert {"forbidden_mode", "must_visit"} <= rules(trip)


def test_overlap_travel_time_and_wrong_city():
    trip = make_trip()
    trip.item("boat").start = at(9, 11)
    assert "overlap" in rules(trip)
    trip.item("boat").start = at(9, 11, 40)
    assert "travel_time" in rules(trip)
    trip = make_trip()
    trip.item("boat").city = "Kochi"
    assert "location" in rules(trip)


def test_travel_time_uses_distance_when_known():
    trip = make_trip()
    a, b = trip.item("walk"), trip.item("boat")
    assert travel_minutes(a, b) == 30
    a.lat, a.lon, b.lat, b.lon = 9.9198, 78.1194, 10.0722, 78.2160
    assert 60 < travel_minutes(a, b) < 100


def test_opening_hours_closed_day_and_unknown_place():
    trip = make_trip()  # 9 January 2027 is a Saturday
    shut = PLACES["sim-boat"].model_copy(update={"closed_days": ["saturday"]})
    assert "opening_hours" in rules(trip, {**PLACES, "sim-boat": shut})
    early = Place(id="sim-boat", city="Madurai", name="Boat", type="boat", outdoor=True,
                  opening_hours=[("09:00", "17:00")])
    assert "opening_hours" in rules(trip, {**PLACES, "sim-boat": early})
    assert "unknown_place" in rules(trip, {"sim-walk": PLACES["sim-walk"]})


def test_late_train_breaks_the_morning_and_late_checkin():
    event = Disruption(kind="transport_delayed", item_id="train", delay_minutes=120, reason="Late", source="simulated")
    damaged, hit = apply_disruption(make_trip(), event)
    assert hit == ["train"]
    assert [(p.item_id, p.agent) for p in verify(damaged, PLACES).problems if p.rule == "overlap"] == [("walk", "itinerary")]
    event.delay_minutes = 16 * 60
    damaged, _ = apply_disruption(make_trip(), event)
    assert ("dependency", "hotel") in [(p.rule, p.agent) for p in verify(damaged, PLACES).problems]


def test_cosmetic_fix_is_rejected():
    """Rebooking the cancelled train under a new name solves nothing."""
    event = Disruption(kind="transport_cancelled", item_id="train", reason="Cancelled", source="simulated")
    damaged, _ = apply_disruption(make_trip(), event)
    same = make_trip().item("train").model_copy(update={"name": "Special express"})
    offer = Offer(agent="transport", offer_id="T9", description="New train",
                  changes=[Change(item_id="train", action="replace", option_id="same")])
    fixed = apply_offers(damaged, [offer], {"same": same})
    assert "unresolved" in rules(fixed)


@pytest.mark.parametrize("hour, ok", [(17, False), (18, True)])
def test_closed_place_needs_a_real_move(hour, ok):
    event = Disruption(kind="place_closed", place_id="sim-boat", start=at(9, 15), end=at(9, 18),
                       reason="Closed for repairs", source="simulated")
    damaged, _ = apply_disruption(make_trip(), event)
    assert damaged.item("boat").cost == 0
    move = Offer(agent="itinerary", offer_id="I", description="Later",
                 changes=[Change(item_id="boat", action="move", new_start=at(9, hour))])
    fixed = apply_offers(damaged, [move], {})
    assert ("unresolved" not in rules(fixed)) is ok
    assert fixed.item("boat").cost == 1500


def test_replacing_keeps_the_part_not_refunded():
    trip = make_trip()
    trip.item("train").refund_share = 0.5
    offer = Offer(agent="transport", offer_id="T", description="Flight",
                  changes=[Change(item_id="train", action="replace", option_id="flight")])
    assert apply_offers(trip, [offer], CATALOGUE).item("train").cost == 6500 + 1500


def test_disruption_does_not_edit_the_original():
    trip = make_trip()
    apply_disruption(trip, Disruption(kind="transport_cancelled", item_id="train", reason="x", source="simulated"))
    assert trip == make_trip()


def test_models_refuse_bad_input():
    with pytest.raises(ValidationError):
        Offer(agent="payments", offer_id="P", description="Pay")
    with pytest.raises(ValidationError):
        Offer(agent="hotel", offer_id="H", description="x", secret="y")
    with pytest.raises(ValidationError):
        Change(item_id="train", action="replace")
    good = make_trip().item("boat").model_dump()
    with pytest.raises(ValidationError):
        Item(**{**good, "end": good["start"] - timedelta(hours=1)})


def test_city_data_is_honest():
    everywhere = load_places()
    ours = {"Coimbatore", "Madurai", "Rameswaram", "Chennai", "Kochi"}
    places = {k: p for k, p in everywhere.items() if p.city in ours and not k.startswith("wd-")}
    assert {p.city for p in places.values()} == ours
    for p in everywhere.values():  # places from open data have no confirmed hours or fees
        assert (p.city in ours and not p.id.startswith("wd-")) or (p.opening_hours is p.entry_fee is None and not p.verified and "wikidata.org" in p.source_url)
    for p in places.values():
        assert not p.verified, "only a person may set this, then update this test"
        for field in ("opening_hours", "closed_days", "entry_fee"):
            if getattr(p, field) is not None:
                assert p.sources[field].startswith("https://"), f"{p.id} {field} has no source"
        if p.lat is not None:
            assert p.sources["lat_lon"].startswith("https://")
