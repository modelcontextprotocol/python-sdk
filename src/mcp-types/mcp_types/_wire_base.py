"""Shared pydantic base for the generated `mcp_types._v*` wire-shape packages."""

from typing import Any

from pydantic import BaseModel, ConfigDict, GetCoreSchemaHandler
from pydantic_core import CoreSchema

_FAIL_FAST_SCHEMA_TYPES = frozenset({"list", "dict", "set", "frozenset", "tuple"})
_CHILD_SCHEMA_KEYS = frozenset(
    {
        "schema",
        "items_schema",
        "keys_schema",
        "values_schema",
        "extras_schema",
        "extras_keys_schema",
        "lax_schema",
        "strict_schema",
        "json_schema",
        "python_schema",
        "definitions",
        "steps",
        "arguments_schema",
        "var_args_schema",
        "var_kwargs_schema",
        "return_schema",
    }
)
_MAPPING_SCHEMA_KEYS = frozenset({"fields", "choices"})


def enable_collection_fail_fast(schema: CoreSchema) -> CoreSchema:
    """Return a copy of `schema` with `fail_fast=True` on every collection node."""

    def rewrite(node: Any) -> Any:
        if node.__class__ is list:
            return [rewrite(item) for item in node]
        if node.__class__ is tuple:
            return (rewrite(node[0]), *node[1:])
        if node.__class__ is not dict:
            return node
        copied: dict[Any, Any] = dict(node)
        for key, value in node.items():
            if key in _CHILD_SCHEMA_KEYS:
                copied[key] = rewrite(value)
            elif key in _MAPPING_SCHEMA_KEYS:
                if value.__class__ is dict:
                    copied[key] = {k: rewrite(v) for k, v in value.items()}
                else:
                    copied[key] = rewrite(value)
        if copied.get("type") in _FAIL_FAST_SCHEMA_TYPES:
            copied.setdefault("fail_fast", True)
        return copied

    return rewrite(schema)


class WireModel(BaseModel):
    """Base for generated wire models: enables `populate_by_name`; subclasses set `extra` themselves."""

    model_config = ConfigDict(populate_by_name=True)

    @classmethod
    def __get_pydantic_core_schema__(cls, source: type[BaseModel], handler: GetCoreSchemaHandler) -> CoreSchema:
        return enable_collection_fail_fast(handler(source))
