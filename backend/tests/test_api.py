import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from payanam.api.main import app
from payanam.evaluation import Case, kept, make_cases, run_case, single_model, summary
from payanam.llm.provider import LLM
from payanam.risk import risk
from payanam.scenario import make_trip
from payanam.telegram_bot import API, Bot
from payanam.triptide import CannotConvert, convert
from payanam.workflow.service import Service


@pytest.fixture
def web(tmp_path):
    app.state.service = Service(tmp_path, lambda: LLM(provider="rules"))
    with TestClient(app) as client:
        yield client
    del app.state.service


def settle(web, run_id):
    for _ in range(200):
        view = web.get(f"/api/runs/{run_id}").json()
        if not view["busy"]:
            return view
        time.sleep(0.02)
    raise AssertionError("the run never finished")


@pytest.fixture
def trip_id(web):
    run = web.post("/api/plans", json={"text": "Chennai to Madurai, 2 days, 2 people, 15000, temples"}).json()["id"]
    assert settle(web, run)["waiting_for"]["type"] == "questions"
    web.post(f"/api/plans/{run}/reply", json={"just_plan": True})
    settle(web, run)
    web.post(f"/api/plans/{run}/reply", json={"action": "approve"})
    assert settle(web, run)["state"]["status"] == "saved"
    return run


def test_full_flow_over_http(web, trip_id):
    run = web.post(f"/api/trips/{trip_id}/repairs", json={"kind": "transport_cancelled", "item_id": "leg-1"}).json()["id"]
    assert settle(web, run)["waiting_for"] == {"type": "approve_repair", "option": 0}
    assert [r["id"] for r in web.get("/api/waiting-repairs").json()] == [run]
    assert web.post(f"/api/repairs/{run}/reply", json={"action": "accept", "option": 3}).status_code == 409
    assert web.post(f"/api/repairs/{run}/reply", json={"action": "relax", "id": "budget"}).status_code == 409
    assert web.post(f"/api/repairs/{run}/reply", json={"action": "choose", "option": 1}).status_code == 409
    assert web.post(f"/api/repairs/{run}/reply", json={"action": "weights", "id": "pirate"}).status_code == 422
    assert web.post(f"/api/repairs/{run}/reply", json={"action": "weights", "weights": {"activity": 10, "hotel": 3, "arrival": 4}}).status_code == 200
    assert settle(web, run)["state"]["before"]["weights"]["activity"] == 10
    web.post(f"/api/repairs/{run}/reply", json={"action": "accept", "option": 0})
    assert settle(web, run)["state"]["status"] == "saved"
    assert web.get(f"/api/trips/{trip_id}").json()["trip"]["version"] == 2
    assert web.post(f"/api/repairs/{run}/reply", json={"action": "accept", "option": 0}).status_code == 409


def test_bad_requests_get_clear_answers(web, trip_id):
    assert web.get("/api/trips/nope").status_code == 404
    assert web.get("/api/runs/nope").status_code == 404
    assert web.post("/api/plans", json={"text": "x" * 1001}).status_code == 422
    url = f"/api/trips/{trip_id}/repairs"
    assert web.post(url, json={}).status_code == 422
    assert web.post(url, json={"kind": "place_closed", "item_id": "leg-1"}).status_code == 422
    assert web.post(url, json={"kind": "transport_cancelled", "item_id": "ghost"}).status_code == 422
    assert "could not tell" in web.post(url, json={"text": "hello there"}).json()["detail"]


def test_check_now_is_honest_about_sources(web, trip_id):
    result = web.post(f"/api/trips/{trip_id}/check").json()
    assert result["checked"] and all(c["source"] in ("replay", "simulated") for c in result["checked"])


def test_risk_is_repeatable_and_labelled(web, trip_id):
    first, second = (web.get(f"/api/trips/{trip_id}/risk").json() for _ in range(2))
    assert first == second and 0 < first["chance_of_trouble"] < 1 and "assumptions" in first["assumptions"]


def test_risk_finds_the_tight_connection():
    assert risk(make_trip())["weak_points"][0]["item_id"] == "walk"


