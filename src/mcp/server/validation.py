"""Shared validation functions for server requests.

This module provides validation logic for sampling and elicitation requests.
"""

from mcp_types import INVALID_PARAMS, ClientCapabilities, SamplingMessage, Tool, ToolChoice

from mcp.shared.exceptions import MCPError


def check_sampling_tools_capability(client_caps: ClientCapabilities | None) -> bool:
    """Check if the client supports sampling tools capability.

    Args:
        client_caps: The client's declared capabilities

    Returns:
        True if client supports sampling.tools, False otherwise
    """
    if client_caps is None:
        return False
    if client_caps.sampling is None:
        return False
    if client_caps.sampling.tools is None:
        return False
    return True


def wants_sampling_tools(tools: list[Tool] | None, tool_choice: ToolChoice | None) -> bool:
    """Whether a sampling request is tools-mode: `sampling.tools` gated, array-capable answer."""
    return tools is not None or tool_choice is not None


def validate_sampling_tools(
    client_caps: ClientCapabilities | None,
    tools: list[Tool] | None,
    tool_choice: ToolChoice | None,
) -> None:
    """Validate that the client supports sampling tools if tools are being used.

    Args:
        client_caps: The client's declared capabilities
        tools: The tools list, if provided
        tool_choice: The tool choice setting, if provided

    Raises:
        MCPError: If tools/tool_choice are provided but client doesn't support them
    """
    if wants_sampling_tools(tools, tool_choice):
        if not check_sampling_tools_capability(client_caps):
            raise MCPError(code=INVALID_PARAMS, message="Client does not support sampling tools capability")


def validate_tool_use_result_messages(messages: list[SamplingMessage]) -> None:
    """Validate tool_use/tool_result message structure per SEP-1577.

    This validation ensures:
    1. Messages with tool_result content contain ONLY tool_result content
    2. tool_result messages are preceded by a message with tool_use
    3. tool_result IDs match the tool_use IDs from the previous message

    Every message carrying tool_result content is checked, not only the last one.

    See: https://github.com/modelcontextprotocol/modelcontextprotocol/issues/1577

    Args:
        messages: The list of sampling messages to validate

    Raises:
        ValueError: If the message structure is invalid
    """
    for index, message in enumerate(messages):
        content = message.content_as_list
        if not any(c.type == "tool_result" for c in content):
            continue

        # Per spec: "SamplingMessage with tool result content blocks
        # MUST NOT contain other content types."
        if any(c.type != "tool_result" for c in content):
            raise ValueError("The last message must contain only tool_result content if any is present")

        previous_content = messages[index - 1].content_as_list if index > 0 else None
        if previous_content is None:
            raise ValueError("tool_result requires a previous message containing tool_use")
        if not any(c.type == "tool_use" for c in previous_content):
            raise ValueError("tool_result blocks do not match any tool_use in the previous message")

        tool_use_ids = {c.id for c in previous_content if c.type == "tool_use"}
        tool_result_ids = {c.tool_use_id for c in content if c.type == "tool_result"}
        if tool_use_ids != tool_result_ids:
            raise ValueError("ids of tool_result blocks and tool_use blocks from previous message do not match")

    # A tool_use message immediately followed by a message without tool_result is
    # invalid; this also preserves the previous last-two-messages check.
    if len(messages) >= 2:
        previous_content = messages[-2].content_as_list
        last_content = messages[-1].content_as_list
        has_previous_tool_use = any(c.type == "tool_use" for c in previous_content)
        has_last_tool_result = any(c.type == "tool_result" for c in last_content)
        if has_previous_tool_use and not has_last_tool_result:
            raise ValueError("ids of tool_result blocks and tool_use blocks from previous message do not match")
