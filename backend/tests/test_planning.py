from datetime import date

import pytest
from fakes import ScriptedLLM

from payanam.agents.planning import propose, ways_out
from payanam.agents.request import fill_in, next_weekend, questions, to_brief, understand
from payanam.core.models import STYLES
from payanam.core.places import load_places
from payanam.core.trust import trust
from payanam.core.verifier import verify
from payanam.llm.provider import LLM

TODAY = date(2026, 12, 25)
RULES = LLM(provider="rules")


def brief(text):
    return understand(RULES, text, TODAY)


def test_main_example_becomes_a_verified_plan():
    b = brief("Coimbatore to Madurai with a budget of 15,000")
    assert (b.origin, b.destinations, b.budget) == ("Coimbatore", ["Madurai"], 15000)
    asked = questions(b, TODAY)
    assert [q["field"] for q in asked] == ["dates", "people", "travel", "likes"]
    full = fill_in(b, TODAY)
    assert (full.days, full.people, full.start_date) == (2, 2, next_weekend(TODAY))
    assert {"days", "people", "start_date", "likes", "hotel_level", "pace", "budget_scope"} <= set(full.assumptions)
    trip = propose(full, RULES).trip
    assert verify(trip, load_places()).ok and trip.total <= 15000
    assert {i.start.date() for i in trip.items if i.type == "activity"} == {date(2026, 12, 26), date(2026, 12, 27)}


def test_never_asks_what_was_already_said():
    b = brief("Chennai to Madurai on 2027-01-09 for 2 days, 3 people, temples, budget 20000")
    assert questions(b, TODAY) == []
    assert not {"days", "people", "start_date", "likes", "budget"} & set(fill_in(b, TODAY).assumptions)


@pytest.mark.parametrize("said, day", [
    ("on 7 January", date(2027, 1, 7)), ("on Jan 7th", date(2027, 1, 7)), ("from 7th jan 2027", date(2027, 1, 7)),
    ("7/1/2027", date(2027, 1, 7)), ("2027-01-07", date(2027, 1, 7)), ("on 31 December", date(2026, 12, 31)), ("on 45 January", None)])
def test_typed_dates_are_understood(said, day):
    b = brief(f"Chennai to Paris {said} for 5 days, 2 people")
    assert (b.start_date, b.days, b.people, b.budget, b.destinations) == (day, 5, 2, None, ["Paris"])


def test_we_never_leave_before_the_day_the_traveller_chose():
    for where in ("Paris", "Madurai"):
        b = fill_in(brief(f"Chennai to {where} on 7 January for 5 days, 2 people"), TODAY)
        assert propose(b, RULES).trip.item("leg-1").start.date() == date(2027, 1, 7)


def test_never_more_than_five_questions():
    assert [q["field"] for q in questions(brief("plan me something"), TODAY)] == ["destinations", "dates", "people", "travel", "budget"]


@pytest.mark.parametrize("said, allowed", [
    ("by train", {"train"}), ("I want to travel through bus", {"bus"}), ("only train", {"train"}), ("by train or bus", {"train", "bus"}),
    ("I don't want to travel by bus and flight", {"train"}), ("not by flight", {"train", "bus"}), ("no buses, train please", {"train"}),
    ("no flight", {"train", "bus"}), ("by road", {"bus"}), ("by air", {"flight"}), ("temples", {"train", "bus", "flight"}),
    ("see the railway museum near the bus stand", {"train", "bus", "flight"})])
def test_everyday_words_for_transport_are_followed(said, allowed):
    b = brief(f"Chennai to Madurai 3 days, {said}")
    assert {"train", "bus", "flight"} - set(b.forbidden_modes) == allowed
    trip = propose(fill_in(b, TODAY), RULES).trip
    assert {i.mode for i in trip.items if i.type == "transport"} <= allowed


def test_a_model_that_misses_the_train_is_corrected():
    said = {"origin": "Chennai", "destinations": ["Madurai"], "start_date": None, "days": 3, "people": 2, "children": None, "elderly": None,
            "accessibility": None, "budget": None, "likes": [], "must_visit": [], "avoid": [], "forbidden_modes": [], "hotel_level": None,
            "pace": None, "food": None}
    assert understand(ScriptedLLM(said), "Chennai to Madurai by train, 3 days", TODAY).forbidden_modes == ["bus", "flight"]


