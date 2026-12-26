import pytest

from payanam.core.changes import OfferError, accept, apply_disruption, apply_offers
from payanam.core.coordinator import choose, evaluate, negotiate, trade_off
from payanam.core.models import STYLES, Change, Disruption, Offer
from payanam.scenario import CANCELLED, CATALOGUE, PLACES, at, make_offers, make_trip


def run(weight=5):
    trip = make_trip(weight)
    damaged, _ = apply_disruption(trip, CANCELLED)
    return choose(trip, damaged, make_offers(), CATALOGUE, PLACES)


def test_flight_and_skipped_boat_wins():
    valid, rejected = run()
    by_id = {"+".join(c.offer_ids): c for c in valid}
    assert valid[0].offer_ids == ["T1", "I1"]
    assert (by_id["T1+I1"].cost, by_id["T1+I1"].loss.total) == (15000, 2)
    assert (by_id["T1+H1"].cost, by_id["T1+H1"].loss.total) == (15000, 3)
    assert (by_id["T2"].cost, by_id["T2"].loss.total) == (13800, 5)
    flight_only = next(c for c in rejected if c.offer_ids == ["T1"])
    assert flight_only.cost == 16500
    assert [(p.rule, p.shortfall) for p in flight_only.problems] == [("budget", 1500)]


def test_a_real_trade_off_is_put_to_the_traveller():
    asked = trade_off(make_trip(), run()[0])["choices"]
    assert [c["offer_ids"] for c in asked] == [["T1", "I1"], ["T1", "H1"]]
    assert asked[0]["gives_up"][0].startswith("skip ") and asked[1]["gives_up"] == ["move to a simpler hotel"]
    assert trade_off(make_trip(), run()[0][:1]) is None  # one option is no question


def test_travel_styles_choose_differently():
    def winner(style):
        trip = make_trip().model_copy(update={"weights": STYLES[style]})
        damaged, _ = apply_disruption(trip, CANCELLED)
        return choose(trip, damaged, make_offers(), CATALOGUE, PLACES)[0][0].offer_ids
    assert winner("family") == ["T1", "I1"]  # keeps the hotel
    assert winner("budget") == ["T1", "H1"]  # keeps the sights


def test_flight_and_cheaper_hotel_wins_when_activities_matter_more():
    valid, _ = run(weight=10)
    assert [(c.offer_ids, c.loss.total) for c in valid[:2]] == [(["T1", "H1"], 3), (["T1", "I1"], 4)]


def test_agent_numbers_are_not_trusted():
    trip = make_trip()
    damaged, _ = apply_disruption(trip, CANCELLED)
    offers = make_offers()
    offers["transport"][1].cost_delta = -99999
    offers["transport"][1].arrival_delay_hours = 0
    offers["transport"][1].activity_value_lost = 0
    valid, _ = choose(trip, damaged, offers, CATALOGUE, PLACES)
    bus = next(c for c in valid if c.offer_ids == ["T2"])
    assert (bus.cost_delta, bus.loss.arrival_delay_hours, bus.loss.activity_value_lost) == (800, 5, 0.6)


def test_same_activity_is_never_counted_twice():
    damaged, _ = apply_disruption(make_trip(), CANCELLED)
    drop_walk = Offer(agent="itinerary", offer_id="I2", description="Skip the walk",
                      changes=[Change(item_id="walk", action="drop")])
    with pytest.raises(OfferError, match="two changes to walk"):
        apply_offers(damaged, [make_offers()["transport"][1], drop_walk], CATALOGUE)


@pytest.mark.parametrize("agent, change, message", [
    ("hotel", Change(item_id="boat", action="drop"), "may not change"),
    ("transport", Change(item_id="boat", action="drop"), "may not change"),
    ("transport", Change(item_id="train", action="replace", option_id="free-jet"), "unknown option"),
    ("transport", Change(item_id="train", action="replace", option_id="cheaper-hotel"), "not a transport"),
    ("itinerary", Change(item_id="ghost", action="drop"), "unknown item"),
])
def test_bad_offers_are_refused(agent, change, message):
    damaged, _ = apply_disruption(make_trip(), CANCELLED)
    with pytest.raises(OfferError, match=message):
        apply_offers(damaged, [Offer(agent=agent, offer_id="X", description="x", changes=[change])], CATALOGUE)


def test_hotel_may_drop_only_one_level():
    trip = make_trip()
    trip.item("hotel").level = 3
    damaged, _ = apply_disruption(trip, CANCELLED)
    offers = make_offers()
    result = evaluate(trip, damaged, [offers["transport"][0], offers["hotel"][0]], CATALOGUE, PLACES)
    assert [p.rule for p in result.problems] == ["hotel_level"]


def test_second_round_gets_the_exact_shortfall():
    trip = make_trip()
    damaged, _ = apply_disruption(trip, CANCELLED)
    seen = []

    def agents(round_number, feedback):
        seen.append(feedback)
        if round_number == 1:
            return {"transport": make_offers()["transport"][:1]}
        return {"itinerary": make_offers()["itinerary"]}
    outcome = negotiate(trip, damaged, CATALOGUE, PLACES, agents)
    assert (outcome.status, outcome.rounds) == ("found", 2)
    assert outcome.valid[0].offer_ids == ["T1", "I1"]
    assert seen[0] == [] and seen[1][0].message == "1,500 over budget"


def test_stops_after_three_rounds():
    trip = make_trip()
    damaged, _ = apply_disruption(trip, CANCELLED)
    rounds = []

    def agents(round_number, feedback):
        rounds.append(round_number)
        return {"transport": make_offers()["transport"][:1]} if round_number == 1 else {}
    outcome = negotiate(trip, damaged, CATALOGUE, PLACES, agents)
    assert outcome.status == "ask_user" and rounds == [1, 2, 3]
    assert outcome.feedback[0].shortfall == 1500


def test_two_disruptions_in_a_row():
    trip = make_trip()
    damaged, _ = apply_disruption(trip, CANCELLED)
    valid, _ = choose(trip, damaged, make_offers(), CATALOGUE, PLACES)
    second = accept(trip, valid[1].trip, CANCELLED.reason)  # keep the boat tour
    assert (second.version, second.history[0].version) == (2, 1)

    storm = Disruption(kind="bad_weather", city="Madurai", start=at(9, 12), end=at(9, 20),
                       reason="Heavy rain", source="simulated")
    damaged2, hit = apply_disruption(second, storm)
    assert hit == ["boat"]
    valid2, _ = choose(second, damaged2, {"itinerary": make_offers()["itinerary"]}, CATALOGUE, PLACES)
    assert valid2[0].offer_ids == ["I1"]
    assert valid2[0].trip.item("train").service_id == "SIM-F1"
