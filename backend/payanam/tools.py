"""How agents reach the MCP servers. Every agent has a fixed allow-list."""
import asyncio
from datetime import date

from mcp import Client

from .mcp_servers import flights, travel_data, weather

SERVERS = {"search_transport": travel_data.mcp, "search_hotels": travel_data.mcp,
           "list_places": travel_data.mcp, "find_routes": travel_data.mcp, "flight_status": flights.mcp, "daily_forecast": weather.mcp}

ALLOWED = {
    "transport": {"search_transport", "find_routes", "flight_status"},
    "hotel": {"search_hotels"},
    "itinerary": {"list_places", "daily_forecast"},
    "disruption": {"flight_status", "daily_forecast"},
    "supervisor": {"search_transport"},  # to double-check a chosen ride
}


class ToolError(RuntimeError):
    pass


def call_tool(agent: str, tool: str, **args):
    if tool not in ALLOWED.get(agent, set()):
        raise ToolError(f"{agent} is not allowed to use {tool}")
    args = {k: v.isoformat() if isinstance(v, date) else v for k, v in args.items() if v is not None}
    return asyncio.run(_call(tool, args))


async def _call(tool: str, args: dict):
    async with Client(SERVERS[tool]) as client:
        result = await client.call_tool(tool, args)
    if result.is_error:
        raise ToolError(f"{tool} failed: {result.content[0].text[:200]}")
    data = result.structured_content
    return data["result"] if set(data) == {"result"} else data
