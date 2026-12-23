import pytest
from pydantic import JsonValue, ValidationError

from mcp.shared.experimental.ai_catalog import AICatalog, CatalogEntry

ENTRY = {"identifier": "urn:air:example.com:mcp:weather", "type": "application/mcp-server-card+json"}


@pytest.mark.parametrize(
    "content",
    [{}, {"url": None}, {"url": "https://example.com/card", "data": None}],
)
def test_entry_requires_exactly_one_representation(content: dict[str, JsonValue]) -> None:
    """The catalog requires a URL or inline data, but not both."""
    with pytest.raises(ValidationError) as excinfo:
        CatalogEntry.model_validate(ENTRY | content)
    assert excinfo.value.errors()[0]["type"] == "value_error"


@pytest.mark.parametrize("data", [None, {"name": "com.example/weather"}])
def test_catalog_preserves_inline_data_and_opaque_metadata(data: JsonValue) -> None:
    """Publishing preserves inline data, including JSON null, and untyped metadata."""
    doc = {
        "specVersion": "1.0",
        "host": {"displayName": "Example", "trustManifest": {"identity": "example.com"}},
        "entries": [ENTRY | {"data": data, "publisher": {"identifier": "example.com"}}],
        "vendorField": True,
    }
    catalog = AICatalog.model_validate(doc)
    assert catalog.model_dump(mode="json", by_alias=True, exclude_none=True) == doc


def test_catalog_entry_respects_serialization_field_selection() -> None:
    """An explicit inline null is not stripped by exclude_none, but can be excluded by name."""
    entry = CatalogEntry.model_validate(ENTRY | {"data": None})
    assert entry.model_dump(exclude_none=True, include={"data"}) == {"data": None}
    assert entry.model_dump(exclude_none=True, include={"identifier"}) == {"identifier": ENTRY["identifier"]}
    assert entry.model_dump(by_alias=True, exclude_none=True, exclude={"data"}) == ENTRY
