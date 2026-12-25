"""Starts each MCP server as a real subprocess, the way an MCP client does."""
import os
import sys

import pytest
from mcp import Client, StdioServerParameters


@pytest.mark.anyio
@pytest.mark.parametrize("name, tool, args", [
    ("flights", "flight_status", {"flight_number": "SIM303", "day": "2027-01-09"}),
    ("weather", "daily_forecast", {"city": "Chennai", "day": "2026-12-27"}),
    ("travel_data", "list_places", {"city": "Rameswaram"}),
])
async def test_server_over_stdio(name, tool, args):
    server = StdioServerParameters(command=sys.executable, args=["-m", f"payanam.mcp_servers.{name}"],
                                   env={**os.environ, "MODE": "replay"})
    async with Client(server, read_timeout_seconds=30) as client:
        result = await client.call_tool(tool, args)
    assert not result.is_error and result.structured_content
