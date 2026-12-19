"""Elicitation utilities for MCP servers."""

from __future__ import annotations

from functools import lru_cache, partial
from typing import Any, Generic, Literal, TypeVar

from mcp_types import RequestId

# Internal surface package; imported as the gate's source of truth for spec-valid property schemas.
from mcp_types._v2025_11_25 import PrimitiveSchemaDefinition
from mcp_types._wire_base import enable_collection_fail_fast
from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaValue
from pydantic_core import CoreSchema, SchemaValidator, core_schema
from typing_extensions import TypeAliasType

from mcp.server.session import ServerSession

ElicitSchemaModelT = TypeVar("ElicitSchemaModelT", bound=BaseModel)
_PRIMITIVE_SCHEMA_ADAPTER = TypeAdapter[PrimitiveSchemaDefinition](PrimitiveSchemaDefinition)


def _construct_elicitation_model(
    cls: type[BaseModel],
    validated: tuple[dict[str, Any], dict[str, Any] | None, set[str]],
) -> BaseModel:
    values, extra, fields_set = validated
    instance = cls.__new__(cls)
    object.__setattr__(instance, "__dict__", values)
    object.__setattr__(instance, "__pydantic_fields_set__", fields_set)
    object.__setattr__(instance, "__pydantic_extra__", extra)
    object.__setattr__(instance, "__pydantic_private__", None)
    instance.model_post_init(None)
    return instance


@lru_cache(maxsize=256)
def _cached_elicitation_validator(schema: type[BaseModel], core_schema_id: int) -> tuple[CoreSchema, SchemaValidator]:
    source_schema = schema.__pydantic_core_schema__
    core: Any = enable_collection_fail_fast(source_schema)
    config: Any = None

    # pydantic-core 2.50+ reuses cls.__pydantic_validator__ when compiling a `model` schema for
    # an already-built class; replace the root `model` node with an after-validator that constructs
    # `schema` from its validated `model-fields` tuple so all validators run once with fail_fast.
    def replace_model(node: Any) -> Any:
        nonlocal config
        if node.__class__ is dict and node.get("type") == "model" and node.get("cls") is schema:
            config = node.get("config")
            return core_schema.no_info_after_validator_function(
                partial(_construct_elicitation_model, schema),
                node["schema"],
            )
        return {**node, "schema": replace_model(node["schema"])}

    # Keeping `source_schema` alive in the cache entry prevents `id()` reuse after `model_rebuild()`.
    return source_schema, SchemaValidator(replace_model(core), config=config)


def validate_elicitation_content(schema: type[ElicitSchemaModelT], content: dict[str, Any]) -> ElicitSchemaModelT:
    """Validate accepted elicitation form content in a single pass with fail-fast collection checks.

    Raises:
        ValidationError: If `content` does not satisfy `schema`.
    """
    if schema.__init__ is not BaseModel.__init__:
        return schema.model_validate(content)
    _, validator = _cached_elicitation_validator(schema, id(schema.__pydantic_core_schema__))
    return validator.validate_python(content)


class AcceptedElicitation(BaseModel, Generic[ElicitSchemaModelT]):
    """Result when user accepts the elicitation."""

    action: Literal["accept"] = "accept"
    data: ElicitSchemaModelT


class DeclinedElicitation(BaseModel):
    """Result when user declines the elicitation."""

    action: Literal["decline"] = "decline"


class CancelledElicitation(BaseModel):
    """Result when user cancels the elicitation."""

    action: Literal["cancel"] = "cancel"


ElicitationResult = TypeAliasType(
    "ElicitationResult",
    AcceptedElicitation[ElicitSchemaModelT] | DeclinedElicitation | CancelledElicitation,
    type_params=(ElicitSchemaModelT,),
)


class AcceptedUrlElicitation(BaseModel):
    """Result when user accepts a URL mode elicitation."""

    action: Literal["accept"] = "accept"


UrlElicitationResult = AcceptedUrlElicitation | DeclinedElicitation | CancelledElicitation


class _ElicitationJsonSchema(GenerateJsonSchema):
    """JSON-Schema generator that flattens `T | None` to `T` and drops `None` defaults.

    The spec's `PrimitiveSchemaDefinition` admits no `anyOf` or null type; an
    optional field is expressed by leaving it out of `required`, which pydantic
    already does for any field with a default.
    """

    def nullable_schema(self, schema: core_schema.NullableSchema) -> JsonSchemaValue:
        return self.generate_inner(schema["schema"])

    def default_schema(self, schema: core_schema.WithDefaultSchema) -> JsonSchemaValue:
        result = super().default_schema(schema)
        if result.get("default") is None:
            result.pop("default", None)
        return result

    def handle_ref_overrides(self, json_schema: JsonSchemaValue) -> JsonSchemaValue:
        # By default pydantic drops a field's title or description when it matches its enum's name or docstring.
        labels = {key: json_schema[key] for key in ("title", "description") if key in json_schema}
        return super().handle_ref_overrides(json_schema) | labels


def _string_choices(schema: JsonSchemaValue) -> list[str]:
    if schema.get("type") != "string":
        return []
    return [schema["const"]] if "const" in schema else schema.get("enum", [])


def _references(node: JsonValue, ref: str) -> bool:
    if isinstance(node, dict):
        return node.get("$ref") == ref or any(_references(child, ref) for child in node.values())
    return isinstance(node, list) and any(_references(child, ref) for child in node)