def test_trains_only_between_cities_with_a_station():
    from payanam.core import world
    assert world.rail("Chennai", "Mumbai") and world.rail("Chennai", "Munnar") is None and world.rail("Chennai", "Paris") is None
    trip = propose(fill_in(brief("Chennai to Mumbai 4 days by train, 2 people"), TODAY), RULES).trip
    rides = [i for i in trip.items if i.type == "transport"]
    assert {(i.mode, i.source) for i in rides} == {("train", "estimated")} and any("IRCTC" in t for t in trip.tips)


@pytest.mark.parametrize("text, reason", [("Chennai to Paris by train, 5 days", "no way to go from Chennai to Paris by train"),
                                          ("Chennai to Paris by train, 5 days, 2 people, budget 20000", "by train")])
def test_impossible_transport_gets_one_click_that_works(text, reason):
    b = fill_in(brief(text), TODAY)
    made = propose(b, RULES)
    assert made.trip is None and reason in made.problem
    first = ways_out(b, made.budget_gap)[0]
    assert first["label"].startswith("Go by flight instead")
    from payanam.workflow.plan_graph import patched
    assert propose(fill_in(patched(b, first["patch"], TODAY), TODAY), RULES).trip


def test_a_small_budget_is_offered_the_cheaper_train():
    b = fill_in(brief("Chennai to Mumbai 4 days, 2 people, budget 15000"), TODAY)
    made = propose(b, RULES)
    offers = {c["label"]: c["patch"] for c in ways_out(b, made.budget_gap)}
    train = next(p for name, p in offers.items() if name.startswith("Go by train"))
    assert train.get("budget", b.budget) < b.budget + made.budget_gap
    assert propose(b.model_copy(update=train), RULES).trip.total <= train.get("budget", b.budget)


def test_a_repair_keeps_the_wish_for_a_train(tmp_path):
    from payanam.workflow.service import Service
    svc = Service(tmp_path, lambda: RULES)
    run = svc.new_plan("Chennai to Mumbai by train for 5 days, 2 people", TODAY)
    svc.reply(run, {"just_plan": True})
    svc.reply(run, {"action": "approve"})
    from payanam.agents.disruption import make_disruption
    fix = svc.new_repair(run, make_disruption(svc.store.trip(run), "transport_cancelled", "leg-1"))
    assert svc.view(fix)["waiting_for"]["type"] == "approve_repair"
    svc.reply(fix, {"action": "accept", "option": 0})
    assert {i.mode for i in svc.store.trip(run).items if i.type == "transport" and i.active} == {"train"}


def test_our_own_budget_guess_follows_the_choice_but_a_typed_one_stays():
    from payanam.workflow.plan_graph import patched
    guess = fill_in(brief("Chennai to Mumbai 4 days, 2 people, by train"), TODAY)
    fly = fill_in(patched(guess, {"travel_by": ["flight"]}, TODAY), TODAY)
    assert fly.budget > guess.budget and propose(fly, RULES).trip
    typed = fill_in(brief("Chennai to Mumbai 4 days, 2 people, by train, budget 30000"), TODAY)
    assert patched(typed, {"travel_by": []}, TODAY).budget == 30000
    with pytest.raises(ValueError):
        patched(typed, {"travel_by": ["boat"]}, TODAY)


@pytest.mark.parametrize("text, reason", [
    ("Coimbatore to Madurai, Rameswaram and Chennai in 1 day", "3 cities in 1 day"),
    ("Chennai to Madurai, 2 days, 2 people, budget 1500", "too small"),
    ("Chennai to Madurai for 120 days", "up to 90 days")])
def test_impossible_requests_get_choices_that_work(text, reason):
    b = fill_in(brief(text), TODAY)
    made = propose(b, RULES)
    assert made.trip is None and reason in made.problem
    choices = ways_out(b)
    assert choices
    for c in choices:
        assert propose(b.model_copy(update=c["patch"]), RULES).trip


@pytest.mark.parametrize("text", ["Chennai to Madurai, 2 days, 2 people, budget 1500", "Chennai to Paris for 5 days, 2 people, budget 100000"])
def test_the_budget_gap_is_exact(text):
    b = fill_in(brief(text), TODAY)
    gap = propose(b, RULES).budget_gap
    assert propose(b.model_copy(update={"budget": b.budget + gap}), RULES).trip
    assert propose(b.model_copy(update={"budget": b.budget + gap - 1}), RULES).trip is None
    assert ways_out(b, gap)[0]["patch"]["budget"] - b.budget - gap < 100


