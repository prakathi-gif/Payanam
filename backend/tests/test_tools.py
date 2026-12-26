import json
import os
import time
from datetime import date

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
    assert names == {"flight_status", "daily_forecast", "search_transport", "find_routes", "search_hotels", "list_places"}


async def test_flight_replay():
    data = await call(flights.mcp, "flight_status", flight_number="sim 202", day="2027-01-09")
    assert (data["status"], data["delay_minutes"], data["source"]) == ("delayed", 150, "simulated")
    missing = await call(flights.mcp, "flight_status", flight_number="XX999", day="2027-01-09")
    assert missing["status"] == "unknown"


async def test_flight_input_is_checked():
    async with Client(flights.mcp) as client:
        for bad in ({"flight_number": "../../.env", "day": "2027-01-09"},
                    {"flight_number": "ZZ1", "day": "tomorrow"},
                    {"flight_number": "ZZ1", "day": "2027-01-09", "departure_iata": "../x"}):
            assert (await client.call_tool("flight_status", bad)).is_error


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
    assert {t["id"] for t in temples[:2]} == {"mdu-meenakshi", "mdu-alagar-kovil"}  # checked by hand, so first
    assert all(t["type"] == "temple" and t["city"] == "Madurai" for t in temples)
    # Rameswaram has no airport, so there must be no flights there.
    to_rmm = await call(travel_data.mcp, "search_transport", from_city="Chennai", to_city="Rameswaram",
                        day="2027-01-09", people=1)
    assert "flight" not in {r["mode"] for r in to_rmm}


DAY = date(2027, 1, 9)


def reply(status="Expected", late=0, leaves="MAA", quality=("Basic", "Live")):
    """A made-up flight in the shape of AeroDataBox's published FlightContract."""
    def end(iata, hour, minute):
        return {"airport": {"name": iata, "iata": iata}, "quality": list(quality),
                "scheduledTime": {"utc": f"2027-01-09 {hour:02}:00Z", "local": f"2027-01-09 {hour:02}:00+05:30"},
                "revisedTime": {"utc": f"2027-01-09 {hour:02}:{minute:02}Z", "local": "unused"}}
    return {"number": "ZZ 1", "status": status, "codeshareStatus": "IsOperator", "isCargo": False,
            "lastUpdatedUtc": "2027-01-09 01:00Z", "departure": end(leaves, 2, 0), "arrival": end("IXM", 4, late)}


@pytest.fixture
def live(monkeypatch, tmp_path):
    monkeypatch.setenv("MODE", "live")
    monkeypatch.setattr(flights, "CACHE", tmp_path / "flights")
    monkeypatch.setattr(flights, "USAGE", tmp_path / "usage.json")
    monkeypatch.setattr(weather, "CACHE", tmp_path / "weather")
    return tmp_path


async def test_live_flight_is_saved_counted_and_expires(monkeypatch, live):
    sent = {}

    def fake(url, params, headers):
        sent.update(url=url, headers=headers)
        return [reply(late=40)]
    monkeypatch.setattr(flights, "get_json", fake)
    result = flights.flight_status("ZZ1", DAY)
    assert (result["source"], result["status"], result["delay_minutes"]) == ("live", "delayed", 40)
    assert result["has_live_updates"] and "AeroDataBox" in result["attribution"]
    assert sent["url"].endswith("/flights/Number/ZZ1/2027-01-09")
    assert sent["headers"]["X-RapidAPI-Key"] == "test-secret-key" and "test-secret-key" not in sent["url"]
    assert sum(json.loads((live / "usage.json").read_text()).values()) == flights.UNITS_PER_CALL
    assert not any("test-secret-key" in f.read_text() for f in live.rglob("*.json"))

    monkeypatch.setenv("MODE", "replay")
    assert flights.flight_status("ZZ1", DAY)["source"] == "replay"
    saved = next((live / "flights").iterdir())
    old = time.time() - 8 * 86400
    os.utime(saved, (old, old))
    assert flights.flight_status("ZZ1", DAY)["status"] == "unknown" and not saved.exists()


@pytest.mark.parametrize("raw, expected", [
    (reply("Canceled"), "cancelled"), (reply("CanceledUncertain"), "possibly_cancelled"),
    (reply("Diverted"), "diverted"), (reply("Expected", late=5), "on_time"),
    (reply("Departed", late=15), "delayed"), (reply("Unknown"), "unknown")])
async def test_flight_statuses(raw, expected):
    assert flights.parse([raw], "ZZ1")["status"] == expected


async def test_timetable_only_flight_is_not_called_on_time():
    raw = reply(quality=("Basic",))
    del raw["arrival"]["revisedTime"], raw["departure"]["revisedTime"]
    result = flights.parse([raw], "ZZ1")
    assert (result["status"], result["delay_minutes"], result["has_live_updates"]) == ("scheduled", None, False)


async def test_several_legs_need_a_departure_airport():
    legs = [reply(), reply("Canceled", leaves="CJB")]
    with pytest.raises(ApiError, match="several legs"):
        flights.parse(legs, "ZZ1")
    assert flights.parse(legs, "ZZ1", "CJB")["status"] == "cancelled"


async def test_live_failure_falls_back_and_says_so(monkeypatch, live):
    def down(*args):
        raise ApiError("the API answered HTTP 500")
    monkeypatch.setattr(flights, "get_json", down)
    monkeypatch.setattr(weather, "get_json", down)
    flight = flights.flight_status("SIM202", DAY)
    assert flight["source"] == "simulated" and "500" in flight["fallback_reason"]
    assert "500" in weather.daily_forecast("Madurai", date(2030, 1, 1))["fallback_reason"]


async def test_missing_key_and_monthly_limit_stop_live_calls(monkeypatch, live):
    monkeypatch.setattr(flights, "MONTHLY_UNITS", 1)
    assert "limit" in flights.flight_status("SIM101", DAY)["fallback_reason"]
    monkeypatch.setenv("AERODATABOX_API_KEY", "")
    assert "not set" in flights.flight_status("SIM101", DAY)["fallback_reason"]


@pytest.mark.parametrize("raw", [None, [], {}, {"message": "x"}, [{"departure": None}], [reply("Teleported")]])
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