# -- Telegram ------------------------------------------------------------------------
def test_telegram_buttons_and_strangers():
    sent = []

    def http(url, body=None, timeout=20):
        sent.append((url, body))
        if url == f"{API}/waiting-repairs":
            return [{"id": "abc123"}]
        if url == f"{API}/runs/abc123":
            return {"waiting_for": {"type": "approve_repair", "option": 0}, "state": {
                "event": {"reason": "Train cancelled"}, "valid": [{"cost": 9000, "cost_delta": 500, "offers": [
                    {"description": "Take the bus", "changes": [1]}]}]}}
        return {}
    bot = Bot("token", "42", http)
    bot.announce()
    bot.announce()
    messages = [b for u, b in sent if u.endswith("/sendMessage")]
    assert len(messages) == 1 and "Take the bus" in messages[0]["text"]
    button = messages[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    assert len(button) <= 64

    def press(chat, data):
        return bot.pressed({"data": data, "message": {"chat": {"id": chat}}})
    before = len(sent)
    assert "may not" in press(7, button) and "understand" in press(42, "pay:abc123:0") and len(sent) == before
    assert "Accepted" in press(42, button)
    assert sent[-1] == (f"{API}/repairs/abc123/reply", {"action": "accept", "option": 0})


# -- evaluation ------------------------------------------------------------------------
def test_cases_are_fixed_and_big_enough():
    first, second = make_cases(), make_cases()
    assert first == second and len(first) >= 20 and all(len(c.events) in (2, 3) for c in first)


def test_versions_b_and_c_run_and_are_scored():
    case = make_cases()[0]
    rows = [run_case(case, v, {"provider": "rules"}) for v in "BC"]
    assert rows[1]["passed"] and rows[1]["steps"][0]["rule_fallbacks"] > 0
    assert summary(rows)["cases"] == 2


def test_version_a_uses_one_call_and_is_verified():
    from fakes import ScriptedLLM

    from payanam.core.changes import apply_disruption
    from payanam.core.places import load_places
    case = make_cases()[0]
    damaged = apply_disruption(case.trip, case.events[0])[0]
    llm = ScriptedLLM({"changes": [{"item_id": "leg-1", "action": "drop", "option_id": None, "new_start": None}]})
    after, _ = single_model(llm, case.trip, damaged, load_places())
    assert llm.calls == 1 and after.item("leg-1").status == "dropped" and kept(case.trip, after) < 1
    broken, note = single_model(ScriptedLLM({"changes": [{"item_id": "ghost", "action": "drop", "option_id": None, "new_start": None}]}),
                                case.trip, damaged, load_places())
    assert broken is None and "ghost" in note


# An invented record in the format printed in the TripTide paper.
RECORD = {"idx": 1, "JSON": {"date": ["2026-03-01", "2026-03-02"], "people_number": 2, "budget": 900},
          "plan": [{"days": 1, "current_city": "from Aville to Btown", "point_of_interest_list":
                    "Some Inn, stay from 07:00 to 07:30, nearest transit: X, 1m away;Corner Cafe, breakfast from 08:00 to 09:00, "
                    "nearest transit: X, 1m away;Clock Museum, visit from 10:00 to 11:30, nearest transit: X, 1m away."}],
          "disruption_info": {"Disruption Category": "Attractions", "Attraction": "Clock Museum", "Reason": "Closed for repairs"}}


def test_triptide_record_is_converted_and_repaired():
    case = convert(RECORD)
    assert isinstance(case, Case) and [i.name for i in case.trip.items] == ["Corner Cafe", "Clock Museum"]
    row = run_case(case, "C", {"provider": "rules"})
    assert row["passed"]


def test_triptide_cases_we_cannot_convert_say_why():
    ride = {**RECORD, "disruption_info": {"Disruption Category": "Transport", "item": "Flight"}}
    for bad, reason in ((ride, "transport"), ({}, "no dates")):
        with pytest.raises(CannotConvert, match=reason):
            convert(bad)