@pytest.mark.parametrize("said, style", [("", "balanced"), ("business trip", "business"), ("backpacking", "budget"), ("with 2 kids", "family")])
def test_travel_style_comes_from_the_request(said, style):
    b = fill_in(brief(f"Chennai to Madurai, 2 days, 3 people, budget 20000, {said}"), TODAY)
    trip = propose(b, RULES).trip
    assert (trip.style, trip.weights) == (style, STYLES[style])
    assert ("style" in b.assumptions) == (style == "balanced")


def test_trust_reports_facts_only():
    trip = propose(fill_in(brief("Chennai to Paris for 5 days, 2 people"), TODAY), RULES).trip
    found = trust(trip, load_places())
    assert found["live_share"] == 0
    assert [(r["part"], r["label"]) for r in found["rows"]] == [("Travel", "Estimated"), ("Hotels", "Estimated"), ("Places", "Real places")]


def test_fixed_rules_reach_the_plan():
    b = fill_in(brief("Chennai to Madurai 2 days, no trains, no flights, 2 people, 20000, Gandhi Memorial Museum"), TODAY)
    trip = propose(b, RULES).trip
    assert {i.mode for i in trip.items if i.type == "transport"} == {"bus"}
    assert "mdu-gandhi-museum" in {i.place_id for i in trip.items}


def test_model_output_is_checked_against_our_data():
    made_up = {"origin": "Zorblax", "destinations": ["Madurai", "Qwertyville"], "start_date": "2020-01-01", "days": -4, "people": 900,
               "children": None, "elderly": None, "accessibility": None, "budget": -5, "likes": [], "must_visit": ["Moon Temple"],
               "avoid": [], "forbidden_modes": [], "hotel_level": None, "pace": None, "food": None}
    b = understand(ScriptedLLM(made_up), "Madurai please", TODAY)
    assert (b.origin, b.destinations, b.start_date, b.days, b.people, b.budget, b.must_visit) == \
        (None, ["Madurai"], None, None, None, None, [])
    assert any("Qwertyville" in n for n in b.notes) and any("Moon" in n for n in b.notes)


def test_long_or_empty_requests_are_refused():
    for text in ("", "x" * 1001):
        with pytest.raises(ValueError):
            brief(text)


def test_kochi_plans_work():
    trip = propose(fill_in(brief("Coimbatore to Kochi, 2 days, 2 people, 15000"), TODAY), RULES).trip
    assert verify(trip, load_places()).ok


def test_no_ride_leaves_today():
    """A trip that starts tomorrow must not use a train that may have left."""
    trip = propose(fill_in(brief("Chennai to Madurai 2 days 2 people 15000 on 2026-12-26"), TODAY), RULES).trip
    assert min(i.start for i in trip.items).date() > TODAY


def test_a_removed_place_stays_out_and_can_come_back():
    from payanam.workflow.plan_graph import patched
    b = fill_in(brief("Coimbatore to Madurai for 3 days, 2 people, budget 20000"), TODAY)
    first = next(i.place_id for i in propose(b, RULES).trip.items if i.type == "activity")
    without = patched(b.model_copy(update={"must_visit": [first]}), {"skip": [first]}, TODAY)
    assert without.must_visit == []  # the newest wish wins
    trip = propose(without, RULES).trip
    assert first not in {i.place_id for i in trip.items} and trip.rules.skip == [first]
    back = patched(without, {"must_visit": [first]}, TODAY)
    assert back.skip == [] and first in {i.place_id for i in propose(back, RULES).trip.items}
    with pytest.raises(ValueError):
        patched(b, {"skip": ["no-such-place"]}, TODAY)


def test_removing_every_place_is_explained():
    b = fill_in(brief("Coimbatore to Madurai for 2 days, 2 people"), TODAY)
    everything = [p.id for p in load_places("Madurai").values()]
    made = propose(b.model_copy(update={"skip": everything}), RULES)
    assert made.trip is None and "removed every place" in made.problem
    assert "Put back the places you removed" in [c["label"] for c in ways_out(b.model_copy(update={"skip": everything}))]


