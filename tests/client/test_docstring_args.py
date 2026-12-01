"""Regression test for #3846: public ClientSession methods must document every parameter.

The API reference renders Google-style ``Args:`` blocks verbatim. When a parameter
is missing from the block, it silently disappears from the rendered docs — and the
mandatory parameters are the ones most likely to be omitted (they have no default
to copy from a neighbouring overload). This test walks the implementation methods
and fails when any parameter name is absent from its ``Args:`` section.
"""
from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

from mcp.client.session import ClientSession

# Public request methods that funnel calls through send_request and were affected by #3846.
AFFECTED = ("send_request", "read_resource", "call_tool", "get_prompt")


def _implementation(node: ast.AST, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    match = [
        n for n in node.body  # type: ignore[attr-defined]
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name == name
        and not any(isinstance(d, ast.Name) and d.id == "overload" for d in n.decorator_list)
    ]
    assert match, f"no implementation found for {name}"
    return match[0]


def _documented(doc: str) -> set[str]:
    section = re.search(r"Args:\s*\n(.*?)(?=\n\s*(?:Raises:|Returns:|Note:|\Z))", doc, re.S)
    if not section:
        return set()
    return set(re.findall(r"^\s*(\w+)\s*:", section.group(1), re.M))


def test_clientsession_args_blocks_cover_all_parameters() -> None:
    source = inspect.getsource(ClientSession)
    tree = ast.parse(source)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ClientSession")

    missing: dict[str, list[str]] = {}
    for name in AFFECTED:
        fn = _implementation(cls, name)
        params = [
            a.arg
            for a in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)
            if a.arg not in ("self", "cls")
        ]
        documented = _documented(ast.get_docstring(fn) or "")
        gap = [p for p in params if p not in documented]
        if gap:
            missing[name] = gap

    assert not missing, f"ClientSession docstring Args blocks missing parameters: {missing}"
