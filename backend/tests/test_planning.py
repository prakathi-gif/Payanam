from datetime import date

import pytest
from fakes import ScriptedLLM

from payanam.agents.planning import propose, ways_out
from payanam.agents.request import fill_in, next_weekend, questions, to_brief, understand
from payanam.core.places import load_places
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


def test_never_more_than_three_questions():
    assert len(questions(brief("plan me something"), TODAY)) == 3


@pytest.mark.parametrize("text, reason", [
    ("Coimbatore to Madurai, Rameswaram and Chennai in 1 day", "3 cities in 1 day"),
    ("Chennai to Madurai, 2 days, 2 people, budget 1500", "over budget"),
    ("Chennai to Madurai for 12 days", "up to 10 days")])
def test_impossible_requests_get_choices_that_work(text, reason):
    b = fill_in(brief(text), TODAY)
    made = propose(b, RULES)
    assert made.trip is None and reason in made.problem
    choices = ways_out(b)
    assert choices
    for c in choices:
        assert propose(b.model_copy(update=c["patch"]), RULES).trip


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
