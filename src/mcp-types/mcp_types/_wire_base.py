"""Shared pydantic base for the generated `mcp_types._v*` wire-shape packages."""

from typing import Any

from pydantic import BaseModel, ConfigDict, GetCoreSchemaHandler
from pydantic_core import CoreSchema

_FAIL_FAST_SCHEMA_TYPES = frozenset({"list", "dict", "set", "frozenset", "tuple"})


def enable_collection_fail_fast(schema: CoreSchema) -> CoreSchema:
    """Return a copy of `schema` with `fail_fast=True` on every collection node."""

    def clone(node: Any) -> Any:
        if node.__class__ is dict:
            copied: dict[Any, Any] = {key: clone(value) for key, value in node.items()}
            schema_type = copied.get("type")
            if isinstance(schema_type, str) and schema_type in _FAIL_FAST_SCHEMA_TYPES:
                copied.setdefault("fail_fast", True)
            return copied
        if node.__class__ is list:
            return [clone(item) for item in node]
        return node

    return clone(schema)


class WireModel(BaseModel):
    """Base for generated wire models: enables `populate_by_name`; subclasses set `extra` themselves."""

    model_config = ConfigDict(populate_by_name=True)

    @classmethod
    def __get_pydantic_core_schema__(cls, source: type[BaseModel], handler: GetCoreSchemaHandler) -> CoreSchema:
        return enable_collection_fail_fast(handler(source))
