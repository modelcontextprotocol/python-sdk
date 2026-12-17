"""Custom requests and notifications, declared once for both the client and the server."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import KW_ONLY, dataclass
from typing import Any, Generic

from mcp_types.methods import MONOLITH_NOTIFICATIONS, MONOLITH_REQUESTS
from pydantic import BaseModel
from typing_extensions import TypeVar

from mcp.client.extension import NotificationBinding
from mcp.server._extensions import DeclaredBinding
from mcp.server.context import ServerRequestContext
from mcp.server.extension import MethodBinding

_ParamsT = TypeVar("_ParamsT", bound=BaseModel)
_ResultT = TypeVar("_ResultT", bound=BaseModel | None, default=None)


@dataclass(frozen=True)
class Method(Generic[_ParamsT, _ResultT]):
    """The name and types of a custom request or notification.

    A field whose value is `None` is sent as `null`, unless `None` is its default.

    Provisional: may change in a 2.x minor release.

    Example:
        ```python
        SAVE = Method("com.example/editing/save", SaveParams, SaveResult)

        class Editing(Extension):
            identifier = "com.example/editing"

            def methods(self):
                return [SAVE.server_binding(save)]

        result = await client.request(SAVE, SaveParams(uri=uri, text=edited_text))
        ```
    """

    name: str
    """The method name on the wire."""

    params_type: type[_ParamsT]
    """The params model, usually a subclass of `RequestParams` or `NotificationParams`."""

    result_type: type[_ResultT] | None = None
    """The result model, usually a subclass of `Result`. A method without one is a notification."""

    _: KW_ONLY

    name_param: str | None = None
    """The wire name of a string param that a request also sends in the `Mcp-Name` HTTP header.

    From 2026-07-28, the server rejects an HTTP request whose header is missing or does not match the param.
    """

    def server_binding(
        self,
        handler: Callable[[ServerRequestContext[Any, Any], _ParamsT], Awaitable[_ResultT]],
        *,
        protocol_versions: frozenset[str] | None = None,
    ) -> MethodBinding:
        """Bind a server handler to this request or notification, for use in `Extension.methods`.

        A request with invalid params fails with `INVALID_PARAMS`. If the result does not
        match `result_type`, the server logs the error and responds with `INTERNAL_ERROR`.

        Args:
            handler: Called with the request context and the validated params.
            protocol_versions: The protocol versions to handle the method on. Defaults to all of them.
        """
        self._check_not_core()
        return DeclaredBinding(self.name, self.params_type, handler, protocol_versions, declaration=self)

    def client_binding(
        self: Method[_ParamsT, None], handler: Callable[[_ParamsT], Awaitable[None]]
    ) -> NotificationBinding[_ParamsT]:
        """Bind a client handler to this notification, for use in `ClientExtension.notifications`."""
        self._check_not_core()
        if self.result_type is not None:
            raise TypeError(f"{self.name!r} is a request, not a notification")
        return NotificationBinding(method=self.name, params_type=self.params_type, handler=handler)

    def _check_not_core(self) -> None:
        # Not checked at construction, so code that only sends a method still works if the protocol adopts it.
        if self.name in MONOLITH_REQUESTS or self.name in MONOLITH_NOTIFICATIONS:
            raise ValueError(f"{self.name!r} is a core method; use middleware to change what it does")
