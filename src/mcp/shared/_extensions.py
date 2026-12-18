"""What `Extension` and `ClientExtension` have in common."""

from collections.abc import Container, Mapping, Sequence
from typing import Any, Protocol


class _Extension(Protocol):
    identifier: str
    requires_extensions: Sequence[str]
    requires_capabilities: Sequence[str]

    def on_extensions_registered(self, extensions: Mapping[str, Mapping[str, Any]]) -> None: ...


def start_extensions(
    extensions: Sequence[_Extension], registered: Mapping[str, Mapping[str, Any]], capabilities: Container[str]
) -> None:
    """Check the dependencies of every extension, then tell each extension what is registered."""
    for extension in extensions:
        _require(extension, "extension", extension.requires_extensions, registered)
        _require(extension, "capability", extension.requires_capabilities, capabilities)
    for extension in extensions:
        extension.on_extensions_registered(dict(registered))


def _require(extension: _Extension, kind: str, names: Sequence[str], available: Container[str]) -> None:
    if isinstance(names, str):
        raise TypeError(f"Extension {extension.identifier!r} must give its dependencies as a list: [{names!r}]")
    for name in names:
        if name not in available:
            raise RuntimeError(f"Extension {extension.identifier!r} requires the {name!r} {kind}")
