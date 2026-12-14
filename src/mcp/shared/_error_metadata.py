"""How a client transport tells the dispatcher which exception a failed request raises."""

from dataclasses import dataclass

from mcp.shared.exceptions import MCPError
from mcp.shared.message import ClientMessageMetadata


@dataclass(kw_only=True)
class ErrorMetadata(ClientMessageMetadata):
    """Accompanies a `JSONRPCError` on the read stream. Metadata never crosses the wire, so a peer cannot set it."""

    error_type: type[MCPError]
    cause: Exception | None = None
