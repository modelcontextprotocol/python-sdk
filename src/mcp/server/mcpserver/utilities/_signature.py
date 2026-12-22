"""Registration-time checks on handler signatures."""

import inspect
import warnings
from collections.abc import Callable
from typing import Any

from mcp.shared.exceptions import MCPDeprecationWarning


def warn_on_unpassable_parameters(fn: Callable[..., Any], label: str, *, allow_kwargs: bool = False) -> None:
    """Warn if `fn` has parameters that cannot be passed by name, which is how handlers are called."""
    unpassable: list[str] = []
    for param in inspect.signature(fn).parameters.values():
        if param.kind is param.POSITIONAL_ONLY:
            unpassable.append(f"{param.name} (positional-only)")
        elif param.kind is param.VAR_POSITIONAL:
            unpassable.append(f"*{param.name}")
        elif param.kind is param.VAR_KEYWORD and not allow_kwargs:
            unpassable.append(f"**{param.name}")
    if not unpassable:
        return

    # Each way of registering a handler gets here at a different depth, and `skip_file_prefixes` needs Python 3.12.
    frame, stacklevel = inspect.currentframe(), 1
    while frame is not None and frame.f_globals.get("__name__", "").startswith("mcp."):
        frame, stacklevel = frame.f_back, stacklevel + 1

    warnings.warn(
        f"{label} has parameters that cannot be passed by name: {', '.join(unpassable)}. "
        "This is deprecated and will raise InvalidSignature in 3.0. Replace them with ordinary named "
        "parameters or, if they come from a decorator, have it use functools.wraps.",
        MCPDeprecationWarning,
        stacklevel=stacklevel,
    )
