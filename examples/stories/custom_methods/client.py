"""Send a vendor-prefixed request with `client.request`."""

import mcp.types as types
from mcp import Method
from mcp.client import Client
from stories._harness import Target, run_client


class SearchParams(types.RequestParams):
    query: str
    limit: int = 10


class SearchResult(types.Result):
    items: list[str]


SEARCH = Method("acme/search", SearchParams, SearchResult)


async def main(target: Target, *, mode: str = "auto") -> None:
    async with Client(target, mode=mode) as client:
        result = await client.request(SEARCH, SearchParams(query="mcp", limit=3))
        assert result.items == ["mcp-0", "mcp-1", "mcp-2"], result


if __name__ == "__main__":
    run_client(main)
