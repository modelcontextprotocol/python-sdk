"""Experimental AI Catalog models for publishing Server Cards."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from mcp_types._types import MCPModel
from pydantic import (
    ConfigDict,
    Field,
    JsonValue,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

#: Media type identifying an AI Catalog document.
AI_CATALOG_MEDIA_TYPE = "application/ai-catalog+json"
#: Media type identifying an MCP Server Card artifact in a catalog entry,
#: per the MCP discovery extension.
MCP_SERVER_CARD_MEDIA_TYPE = "application/mcp-server-card+json"
#: Well-known path an AI Catalog is published at, relative to the host root.
AI_CATALOG_WELL_KNOWN_PATH = "/.well-known/ai-catalog.json"


class HostInfo(MCPModel):
    """The operator of a catalog."""

    model_config = ConfigDict(extra="allow")

    display_name: str
    """Human-readable name of the host (e.g. the organization name)."""

    identifier: str | None = None
    """Verifiable identifier for the host (e.g. a DID or domain name)."""

    documentation_url: str | None = None
    """URL to the host's documentation."""

    logo_url: str | None = None
    """URL to the host's logo."""


class CatalogEntry(MCPModel):
    """A single AI artifact in a catalog.

    Exactly one of ``url`` (artifact by reference) or ``data`` (artifact
    inline) must be provided. Extra metadata is published as provided and
    is not verified by the SDK.
    """

    model_config = ConfigDict(extra="allow")

    identifier: str
    """Identifier for the artifact; SHOULD be a URN or URI.

    MCP server entries use ``urn:air:{publisher}:mcp:{name}``, where ``publisher``
    is the forward-DNS form of the referenced Server Card's namespace and
    ``name`` is its name suffix.
    """

    display_name: str | None = None
    """Human-readable name for the artifact."""

    media_type: str = Field(validation_alias="type", serialization_alias="type")
    """The serialized ``type`` identifier (e.g. ``"application/mcp-server-card+json"``)."""

    url: str | None = None
    """URL where the full artifact document can be retrieved."""

    data: Any = None
    """The complete artifact document inline; its structure is determined by ``type``."""

    version: str | None = None
    """Version of the artifact. Semantic versioning is recommended."""

    description: str | None = None
    """Short description of the artifact."""

    tags: list[str] | None = None
    """Keywords for filtering and discovery."""

    digest: str | None = None
    """Advertised artifact digest; the SDK does not verify it."""

    extensions: dict[str, JsonValue] | None = None
    """Structured entry extensions."""

    updated_at: datetime | None = None
    """When this entry was last modified."""

    metadata: dict[str, Any] | None = None
    """Open map for custom data.

    This field is unstable and may be replaced by structured extensions before
    AI Catalog v1.
    """

    @model_validator(mode="after")
    def _check_content(self) -> CatalogEntry:
        has_url = "url" in self.model_fields_set
        if has_url == ("data" in self.model_fields_set) or (has_url and self.url is None):
            raise ValueError("a catalog entry must provide exactly one of 'url' or 'data'")
        return self

    @model_serializer(mode="wrap")
    def _serialize_content(self, serialize: SerializerFunctionWrapHandler, info: SerializationInfo) -> dict[str, Any]:
        entry: dict[str, Any] = serialize(self)
        if self.url is not None:
            entry.pop("data", None)
        else:
            entry.pop("url", None)
            # Explicit null is a representation, not an omitted optional field.
            if self.data is None and (info.include is None or "data" in info.include):
                if info.exclude is None or "data" not in info.exclude:
                    entry["data"] = None
        return entry


class AICatalog(MCPModel):
    """A catalog of AI artifacts, served as ``application/ai-catalog+json``.

    A minimal catalog is just ``specVersion`` and ``entries``. A
    catalog may be served from any URL; hosts that want automated discovery
    publish one at ``/.well-known/ai-catalog.json``.
    """

    model_config = ConfigDict(extra="allow")

    spec_version: str
    """The AI Catalog specification version, in ``"Major.Minor"`` format."""

    entries: list[CatalogEntry]
    """The cataloged artifacts. May be empty."""

    host: HostInfo | None = None
    """The operator of this catalog."""

    metadata: dict[str, Any] | None = None
    """Open map for custom data.

    This field is unstable and may be replaced by structured extensions before
    AI Catalog v1.
    """
