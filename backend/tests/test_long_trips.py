"""Trips of up to 90 days: planned in full, with travel days and free days shown honestly."""
from datetime import date

import pytest

from payanam.agents.planning import propose
from payanam.agents.request import fill_in, understand
from payanam.core.overview import overview
from payanam.core.places import load_places
from payanam.core.verifier import verify
from payanam.llm.provider import LLM
from payanam.pdf import trip_pdf

TODAY = date(2026, 12, 26)
RULES = LLM(provider="rules")


def plan(text):
    b = fill_in(understand(RULES, text, TODAY), TODAY)
    return b, propose(b, RULES)


@pytest.mark.parametrize("words, days", [("30 days", 30), ("3 weeks", 21), ("a month", 30), ("two weeks", 14), ("90 days", 90), ("a 10-day trip", 10)])
def test_lengths_in_words(words, days):
    assert understand(RULES, f"Chennai to Paris, {words}, 2 people", TODAY).days == days


@pytest.mark.parametrize("text", ["Chennai to Paris for 30 days, 2 people", "Chennai to Paris, Rome, London, Barcelona and Amsterdam for 90 days, 2 people"])
def test_a_long_trip_is_complete_and_checked(text):
    b, made = plan(text)
    assert made.trip and verify(made.trip, load_places()).ok
    seen = overview(made.trip)
    assert [s["city"] for s in seen["stops"]] == b.destinations
    assert b.days - 2 <= sum(s["nights"] for s in seen["stops"]) <= b.days + 1
    assert any("visa" in t for t in made.trip.tips) and trip_pdf(made.trip).startswith(b"%PDF")


def test_free_days_are_spread_and_never_filled_with_invented_sights():
    _, made = plan("Coimbatore to Madurai for 45 days")
    seen, visits = overview(made.trip), [i for i in made.trip.items if i.type == "activity"]
    assert 0 < len(visits) <= len(load_places("Madurai"))
    assert seen["free_days"] and seen["travel_days"] + seen["stay_days"] >= 45
    days = sorted(i.start.date() for i in visits)
    assert (days[-1] - days[0]).days > 10


def test_a_short_trip_gets_no_long_trip_advice():
    _, made = plan("Chennai to Paris for 5 days, 2 people")
    assert not any("long trip" in t for t in made.trip.tips)


def test_the_note_lists_every_unknown_fee_and_unconfirmed_hour():
    from payanam.core.trust import to_check
    _, made = plan("Chennai to Madurai for 3 days, 2 people")
    places, note = load_places(), to_check(made.trip, load_places(), ["Opening hours of X are unknown", "The hotel is a level lower"])
    visits = [places[i.place_id] for i in made.trip.items if i.type == "activity"]
    assert visits and set(note["fees"]) == {p.name for p in visits if p.entry_fee is None}
    assert set(note["hours"]) == {p.name for p in visits if not p.verified}
    assert note["other"] == ["The hotel is a level lower"]
