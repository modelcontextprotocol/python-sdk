"""How a wrapped `Server.lifespan` passes its values to the runner."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

ExtensionStates = Sequence[tuple[object, Any]]
"""Each extension that has a lifespan, and what it yielded."""


@dataclass(frozen=True)
class _Combined:
    lifespan_context: Any
    extension_states: ExtensionStates


def combine_state(lifespan_context: Any, extension_states: ExtensionStates) -> Any:
    """Return the value for the lifespan to yield. Without extension state, that is the application's own value."""
    return _Combined(lifespan_context, extension_states) if extension_states else lifespan_context


def split_state(state: Any) -> tuple[Any, ExtensionStates]:
    """Return the `lifespan_context` and the extensions' states in the value that a lifespan yielded."""
    return (state.lifespan_context, state.extension_states) if isinstance(state, _Combined) else (state, ())
