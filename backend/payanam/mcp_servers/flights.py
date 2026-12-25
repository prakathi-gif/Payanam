"""MCP server: flight status from Aviationstack, or replay.

The Aviationstack endpoint reference was offline on 2026-12-25 (HTTP 404), so
the flight_iata parameter and some field names below are UNVERIFIED. The reply
is checked strictly: if it does not look as expected we fall back to replay.
"""
import json
import re
from datetime import datetime
from typing import Any

from mcp.server import MCPServer

from ..config import DATA, mode, setting
from .http import ApiError, get_json

URL = "https://api.aviationstack.com/v1/flights"
MONTHLY_LIMIT = 100  # free plan, https://aviationstack.com/pricing
REPLAY = DATA / "replay" / "flights"
USAGE = DATA / "cache" / "aviationstack_usage.json"

mcp = MCPServer("flights")


@mcp.tool()
def flight_status(flight_iata: str) -> dict[str, Any]:
    """Status of one flight, for example 6E123. Live calls use scarce monthly
    quota, so call this only when the user presses "Check now"."""
    code = flight_iata.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,8}", code):
        raise ValueError("flight_iata must be 3 to 8 letters and digits")
    if mode() == "replay":
        return _replay(code)
    try:
        return _live(code)
    except ApiError as error:
        result = _replay(code)
        result["fallback_reason"] = str(error)
        return result


def _replay(code: str) -> dict:
    path = REPLAY / f"{code}.json"
    if not path.exists():
        return {"flight_iata": code, "status": "unknown", "source": "replay",
                "note": "No saved response for this flight"}
    return json.loads(path.read_text(encoding="utf-8"))


def _count_call() -> None:
    month = datetime.now().strftime("%Y-%m")
    used = json.loads(USAGE.read_text()) if USAGE.exists() else {}
    if used.get(month, 0) >= MONTHLY_LIMIT:
        raise ApiError("the monthly Aviationstack limit is used up")
    USAGE.parent.mkdir(parents=True, exist_ok=True)
    USAGE.write_text(json.dumps({month: used.get(month, 0) + 1}))


def _live(code: str) -> dict:
    key = setting("AVIATIONSTACK_API_KEY")
    if not key:
        raise ApiError("AVIATIONSTACK_API_KEY is not set")
    _count_call()
    raw = get_json(URL, {"access_key": key, "flight_iata": code})
    now = datetime.now()
    REPLAY.mkdir(parents=True, exist_ok=True)
    (REPLAY / f"{code}.raw-{now:%Y%m%dT%H%M%S}.json").write_text(json.dumps(raw, indent=2), encoding="utf-8")
    result = parse(raw, code)
    (REPLAY / f"{code}.json").write_text(json.dumps(
        {**result, "source": "replay", "recorded_at": now.isoformat(timespec="seconds")}, indent=2),
        encoding="utf-8")
    return result


def parse(raw: dict, code: str) -> dict:
    """Pull out what we need, or raise if the reply is not what we expect."""
    if "error" in raw:
        raise ApiError("Aviationstack returned an error")
    flights = raw.get("data", raw.get("results"))
    if not isinstance(flights, list):
        raise ApiError("the reply has no list of flights")
    for flight in flights:
        try:
            if flight["flight"]["iata"] != code:
                continue
            delay = flight["arrival"].get("delay") or flight["departure"].get("delay") or 0
            return {"flight_iata": code, "status": str(flight["flight_status"]),
                    "departure_iata": flight["departure"]["iata"],
                    "arrival_iata": flight["arrival"]["iata"],
                    "delay_minutes": int(delay), "source": "live"}
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ApiError("the flight record has an unexpected format") from None
    raise ApiError(f"no record for flight {code}")


if __name__ == "__main__":
    mcp.run()
