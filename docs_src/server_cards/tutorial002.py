from mcp.client.experimental.server_card import (
    discover_server_cards,
    fetch_ai_catalog,
    trusted_extensions_info,
)


async def find_servers(domain: str) -> None:
    fetched = await fetch_ai_catalog(domain)
    assert fetched.catalog is not None
    for found in await discover_server_cards(fetched.catalog, catalog_url=fetched.url):
        if found.card is None:
            print(found.identifier, "failed:", found.error)
            continue
        for remote in found.card.remotes or []:
            # Substitute any `{variables}` in `remote.url` before this check.
            info = trusted_extensions_info(remote, remote.url, found.trusted_origin)
            print(remote.type, remote.url, "trusted" if info else "advisory")
