"""MCP server: daily forecast from Open-Meteo, or replay."""
import json
from datetime import date, datetime
from typing import Any

from mcp.server import MCPServer

from ..config import DATA, mode
from ..core import world
from .http import ApiError, get_json

URL = "https://api.open-meteo.com/v1/forecast"
ATTRIBUTION = "Weather data by Open-Meteo.com (https://open-meteo.com/), CC BY 4.0"
FIELDS = ["weather_code", "temperature_2m_max", "precipitation_sum",
          "precipitation_probability_max", "wind_gusts_10m_max"]
# Approximate city centres, good enough for a city forecast.
CITIES = {"coimbatore": (11.02, 76.96), "madurai": (9.93, 78.12),
          "rameswaram": (9.29, 79.31), "chennai": (13.08, 80.27),
          "kochi": (9.97, 76.28)}
REPLAY = DATA / "replay" / "weather"
CACHE = DATA / "cache" / "weather"

# Our own thresholds for "bad weather", easy to change.
HEAVY_RAIN_MM = 35
STRONG_GUST_KMH = 60

mcp = MCPServer("weather")


@mcp.tool()
def daily_forecast(city: str, day: date) -> dict[str, Any]:
    """Forecast for one city on one day, and whether outdoor plans are at risk."""
    key = city.strip().lower()
    if key not in CITIES and world.find(key) is None:
        raise ValueError("unknown city")
    reason = None
    if mode() == "live":
        try:
            return _pick(_live(key), key, day, "live")
        except ApiError as error:
            reason = str(error)
    path = REPLAY / f"{key}.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"raw": {}}
    result = _pick(saved["raw"], key, day, "replay")
    result["recorded_at"] = saved.get("recorded_at")
    if reason:
        result["fallback_reason"] = reason
    return result


def _live(key: str) -> dict:
    """Fetch at most once per city and hour."""
    path = CACHE / f"{key}_{datetime.now():%Y%m%d%H}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    raw = fetch(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(raw), encoding="utf-8")
    return raw


def fetch(key: str) -> dict:
    lat, lon = CITIES.get(key) or (world.find(key).lat, world.find(key).lon)
    raw = get_json(URL, {"latitude": lat, "longitude": lon, "daily": ",".join(FIELDS),
                         "timezone": "auto", "forecast_days": 16})
    if not isinstance(raw, dict) or "time" not in raw.get("daily", {}):
        raise ApiError("the forecast has an unexpected format")
    return raw


def _pick(raw: dict, key: str, day: date, source: str) -> dict:
    base = {"city": key.title(), "day": day.isoformat(), "source": source, "attribution": ATTRIBUTION}
    daily = raw.get("daily", {})
    if day.isoformat() not in daily.get("time", []):
        return {**base, "available": False, "note": "No forecast for this day"}
    index = daily["time"].index(day.isoformat())
    values = {name: daily[name][index] for name in FIELDS}
    rain, gust = values["precipitation_sum"], values["wind_gusts_10m_max"]
    if rain is None or gust is None:
        return {**base, "available": False, "note": "The forecast has gaps for this day"}
    return {**base, "available": True, **values,
            "bad_weather": rain >= HEAVY_RAIN_MM or gust >= STRONG_GUST_KMH}


def record() -> None:
    """Save today's real forecasts for replay: python -m payanam.mcp_servers.weather record"""
    REPLAY.mkdir(parents=True, exist_ok=True)
    for key in CITIES:
        saved = {"recorded_at": datetime.now().isoformat(timespec="seconds"),
                 "attribution": ATTRIBUTION, "raw": fetch(key)}
        (REPLAY / f"{key}.json").write_text(json.dumps(saved, indent=1), encoding="utf-8")
        print("recorded", key)


if __name__ == "__main__":
    import sys
    record() if sys.argv[1:] == ["record"] else mcp.run()
