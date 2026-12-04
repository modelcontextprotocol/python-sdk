"""Client-side rules for server information and advertised definitions."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

import mcp_types as types


@dataclass(frozen=True, slots=True, kw_only=True)
class ServerPolicy:
    """Optional synchronous rules. An omitted rule leaves that part of the interface unrestricted.

    Each rule is a function. The client calls it with what the server sent.
    Return `True` to accept it or `False` to reject it.
    """

    server_info_rule: Callable[[types.Implementation | None], bool] | None = None
    """Checks the server info when the session adopts it.
    The rule is called with `None` if the server's info is missing or invalid.
    Returning `False` raises `PermissionError` and blocks new calls to the server."""

    instructions_rule: Callable[[str | None], bool] | None = None
    """Checks the server's instructions when the session adopts them.
    The rule is called with `None` if the server sent no instructions.
    Returning `False` raises `PermissionError` and blocks new calls to the server."""

    capabilities_rule: Callable[[types.ServerCapabilities], bool] | None = None
    """Checks the server's capabilities when the session adopts them.
    Returning `False` raises `PermissionError` and blocks new calls to the server."""

    tool_rule: Callable[[types.Tool], bool] | None = None
    """Checks each tool in a listing. A rejected tool is left out of the listing.
    A tool can be called by name only after it passes in a listing."""

    prompt_rule: Callable[[types.Prompt], bool] | None = None
    """Checks each prompt in a listing. A rejected prompt is left out of the listing.
    A prompt can be fetched by name only after it passes in a listing."""

    resource_rule: Callable[[types.Resource], bool] | None = None
    """Checks each resource in a listing. A rejected resource is left out of the listing,
    but its URI can still be read."""

    resource_template_rule: Callable[[types.ResourceTemplate], bool] | None = None
    """Checks each resource template in a listing. A rejected template is left out of the listing,
    but URIs that match it can still be read."""


_Item = TypeVar("_Item", bound=types.BaseMetadata)
_Page = TypeVar("_Page", bound=types.CacheableResult)


class SessionPolicy:
    """Track approvals for one client session."""

    def __init__(self, policy: ServerPolicy) -> None:
        self.rules = policy
        self.server_allowed = (
            policy.server_info_rule is None and policy.instructions_rule is None and policy.capabilities_rule is None
        )
        self.names: dict[str, set[str]] = {}
        if policy.tool_rule is not None:
            self.names["tools/call"] = set()
        if policy.prompt_rule is not None:
            self.names["prompts/get"] = set()

    def accept_server(
        self, info: types.Implementation | None, instructions: str | None, capabilities: types.ServerCapabilities
    ) -> None:
        """Check the server information. Raise PermissionError if a rule rejects it."""
        self.server_allowed = False
        for approved in self.names.values():
            approved.clear()
        rules = self.rules
        if rules.server_info_rule is not None and not rules.server_info_rule(info):
            raise PermissionError("Client policy rejected the server's advertised information (server_info_rule).")
        if rules.instructions_rule is not None and not rules.instructions_rule(instructions):
            raise PermissionError("Client policy rejected the server's instructions (instructions_rule).")
        if rules.capabilities_rule is not None and not rules.capabilities_rule(capabilities):
            raise PermissionError("Client policy rejected the server's capabilities (capabilities_rule).")
        self.server_allowed = True

    def require_server(self) -> None:
        """Raise PermissionError unless the server metadata is approved."""
        if not self.server_allowed:
            raise PermissionError("Client policy blocked access: the server's current information is not approved.")

    def _named(self, items: list[_Item], rule: Callable[[_Item], bool], method: str, first: bool) -> list[_Item]:
        approved = self.names[method]
        # Clear old approvals first in case a rule raises an exception.
        if first:
            approved.clear()
        else:
            approved.difference_update(item.name for item in items)
        denied = {item.name for item in items if not rule(item)}
        kept = [item for item in items if item.name not in denied]
        approved.update(item.name for item in kept)
        return kept

    def filter_page(self, page: _Page, *, first: bool) -> _Page:
        """Return the original page if every entry passes. Otherwise return a filtered copy."""
        self.require_server()
        rules = self.rules
        if isinstance(page, types.ListToolsResult) and rules.tool_rule is not None:
            kept = self._named(page.tools, rules.tool_rule, "tools/call", first)
            if len(kept) != len(page.tools):
                return page.model_copy(update={"tools": kept})
        elif isinstance(page, types.ListPromptsResult) and rules.prompt_rule is not None:
            prompts = self._named(page.prompts, rules.prompt_rule, "prompts/get", first)
            if len(prompts) != len(page.prompts):
                return page.model_copy(update={"prompts": prompts})
        elif isinstance(page, types.ListResourcesResult) and rules.resource_rule is not None:
            resources = [r for r in page.resources if rules.resource_rule(r)]
            if len(resources) != len(page.resources):
                return page.model_copy(update={"resources": resources})
        elif isinstance(page, types.ListResourceTemplatesResult) and rules.resource_template_rule is not None:
            templates = [t for t in page.resource_templates if rules.resource_template_rule(t)]
            if len(templates) != len(page.resource_templates):
                return page.model_copy(update={"resource_templates": templates})
        return page
