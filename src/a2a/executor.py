"""The A2A tool executor.

The delegation endpoint must run a registered MCP tool, and it must run it
through the same path an MCP client would take. That is what keeps the
server's controls in force: the tool wrapper checks the caller's role
against the tool's tier, refuses a write without ``confirm=True``, forces a
preview in dry-run mode, and writes the audit record.

Calling the registered component's function directly, rather than
re-implementing the call, is what makes the delegation path identical to the
MCP path. The wrapper binds the principal itself, so the role that
authorises the call is the one resolved from the request's bearer token.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.tools.function_tool import FunctionTool
from jsonschema import Draft202012Validator

from ..utils import get_logger
from .capabilities import iter_registered_tools

logger = get_logger(__name__)


class InvalidToolArguments(ValueError):
    """Rejected by the published schema before entering the tool wrapper."""


class UnknownToolError(LookupError):
    """Raised when a delegation names a tool this server did not register."""


def _tool_map(mcp: FastMCP) -> dict[str, FunctionTool]:
    """Return the registered tools of *mcp*, keyed by public name.

    Args:
        mcp: The FastMCP server.

    Returns:
        The tool map.
    """
    return {tool.name: tool for tool in iter_registered_tools(mcp)}


async def execute_tool_call(
    mcp: FastMCP, tool_name: str, params: dict[str, Any] | None = None, *, mcp_result: bool = False
) -> Any:
    """Run a registered tool as a delegated call.

    The tool is invoked through its registered wrapper, so the role check,
    the confirmation gate, the dry-run behaviour and the audit record all
    apply exactly as they do for an MCP client.

    Args:
        mcp: The FastMCP server whose registered tools may be called.
        tool_name: The public name of the tool to run.
        params: JSON arguments matching the schema. Omitted A2A arguments mean
            an empty object. Quoted booleans require explicit schema support.
        mcp_result: Return native MCP content blocks instead of the raw A2A value.

    Returns:
        The tool's result.

    Raises:
        UnknownToolError: When the tool is not registered on this server.
    """
    tool = _tool_map(mcp).get(tool_name)
    if tool is None:
        raise UnknownToolError(f"Unknown tool: {tool_name}")

    if params is None and not mcp_result:
        params = {}
    # Validate before FastMCP or Python can coerce values (especially confirmation).
    # Never echo argument values: fleet administration accepts credentials.
    if params is None or not Draft202012Validator(tool.parameters).is_valid(params):
        raise InvalidToolArguments(f"Invalid arguments for {tool_name}; check the tool schema")
    if mcp_result:
        return await tool.run(params)
    arguments = dict(params)
    # The wrapper needs the settings the tool was registered with. They are
    # bound in the wrapper's closure, so only the public arguments are
    # passed.
    result = await tool.fn(**arguments)
    return result


def build_tool_executor(mcp: FastMCP) -> Any:
    """Return a callable that runs a delegated tool call.

    Args:
        mcp: The FastMCP server whose registered tools may be called.

    Returns:
        An async callable taking the tool name and the arguments.
    """

    async def executor(tool_name: str, params: dict[str, Any] | None = None) -> Any:
        """Run one registered tool.

        Args:
            tool_name: The public name of the tool to run.
            params: The arguments for the tool.

        Returns:
            The tool's result.
        """
        return await execute_tool_call(mcp, tool_name, params)

    return executor


__all__ = ["InvalidToolArguments", "UnknownToolError", "build_tool_executor", "execute_tool_call"]