def _inline_string_choices(json_schema: JsonSchemaValue) -> None:
    """Give the spec's inline `enum` to a string `Enum` (a `$ref`) and a one-value `Literal` (a `const`).

    Runs on the finished schema so that a model's own schema hooks still see what pydantic generates.
    """
    definitions = {f"#/$defs/{name}": definition for name, definition in json_schema.get("$defs", {}).items()}
    for field_name, prop in json_schema.get("properties", {}).items():
        target = prop["items"] if isinstance(prop.get("items"), dict) else prop
        choices = _string_choices(definitions.get(target.get("$ref"), target))
        # Titled options (`anyOf` in a list, `oneOf` otherwise) take the place of `enum`.
        if not choices or "anyOf" in target:
            continue
        if "enum" not in target and "oneOf" not in target:
            target["enum"] = list(dict.fromkeys(choices))  # `Enum` aliases repeat a value
        if target.get("$ref") in definitions:
            ref = target.pop("$ref")
            target["type"] = "string"
            prop.setdefault("title", GenerateJsonSchema().get_title_from_name(field_name))
            if not _references(json_schema, ref):
                del json_schema["$defs"][ref.removeprefix("#/$defs/")]
    if json_schema.get("$defs") == {}:
        del json_schema["$defs"]


def _validate_rendered_properties(json_schema: dict[str, Any]) -> None:
    """Reject any `properties` entry the spec's `PrimitiveSchemaDefinition` won't accept.

    Catches whatever the renderer let through that isn't spec-valid: bare
    `list[str]` (no enum), multi-primitive unions, nested models.
    """
    for field_name, prop in json_schema.get("properties", {}).items():
        try:
            _PRIMITIVE_SCHEMA_ADAPTER.validate_python(prop)
        except ValidationError:
            raise TypeError(
                f"Elicitation schema field {field_name!r} rendered as {prop!r}, "
                f"which is not a valid PrimitiveSchemaDefinition"
            ) from None


def render_elicitation_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """Render a model as the spec-valid `requested_schema` for an elicitation.

    Raises:
        TypeError: If a field renders as something the spec's
            `PrimitiveSchemaDefinition` does not accept.
    """
    json_schema = schema.model_json_schema(schema_generator=_ElicitationJsonSchema)
    _inline_string_choices(json_schema)
    _validate_rendered_properties(json_schema)
    return json_schema


async def elicit_with_validation(
    session: ServerSession,
    message: str,
    schema: type[ElicitSchemaModelT],
    related_request_id: RequestId | None = None,
) -> ElicitationResult[ElicitSchemaModelT]:
    """Elicit information from the client/user with schema validation (form mode).

    This method can be used to interactively ask for additional information from the
    client within a tool's execution. The client might display the message to the
    user and collect a response according to the provided schema. If the client
    is an agent, it might decide how to handle the elicitation -- either by asking
    the user or automatically generating a response.

    For sensitive data like credentials or OAuth flows, use elicit_url() instead.

    Raises:
        ValueError: If the client accepted the elicitation without supplying
            content, or with content that does not match the requested schema.
    """
    json_schema = render_elicitation_schema(schema)

    result = await session.elicit_form(
        message=message,
        requested_schema=json_schema,
        related_request_id=related_request_id,
    )

    if result.action == "accept":
        if result.content is None:
            raise ValueError("Received an accepted elicitation with no content")
        try:
            validated_data = validate_elicitation_content(schema, result.content)
        except ValidationError as e:
            raise ValueError(
                "Received an accepted elicitation whose content does not match the requested schema"
            ) from e
        return AcceptedElicitation(data=validated_data)
    if result.action == "decline":
        return DeclinedElicitation()
    return CancelledElicitation()


async def elicit_url(
    session: ServerSession,
    message: str,
    url: str,
    elicitation_id: str,
    related_request_id: RequestId | None = None,
) -> UrlElicitationResult:
    """Elicit information from the user via out-of-band URL navigation (URL mode).

    This method directs the user to an external URL where sensitive interactions can
    occur without passing data through the MCP client. Use this for:
    - Collecting sensitive credentials (API keys, passwords)
    - OAuth authorization flows with third-party services
    - Payment and subscription flows
    - Any interaction where data should not pass through the LLM context

    The response indicates whether the user consented to navigate to the URL.
    The actual interaction happens out-of-band. When the elicitation completes,
    the server should send an ElicitCompleteNotification to notify the client.

    Args:
        session: The server session
        message: Human-readable explanation of why the interaction is needed
        url: The URL the user should navigate to
        elicitation_id: Unique identifier for tracking this elicitation
        related_request_id: Optional ID of the request that triggered this elicitation

    Returns:
        UrlElicitationResult indicating accept, decline, or cancel
    """
    result = await session.elicit_url(
        message=message,
        url=url,
        elicitation_id=elicitation_id,
        related_request_id=related_request_id,
    )

    if result.action == "accept":
        return AcceptedUrlElicitation()
    elif result.action == "decline":
        return DeclinedElicitation()
    elif result.action == "cancel":
        return CancelledElicitation()
    else:  # pragma: no cover
        # This should never happen, but handle it just in case
        raise ValueError(f"Unexpected elicitation action: {result.action}")
