"""Choosing between better seats and a better stay, with real names to look up."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from payanam.agents.disruption import make_disruption
from payanam.agents.planning import propose
from payanam.agents.request import fill_in, understand
from payanam.api.main import app
from payanam.core import names, plans
from payanam.core.names import airlines_between, hotels_for
from payanam.core.places import load_places
from payanam.core.verifier import verify
from payanam.llm.provider import LLM
from payanam.pdf import trip_pdf
from payanam.workflow.service import Service

TODAY = date(2026, 12, 26)
RULES = LLM(provider="rules")


def trip(text="Chennai to Paris for 5 days, 2 people"):
    return propose(fill_in(understand(RULES, text, TODAY), TODAY), RULES).trip


def test_the_plans_differ_only_in_seats_hotel_and_food():
    base = trip()
    found = dict(plans.options(base))
    assert list(found) == ["seats", "stay", "saver"]
    seats, stay, saver = found["seats"], found["stay"], found["saver"]
    assert saver.total == base.total
    assert {i.cabin for i in seats.items if i.type == "transport"} == {"Business class"}
    assert [i.level for i in stay.items if i.type == "hotel"] == [3] and stay.food == "good"
    for new in found.values():
        assert [(i.id, i.start, i.end) for i in new.items] == [(i.id, i.start, i.end) for i in base.items]


@pytest.mark.parametrize("plan", plans.NAMES)
def test_a_chosen_plan_passes_every_check(plan):
    new = plans.choose(trip(), plan)
    assert verify(new, load_places()).ok and new.total <= new.rules.budget
    assert trip_pdf(new).startswith(b"%PDF")


def test_going_there_and_back_between_plans_changes_nothing():
    base = plans.variant(trip(), "saver")
    again = plans.variant(plans.variant(plans.variant(base, "seats"), "stay"), "saver")
    assert again == base


def test_buses_have_no_better_seats():
    base = trip("Coimbatore to Madurai for 2 days, 2 people")
    ids = [p for p, _ in plans.options(base)]
    assert ("seats" in ids) == any(i.mode in plans.BETTER_SEAT for i in base.items if i.type == "transport")


def test_a_repair_keeps_the_better_seats(tmp_path):
    svc = Service(tmp_path, lambda: RULES)
    chosen = plans.choose(trip(), "seats")
    svc.store.save_trip("t", chosen)
    run = svc.new_repair("t", make_disruption(chosen, "transport_cancelled", "leg-1", 0))
    state = svc.view(run)["state"]
    assert svc.view(run)["waiting_for"]["type"] == "approve_repair"  # so the last safety check passed too
    ride = next(i for i in state["valid"][0]["trip"]["items"] if i["id"] == "leg-1")
    assert ride["cabin"] == "Business class" and ride["cost"] > 2 * ride["normal_cost"]


def test_names_are_real_and_unknown_ones_are_left_out():
    assert "Emirates" in airlines_between("MAA", "DXB") and airlines_between("MAA", "XXX") == []
    assert hotels_for("Paris", 3)[0]["stars"] == 5
    assert hotels_for("Lima", 2) == []  # not saved, and looking up is off in tests


def test_choosing_in_the_app(tmp_path):
    app.state.service = svc = Service(tmp_path, lambda: RULES)
    try:
        client, base = TestClient(app), trip()
        svc.store.save_trip("t", base)
        view = client.get("/api/trips/t").json()
        assert [p["id"] for p in view["plans"]] == ["seats", "stay", "saver"]
        assert client.post("/api/trips/t/plan", json={"plan": "stay", "version": 9}).status_code == 409
        assert client.post("/api/trips/t/plan", json={"plan": "stay", "version": 1}).status_code == 200
        after = client.get("/api/trips/t").json()["trip"]
        assert after["plan"] == "stay" and after["version"] == 2 and after["history"][0]["reason"] == "You chose another plan"
        run = svc.new_plan("Chennai to Paris for 5 days, 2 people", TODAY)
        svc.reply(run, {"just_plan": True})
        svc.reply(run, {"action": "approve", "plan": "seats"})
        assert svc.store.trip(svc.view(run)["trip_id"]).cabin == "business"
    finally:
        del app.state.service


def test_restaurants_and_hostels_are_not_offered_as_hotels(monkeypatch):
    rows = [{"name": n, "stars": None} for n in ("A2B Veg Restaurant", "Pickwick Hall Hostel", "Hotel Rathna Residency", "器 hotel")]
    monkeypatch.setattr(names, "hotels_of", lambda name, look=False: {"0": rows})
    assert [h["name"] for h in names.hotels_for("Madurai", 2)] == ["Hotel Rathna Residency"]


@pytest.mark.parametrize("plan", ["seats", "stay", "saver"])
@pytest.mark.parametrize("text", ["Chennai to Madurai for 3 days, 2 adults and 1 child, temples, budget 12,000",
                                  "Chennai to Madurai for 2 days, 2 people", "Chennai to Paris for 5 days, 2 people"])
def test_every_new_fix_leaves_you_a_bed_and_is_really_new(tmp_path, text, plan):
    svc = Service(tmp_path, lambda: RULES)
    svc.store.save_trip("t", plans.choose(trip(text), plan))
    run = svc.new_repair("t", make_disruption(svc.store.trip("t"), "transport_cancelled", "leg-1", 0))
    refused = []
    while svc.view(run)["waiting_for"]["type"] == "approve_repair":
        state = svc.view(run)["state"]
        option = state["valid"][state["shown"]]
        items = {i["id"]: i for i in option["trip"]["items"]}
        for hotel in (i for i in items.values() if i["type"] == "hotel" and i["status"] == "dropped"):
            assert items[hotel["depends_on"][0]]["end"][:10] >= hotel["end"][:10]
        ids = {o["offer_id"] for o in option["offers"] if o["changes"]}
        for old, cost, loss in refused:
            assert not (old <= ids and cost <= option["cost"] and loss <= option["loss"]["total"])
        refused.append((ids, option["cost"], option["loss"]["total"]))
        svc.reply(run, {"action": "reject"})
    assert refused


def test_flights_use_city_names_and_not_airport_codes():
    flight = plans.look_up(trip())["flights"][0]
    assert [flight["links"][0]["from"], flight["links"][-1]["to"]] == ["Chennai", "Paris"]
    assert all(link["airlines"] and len(link["from"]) > 3 for link in flight["links"])
