"""MCP server: flight status from AeroDataBox, or replay.

API format: https://doc.aerodatabox.com/ (OpenAPI spec read on 2026-12-25).
Free plan: 400 units a month and 1 request a second. Its terms (article 5.5)
let us keep replies for 7 days at most, so live results go to data/cache, which
is never committed. The permanent replay files are hand-written.
"""
import json
import re
import time
from datetime import date, datetime
from typing import Any

from mcp.server import MCPServer

from ..config import DATA, mode, setting
from .http import ApiError, get_json

HOST = "aerodatabox.p.rapidapi.com"
ATTRIBUTION = "Flight data by AeroDataBox (https://aerodatabox.com/)"  # required on the free plan
MONTHLY_UNITS = 400
UNITS_PER_CALL = 2  # from the API.Market tutorial, check it on the RapidAPI dashboard
KEEP_DAYS = 7
LATE_MINUTES = 15  # our own threshold for calling a flight delayed

REPLAY = DATA / "replay" / "flights"
CACHE = DATA / "cache" / "flights"
USAGE = DATA / "cache" / "aerodatabox_usage.json"

STATUSES = {"Unknown", "Expected", "EnRoute", "CheckIn", "Boarding", "GateClosed", "Departed",
            "Delayed", "Approaching", "Arrived", "Canceled", "Diverted", "CanceledUncertain"}

mcp = MCPServer("flights")


@mcp.tool()
def flight_status(flight_number: str, day: date, departure_iata: str | None = None) -> dict[str, Any]:
    """Status of one flight on its local departure day, for example 6E123. Give
    departure_iata if the number has several legs. Live calls use scarce monthly
    quota, so call this only when the user presses "Check now"."""
    code = re.sub(r"\s", "", flight_number).upper()
    if not re.fullmatch(r"[A-Z0-9]{3,8}", code):
        raise ValueError("flight_number must be 3 to 8 letters and digits")
    if departure_iata is not None:
        departure_iata = departure_iata.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", departure_iata):
            raise ValueError("departure_iata must be 3 letters")
    _delete_expired()
    if mode() == "replay":
        return _replay(code, day, departure_iata)
    try:
        return _live(code, day, departure_iata)
    except ApiError as error:
        return {**_replay(code, day, departure_iata), "fallback_reason": str(error)}


def _cache_file(code: str, day: date, departure_iata: str | None):
    return CACHE / f"{code}_{day}_{departure_iata or 'any'}.json"


def _replay(code: str, day: date, departure_iata: str | None) -> dict:
    for path in (_cache_file(code, day, departure_iata), REPLAY / f"{code}.json"):
        if path.exists():
            return {**json.loads(path.read_text(encoding="utf-8")), "day": day.isoformat()}
    return {"flight_number": code, "day": day.isoformat(), "status": "unknown", "source": "replay",
            "note": "No saved response for this flight"}


def _delete_expired() -> None:
    for path in CACHE.glob("*.json"):
        if time.time() - path.stat().st_mtime > KEEP_DAYS * 86400:
            path.unlink()


def _count_call() -> None:
    month = datetime.now().strftime("%Y-%m")
    used = json.loads(USAGE.read_text()) if USAGE.exists() else {}
    units = used.get(month, 0) + UNITS_PER_CALL
    if units > MONTHLY_UNITS:
        raise ApiError("the monthly AeroDataBox limit is used up")
    USAGE.parent.mkdir(parents=True, exist_ok=True)
    USAGE.write_text(json.dumps({month: units}))


def _live(code: str, day: date, departure_iata: str | None) -> dict:
    key = setting("AERODATABOX_API_KEY")
    if not key:
        raise ApiError("AERODATABOX_API_KEY is not set")
    _count_call()
    raw = get_json(f"https://{HOST}/flights/Number/{code}/{day}", {"dateLocalRole": "Departure"},
                   {"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST})
    result = {**parse(raw, code, departure_iata), "day": day.isoformat()}
    CACHE.mkdir(parents=True, exist_ok=True)
    _cache_file(code, day, departure_iata).write_text(json.dumps(
        {**result, "source": "replay", "recorded_at": datetime.now().isoformat(timespec="seconds")},
        indent=2), encoding="utf-8")
    return result


def parse(raw: Any, code: str, departure_iata: str | None = None) -> dict:
    """Pull out what we need, or raise if the reply is not what we expect."""
    if raw is None or raw == []:
        raise ApiError(f"no record for flight {code} on this day")
    try:
        legs = [f for f in raw if departure_iata in (None, f["departure"]["airport"].get("iata"))]
        if not legs:
            raise ApiError(f"flight {code} does not leave from {departure_iata} on this day")
        if len(legs) > 1:
            raise ApiError(f"flight {code} has several legs on this day, so departure_iata is needed")
        flight = legs[0]
        api_status = flight["status"]
        if api_status not in STATUSES:
            raise ApiError("the flight has a status we do not know")
        delay = _delay_minutes(flight["arrival"])
        if delay is None:
            delay = _delay_minutes(flight["departure"])
        return {
            "flight_number": code, "status": _status(api_status, delay), "api_status": api_status,
            "departure_iata": flight["departure"]["airport"].get("iata"),
            "arrival_iata": flight["arrival"]["airport"].get("iata"),
            "delay_minutes": delay,  # None means the API gave no updated time
            # Many Indian flights have only a timetable entry, not live updates.
            "has_live_updates": any("Live" in flight[end]["quality"] for end in ("departure", "arrival")),
            "source": "live", "attribution": ATTRIBUTION}
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ApiError("the flight record has an unexpected format") from None


def _delay_minutes(movement: dict) -> int | None:
    planned, revised = movement.get("scheduledTime"), movement.get("revisedTime")
    if not planned or not revised:
        return None
    gap = datetime.fromisoformat(revised["utc"]) - datetime.fromisoformat(planned["utc"])
    return max(0, round(gap.total_seconds() / 60))


def _status(api_status: str, delay: int | None) -> str:
    if api_status == "Canceled":
        return "cancelled"
    if api_status == "CanceledUncertain":
        return "possibly_cancelled"  # ask the user, never repair on a guess
    if api_status == "Diverted":
        return "diverted"
    if api_status == "Delayed" or (delay or 0) >= LATE_MINUTES:
        return "delayed"
    return "unknown" if api_status == "Unknown" else "on_time" if delay is not None else "scheduled"


if __name__ == "__main__":
    mcp.run()
