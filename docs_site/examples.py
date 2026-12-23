"""Run the example servers, and record what a client receives from them."""

import ast
import json
import runpy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, JsonValue

from docs_site.config import Demo
from docs_site.model import BuildError
from mcp import Client
from mcp.server import MCPServer, Server


@dataclass(frozen=True)
class Call:
    """A client call in the home page demo."""

    method: str
    code: str
    result: str
    lines: str
    """The line numbers of the server code that produced the result, separated by spaces."""


def _format_json(value: JsonValue, width: int, indent: str = "", key: str = "") -> str:
    """Indent JSON, but keep each value on one line if it fits in `width`."""
    line = indent + key + json.dumps(value, ensure_ascii=False)
    if len(line) <= width or not isinstance(value, dict | list):
        return line
    if isinstance(value, dict):
        brackets, items = "{}", [(f"{json.dumps(name)}: ", item) for name, item in value.items()]
    else:
        brackets, items = "[]", [("", item) for item in value]
    rows = ",\n".join(_format_json(item, width, indent + "  ", name) for name, item in items)
    return f"{indent}{key}{brackets[0]}\n{rows}\n{indent}{brackets[1]}"


def _fields(model: BaseModel, *names: str) -> dict[str, JsonValue]:
    data = model.model_dump(mode="json", by_alias=True, exclude_none=True)
    return {name: data[name] for name in names if name in data}


def _load_server(file: Path) -> MCPServer[Any] | Server[Any] | None:
    variables = runpy.run_path(str(file), run_name=file.stem)
    return next((variables[name] for name, value in variables.items() if isinstance(value, MCPServer | Server)), None)


async def list_results(file: Path) -> dict[str, str]:
    """The JSON that the server in `file` returns for each list method, without the empty results."""
    results: dict[str, str] = {}
    if (server := _load_server(file)) is None:
        return results
    async with Client(server) as client:
        for method, call, field in [
            ("tools/list", client.list_tools, "tools"),
            ("resources/list", client.list_resources, "resources"),
            ("resources/templates/list", client.list_resource_templates, "resourceTemplates"),
            ("prompts/list", client.list_prompts, "prompts"),
        ]:
            if isinstance(server, MCPServer) or server.get_request_handler(method):
                result = _fields(await call(), field)
                if result[field]:
                    results[method] = _format_json(result, width=84)
    return results


def _decorated_function(file: Path, decorator: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.parse(file.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            if any(f".{decorator}(" in ast.unparse(found) for found in node.decorator_list):
                return node
    raise BuildError(f"the home page demo needs a {decorator} in {file.name}")


def _call(method: str, code: str, result: JsonValue, first: ast.stmt | ast.expr, last: ast.stmt) -> Call:
    lines = range(first.lineno, (last.end_lineno or last.lineno) + 1)
    return Call(method, f"await client.{code}", _format_json(result, width=56), " ".join(map(str, lines)))


async def demo_calls(root: Path, demo: Demo) -> list[Call]:
    """List the demo server's tool, call it, and read its resource."""
    file = root / demo.example
    tool, resource = _decorated_function(file, "tool"), _decorated_function(file, "resource")
    server = _load_server(file)
    assert server is not None
    async with Client(server) as client:
        listed = (await client.list_tools()).tools[0]
        called = await client.call_tool(listed.name, demo.tool_arguments)
        read = await client.read_resource(demo.resource_uri)
    if called.is_error:
        raise BuildError(f"the home page demo's call to {listed.name} returned an error")
    return [
        _call(
            "tools/list",
            "list_tools()",
            {"tools": [_fields(listed, "name", "description", "inputSchema")]},
            first=tool.decorator_list[0],
            last=tool.body[0],
        ),
        _call(
            "tools/call",
            f'call_tool("{listed.name}", {json.dumps(demo.tool_arguments)})',
            _fields(called, "content", "structuredContent", "isError"),
            first=tool,
            last=tool,
        ),
        _call(
            "resources/read",
            f'read_resource("{demo.resource_uri}")',
            _fields(read, "contents"),
            first=resource.decorator_list[0],
            last=resource,
        ),
    ]
