"""The public website: strangers share one server, but never each other's trips."""
import time

import pytest
from fastapi.testclient import TestClient

from payanam.api import main
from payanam.api.main import app
from payanam.llm.provider import LLM
from payanam.workflow.service import Service


@pytest.fixture
def two(tmp_path, monkeypatch):
    monkeypatch.setenv("PUBLIC", "on")
    app.state.service = Service(tmp_path, lambda: LLM(provider="rules"))
    with TestClient(app, base_url="https://test") as ann, TestClient(app, base_url="https://test") as bob:
        yield ann, bob
    del app.state.service


def settle(web, run_id):
    for _ in range(400):
        view = web.get(f"/api/runs/{run_id}").json()
        if not view["busy"]:
            return view
        time.sleep(0.02)
    raise AssertionError("the run never finished")


def saved_trip(web):
    run = web.post("/api/plans", json={"text": "Chennai to Madurai, 2 days, 2 people, 15000, temples"}).json()["id"]
    settle(web, run)
    web.post(f"/api/plans/{run}/reply", json={"just_plan": True})
    settle(web, run)
    web.post(f"/api/plans/{run}/reply", json={"action": "approve"})
    assert settle(web, run)["state"]["status"] == "saved"
    return run


def test_visitors_see_only_their_own_trips(two):
    ann, bob = two
    trip = saved_trip(ann)
    repair = ann.post(f"/api/trips/{trip}/repairs", json={"kind": "transport_cancelled", "item_id": "leg-1"}).json()["id"]
    assert settle(ann, repair)["waiting_for"]
    assert [t["id"] for t in ann.get("/api/trips").json()] == [trip]
    assert bob.get("/api/trips").json() == []
    assert bob.get("/api/waiting-repairs").json() == ann.get("/api/waiting-repairs").json() == []


def test_every_route_with_an_id_is_closed_to_others(two):
    ann, bob = two
    trip = saved_trip(ann)
    repair = ann.post(f"/api/trips/{trip}/repairs", json={"kind": "transport_cancelled", "item_id": "leg-1"}).json()["id"]
    settle(ann, repair)
    body = {"plan": "saver", "version": 1, "action": "stop", "kind": "place_closed", "item_id": "leg-1"}
    tried = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if "{" not in path:
                continue
            for run in (trip, repair):
                url = path.format(trip_id=trip, run_id=run)
                if "/plans/" in url:
                    sent = {"action": "approve"}
                else:
                    sent = body
                answer = bob.request(method.upper(), url, json=sent if method == "post" else None)
                assert answer.status_code == 404, (method, url, answer.status_code)
                tried += 1
    assert tried >= 16
    assert ann.get(f"/api/trips/{trip}").json()["trip"]["version"] == 1
    assert settle(ann, repair)["waiting_for"]  # still open for its owner


def test_the_cookie_is_private_and_made_up_ones_are_replaced(two):
    _, bob = two
    first = bob.get("/api/trips")
    cookie = first.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert "set-cookie" not in bob.get("/api/trips").headers
    bob.cookies.clear()
    bob.cookies.set("visitor", "guess")
    assert "set-cookie" in bob.get("/api/trips").headers


def test_a_full_server_says_so(two, monkeypatch):
    monkeypatch.setattr(main, "MOST_AT_ONCE", 0)
    answer = two[0].post("/api/plans", json={"text": "Chennai to Madurai"})
    assert answer.status_code == 503 and "try again" in answer.json()["detail"]


def test_at_home_there_is_no_cookie_and_all_trips_are_shown(tmp_path, monkeypatch):
    monkeypatch.setenv("PUBLIC", "off")
    app.state.service = Service(tmp_path, lambda: LLM(provider="rules"))
    with TestClient(app) as web, TestClient(app) as other:
        trip = saved_trip(web)
        answer = other.get("/api/trips")
        assert [t["id"] for t in answer.json()] == [trip] and "set-cookie" not in answer.headers
    del app.state.service