def test_a_repair_never_brings_back_a_removed_place(tmp_path):
    from payanam.agents.disruption import make_disruption
    from payanam.workflow.service import Service
    svc = Service(tmp_path, lambda: RULES)
    run = svc.new_plan("Coimbatore to Madurai for 3 days, 2 people, budget 20000", TODAY)
    svc.reply(run, {"just_plan": True})
    first = next(i["place_id"] for i in svc.view(run)["state"]["trip"]["items"] if i["type"] == "activity")
    svc.reply(run, {"patch": {"skip": [first]}})
    svc.reply(run, {"action": "approve"})
    visit = next(i for i in svc.store.trip(run).items if i.type == "activity")
    fix = svc.new_repair(run, make_disruption(svc.store.trip(run), "place_closed", visit.id))
    found = svc.view(fix)["state"]["valid"]
    assert found
    for option in found:
        assert first not in {i["place_id"] for i in option["trip"]["items"]}


def test_leaving_out_a_city_drops_its_must_visit_places():
    from payanam.workflow.plan_graph import patched
    b = fill_in(brief("Coimbatore to Madurai and Rameswaram for 4 days, 2 people"), TODAY)
    place = next(iter(load_places("Rameswaram")))
    b = patched(b, {"must_visit": [place]}, TODAY)
    assert patched(b, {"destinations": ["Madurai"]}, TODAY).must_visit == []


@pytest.mark.parametrize("said, who", [
    ("2 adults and 2 kids", (4, 2, 0)), ("2 adults, 1 child, 2 elders", (5, 1, 2)), ("4 people, 1 child", (4, 1, 0)),
    ("family of 4 with 2 children", (4, 2, 0)), ("2 people", (2, 0, 0)), ("1 adult", (1, 0, 0))])
def test_children_and_elders_are_counted(said, who):
    b = brief(f"Chennai to Madurai for 2 days, {said}")
    assert (b.people, b.children, b.elderly) == who


def test_only_children_named_means_two_adults_come_too():
    b = brief("Chennai to Madurai with 2 kids")
    assert b.people is None and fill_in(b, TODAY).people == 4


def test_our_guess_of_the_style_follows_the_travellers():
    from payanam.workflow.plan_graph import patched
    b = fill_in(brief("Chennai to Madurai for 2 days, 2 people"), TODAY)
    assert b.style == "balanced"
    assert fill_in(patched(b, {"people": 3, "children": 1}, TODAY), TODAY).style == "family"


@pytest.mark.parametrize("trip", ["Coimbatore to Madurai for 8 days", "Madurai to Chennai for 8 days", "Chennai to Kochi for 10 days",
                                  "Chennai to Coimbatore for 7 days", "Chennai to Rameswaram for 5 days"])
def test_a_week_in_a_home_city_has_no_empty_days(trip):
    from payanam.core.overview import overview
    made = propose(fill_in(brief(f"{trip}, 2 people"), TODAY), RULES).trip
    assert verify(made, load_places()).ok and overview(made)["free_days"] == []
    names = [i.place_id for i in made.items if i.type == "activity"]
    assert len(names) == len(set(names))


def test_a_short_trip_keeps_the_famous_sights():
    trip = propose(fill_in(brief("Chennai to Madurai for 2 days, 2 people, temples"), TODAY), RULES).trip
    assert {"Meenakshi Amman Temple", "Gandhi Memorial Museum"} <= {i.name for i in trip.items}


def test_a_repair_keeps_the_famous_sight_when_the_day_is_full(tmp_path):
    from datetime import datetime

    from payanam.agents.disruption import make_disruption
    from payanam.workflow.service import Service
    svc = Service(tmp_path, lambda: RULES, clock=lambda: datetime(2026, 12, 25, 22))
    run = svc.new_plan("Chennai to Madurai 2 days 2 people budget 15000 temples", TODAY)
    svc.reply(run, {"just_plan": True})
    svc.reply(run, {"action": "approve"})
    fix = svc.new_repair(run, make_disruption(svc.store.trip(run), "transport_cancelled", "leg-1"))
    svc.reply(fix, {"action": "accept"})
    trip = svc.store.trip(run)
    assert "Meenakshi Amman Temple" in {i.name for i in trip.items if i.active}
    assert verify(trip, load_places()).ok
