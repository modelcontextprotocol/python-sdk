"""Helpers for the tests of the SEP-3371 extension points."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from mcp.server import Extension, ExtensionMiddleware, MethodBinding
from mcp.server.extension import ResourceBinding, ToolBinding


@dataclass
class Example(Extension):
    """A server extension that contributes whatever it is given."""

    identifier: str = "com.example/example"
    bindings: Sequence[MethodBinding] = ()
    middleware: Sequence[ExtensionMiddleware] = ()
    files: Sequence[ResourceBinding] = ()
    functions: Sequence[ToolBinding] = ()
    requires_extensions: Sequence[str] = ()
    requires_capabilities: Sequence[str] = ()

    def methods(self) -> Sequence[MethodBinding]:
        return self.bindings

    def middleware_layers(self) -> Sequence[ExtensionMiddleware]:
        return self.middleware

    def resources(self) -> Sequence[ResourceBinding]:
        return self.files

    def tools(self) -> Sequence[ToolBinding]:
        return self.functions


async def never_called(*args: Any, **kwargs: Any) -> Any:
    raise NotImplementedError
