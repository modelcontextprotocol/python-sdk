"""Verify that 1.x camelCase attribute names emit DeprecationWarning."""

import warnings

import pytest
from mcp_types import Tool


def _make_tool() -> Tool:
    return Tool(
        name="test-tool",
        input_schema={"type": "object", "properties": {"word": {"type": "string"}}},
    )


def test_camel_case_access_returns_value():
    tool = _make_tool()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        schema = tool.inputSchema  # noqa: N816
    assert schema == tool.input_schema
    assert len(w) == 1
    assert issubclass(w[0].category, DeprecationWarning)
    assert "inputSchema" in str(w[0].message)
    assert "input_schema" in str(w[0].message)


def test_snake_case_access_no_warning():
    tool = _make_tool()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        _ = tool.input_schema
    dep_warnings = [x for x in w if issubclass(x.category, DeprecationWarning)]
    assert len(dep_warnings) == 0


def test_nonexistent_attribute_raises():
    tool = _make_tool()
    with pytest.raises(AttributeError, match="no_such_field"):
        _ = tool.no_such_field
