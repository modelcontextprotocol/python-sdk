"""Client capability-ad helpers: elicitation mode selection and per-request narrowing."""

from typing import Any, cast

import mcp_types as types
from mcp_types import CLIENT_CAPABILITIES_META_KEY
from pydantic import ValidationError


def elicitation_capability(
    configured: types.ElicitationCapability | None, *, installed: bool
) -> types.ElicitationCapability | None:
    """Return the elicitation ad to publish; a callback with no explicit modes keeps form+url."""
    if not installed:
        return None
    return configured or types.ElicitationCapability(
        form=types.FormElicitationCapability(), url=types.UrlElicitationCapability()
    )


def _is_capability_subset(requested: Any, configured: Any) -> bool:
    """Whether `requested` only removes declarations from the configured capability ad."""
    if isinstance(requested, dict):
        requested_ad = cast("dict[str, Any]", requested)
        configured_ad = cast("dict[str, Any]", configured)
        return isinstance(configured, dict) and all(
            key in configured_ad and _is_capability_subset(value, configured_ad[key])
            for key, value in requested_ad.items()
        )
    return requested == configured


def narrow_capabilities(configured: dict[str, Any], requested: Any) -> dict[str, Any]:
    """Normalize a request-level capability ad and reject anything wider than the session's.

    Raises:
        ValueError: `requested` is not a valid `ClientCapabilities` shape, or declares
            support the session did not advertise.
    """
    try:
        narrowed = types.ClientCapabilities.model_validate(requested)
    except ValidationError as e:
        raise ValueError(f"{CLIENT_CAPABILITIES_META_KEY!r} in a request's _meta is not a valid capability ad") from e
    data = narrowed.model_dump(by_alias=True, mode="json", exclude_none=True)
    if not _is_capability_subset(data, configured):
        raise ValueError(
            f"{CLIENT_CAPABILITIES_META_KEY!r} in a request's _meta may narrow, but not widen, "
            "the client's configured capabilities"
        )
    return data
