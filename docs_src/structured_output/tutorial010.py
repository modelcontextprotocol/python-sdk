import math

from mcp.server import MCPServer

mcp = MCPServer("Weather")

READINGS = {"London": 0.83, "Reykjavik": math.nan}


@mcp.tool()
def get_humidity(city: str) -> float | None:
    """Relative humidity in a city, if its sensor is working."""
    return READINGS[city]
