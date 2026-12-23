import pytest
from pydantic import JsonValue, ValidationError

from mcp.shared.experimental.server_card import SERVER_CARD_SCHEMA_URL, ServerCard

CARD = {"name": "example.org/weather", "version": "1.0.0-x", "description": "Forecasts."}


def test_card_serializes_remote_templates_and_default_schema() -> None:
    """A card can publish templated connectivity with the canonical schema URL."""
    doc = CARD | {
        "remotes": [
            {
                "type": "streamable-http",
                "url": "https://{region}.example.org/mcp",
                "variables": {"region": {"isRequired": True}},
                "headers": [{"name": "X-Region", "value": "{region}"}],
                "supportedProtocolVersions": ["2026-07-28"],
            }
        ],
        "_meta": {"example.org/info": {"tier": "gold"}},
    }
    card = ServerCard.model_validate(doc)
    assert card.model_dump(mode="json", by_alias=True, exclude_none=True) == doc | {"$schema": SERVER_CARD_SCHEMA_URL}


@pytest.mark.parametrize(
    ("fields", "location"),
    [
        ({"name": "no-namespace"}, ("name",)),
        ({"$schema": "https://example.org/server.schema.json"}, ("$schema",)),
        ({"description": ""}, ("description",)),
        ({"version": ">=1.0.0"}, ("version",)),
        ({"version": "1.x"}, ("version",)),
        ({"remotes": [{"type": "stdio", "url": "https://example.org/mcp"}]}, ("remotes", 0, "type")),
        ({"remotes": [{"type": "streamable-http", "url": "/mcp"}]}, ("remotes", 0, "url")),
    ],
)
def test_card_rejects_invalid_identity_or_remote(fields: dict[str, JsonValue], location: tuple[str | int, ...]) -> None:
    """The Server Card schema requires valid identity and remote connectivity fields."""
    with pytest.raises(ValidationError) as excinfo:
        ServerCard.model_validate(CARD | fields)
    assert excinfo.value.errors()[0]["loc"] == location
