import json

import pytest
from mcp import Client

from payanam.core.models import Item
from payanam.mcp_servers import flights, travel_data, weather
from payanam.mcp_servers.http import ApiError

pytestmark = pytest.mark.anyio


async def call(server, tool, **args):
    async with Client(server, raise_exceptions=True) as client:
        result = await client.call_tool(tool, args)
        assert not result.is_error, result.content
        data = result.structured_content
        return data["result"] if set(data) == {"result"} else data


async def test_no_tool_can_pay_book_or_send():
    names = set()
    for server in (flights.mcp, weather.mcp, travel_data.mcp):
        async with Client(server) as client:
            names |= {t.name for t in (await client.list_tools()).tools}
    assert names == {"flight_status", "daily_forecast", "search_transport", "search_hotels", "list_places"}


async def test_flight_replay():
    data = await call(flights.mcp, "flight_status", flight_iata="sim202")
    assert (data["status"], data["delay_minutes"], data["source"]) == ("delayed", 150, "simulated")
    assert (await call(flights.mcp, "flight_status", flight_iata="XX999"))["status"] == "unknown"


async def test_flight_code_is_checked():
    async with Client(flights.mcp) as client:
        assert (await client.call_tool("flight_status", {"flight_iata": "../../.env"})).is_error


async def test_weather_replay_is_labelled():
    day = json.loads((weather.REPLAY / "madurai.json").read_text())["raw"]["daily"]["time"][3]
    data = await call(weather.mcp, "daily_forecast", city="Madurai", day=day)
    assert data["available"] and data["source"] == "replay" and data["recorded_at"]
    assert "Open-Meteo" in data["attribution"]
    missing = await call(weather.mcp, "daily_forecast", city="Madurai", day="2030-01-01")
    assert missing["available"] is False


async def test_travel_data():
    rides = await call(travel_data.mcp, "search_transport", from_city="Coimbatore", to_city="Madurai",
                       day="2027-01-09", people=2)
    assert {r["mode"] for r in rides} == {"train", "bus"}
    assert all(r["source"] == "simulated" and r["service_id"].startswith("SIM-") for r in rides)
    assert rides[0]["cost"] == 500
    Item(id="x", type="transport", name="x", city=rides[0]["to_city"],
         **{k: rides[0][k] for k in ("from_city", "mode", "service_id", "start", "end", "cost", "source")})
    hotels = await call(travel_data.mcp, "search_hotels", city="Madurai", checkin="2027-01-09", nights=2, level=2)
    assert [(h["cost"], h["source"]) for h in hotels] == [(4400, "simulated")]
    temples = await call(travel_data.mcp, "list_places", city="Madurai", type="temple")
    assert {t["id"] for t in temples} == {"mdu-meenakshi", "mdu-alagar-kovil"}
    # Rameswaram has no airport, so there must be no flights there.
    to_rmm = await call(travel_data.mcp, "search_transport", from_city="Chennai", to_city="Rameswaram",
                        day="2027-01-09", people=1)
    assert "flight" not in {r["mode"] for r in to_rmm}


# A made-up reply in the shape we expect. The real shape is still unverified.
RAW = {"data": [{"flight_status": "active", "flight": {"iata": "ZZ1"},
                 "departure": {"iata": "MAA", "delay": 5}, "arrival": {"iata": "IXM", "delay": 40}}]}


async def test_live_flight_is_saved_and_counted(monkeypatch, tmp_path):
    monkeypatch.setenv("MODE", "live")
    monkeypatch.setattr(flights, "REPLAY", tmp_path / "replay")
    monkeypatch.setattr(flights, "USAGE", tmp_path / "usage.json")
    monkeypatch.setattr(flights, "get_json", lambda url, params: RAW)
    live = flights.flight_status("ZZ1")
    assert (live["source"], live["delay_minutes"]) == ("live", 40)
    assert sum(json.loads((tmp_path / "usage.json").read_text()).values()) == 1
    monkeypatch.setenv("MODE", "replay")
    assert flights.flight_status("ZZ1")["source"] == "replay"
    assert not any("test-secret-key" in f.read_text() for f in tmp_path.rglob("*.json"))


async def test_live_failure_falls_back_and_says_so(monkeypatch, tmp_path):
    monkeypatch.setenv("MODE", "live")
    monkeypatch.setattr(flights, "USAGE", tmp_path / "usage.json")
    monkeypatch.setattr(weather, "CACHE", tmp_path / "weather")

    def down(url, params):
        raise ApiError("the API answered HTTP 500")
    monkeypatch.setattr(flights, "get_json", down)
    monkeypatch.setattr(weather, "get_json", down)
    flight = flights.flight_status("SIM202")
    assert flight["source"] == "simulated" and "500" in flight["fallback_reason"]
    assert "500" in weather.daily_forecast("Madurai", weather.date(2030, 1, 1))["fallback_reason"]


async def test_monthly_limit_stops_live_calls(monkeypatch, tmp_path):
    monkeypatch.setenv("MODE", "live")
    monkeypatch.setattr(flights, "USAGE", tmp_path / "usage.json")
    monkeypatch.setattr(flights, "MONTHLY_LIMIT", 0)
    assert "limit" in flights.flight_status("SIM101")["fallback_reason"]


@pytest.mark.parametrize("raw", [{}, {"error": {"code": "x"}}, {"data": []}, {"data": [{"flight": None}]}])
async def test_unexpected_flight_reply_is_refused(raw):
    with pytest.raises(ApiError):
        flights.parse(raw, "ZZ1")


async def test_weather_is_fetched_once_an_hour(monkeypatch, tmp_path):
    raw = json.loads((weather.REPLAY / "madurai.json").read_text())["raw"]
    calls = []
    monkeypatch.setenv("MODE", "live")
    monkeypatch.setattr(weather, "CACHE", tmp_path)
    monkeypatch.setattr(weather, "get_json", lambda url, params: calls.append(1) or raw)
    day = weather.date.fromisoformat(raw["daily"]["time"][0])
    first, second = (weather.daily_forecast("Madurai", day) for _ in range(2))
    # Two calls only if the clock crossed an hour between them.
    assert first["source"] == second["source"] == "live" and len(calls) == len(list(tmp_path.iterdir()))
