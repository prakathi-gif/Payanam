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
    assert [q["field"] for q in asked] == ["dates", "people", "likes"]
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


def test_never_more_than_three_questions():
    assert len(questions(brief("plan me something"), TODAY)) == 3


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
