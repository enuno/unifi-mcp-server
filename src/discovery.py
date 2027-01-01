"""A small MCP surface over the profile-filtered, never-served tool catalog."""

import re
from typing import Any

from fastmcp import FastMCP
from fastmcp.tools import ToolResult
from fastmcp.tools.function_tool import FunctionTool
from mcp.types import ToolAnnotations

from .a2a.capabilities import domain_for_tool, iter_registered_tools, tool_tier
from .a2a.executor import InvalidToolArguments, UnknownToolError, execute_tool_call
from .config import Settings
from .tool_registry import audit_discovery_denial, discovery_call


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _summary(tool: FunctionTool) -> dict[str, Any]:
    tier = tool_tier(tool)
    return {
        "name": tool.name,
        "domain": domain_for_tool(tool),
        "tier": tier,
        "mutating": tier != "read",
        "direct_only": tier == "fleet-admin",
        "description": (tool.description or "").strip().partition("\n")[0],
    }


def register_discovery(
    server: FastMCP, catalog: FastMCP, *, read_only: bool, settings: Settings | None = None
) -> None:
    """Resolve names only in the catalog; use registry tiers for classification."""
    tools = {}
    summaries = {}
    for tool in iter_registered_tools(catalog):
        summary = _summary(tool)
        # Session selection is registered even on read-only servers. Do not
        # advertise an operation that would require the absent write gateway.
        if read_only and summary["mutating"]:
            continue
        tools[tool.name] = tool
        summaries[tool.name] = summary
    index = {
        name: (
            _tokens(name),
            _tokens(" ".join(tool.parameters.get("properties", {}))),
            _tokens(tool.description or ""),
        )
        for name, tool in tools.items()
    }

    def resolve(name: str) -> FunctionTool:
        if name not in tools:
            raise UnknownToolError(f"Unknown tool: {name}")
        return tools[name]

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    async def search_tools(
        query: str, domain: str | None = None, tier: str | None = None, limit: int = 10
    ) -> list[dict[str, Any]]:
        """Search available tools by name, parameter or description. Empty query browses all."""
        terms = _tokens(query)
        matches = []
        for name, (names, params, description) in index.items():
            item = summaries[name]
            if domain is not None and item["domain"] != domain:
                continue
            if tier is not None and item["tier"] != tier:
                continue
            score = 8 * len(terms & names) + 3 * len(terms & params) + len(terms & description)
            if score or not terms:
                matches.append((name != query.strip().lower(), -score, name))
        return [summaries[name] for _, _, name in sorted(matches)[: max(0, limit)]]

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    async def describe_tool(name: str) -> dict[str, Any]:
        """Get the input schema, annotations and safety gates before calling a tool."""
        tool = resolve(name)
        parameters = tool.parameters
        supports_dry_run = "dry_run" in parameters.get("properties", {})
        return {
            **summaries[name],
            "description": tool.description,
            "parameters": parameters,
            "annotations": (
                tool.annotations.model_dump(exclude_none=True) if tool.annotations else None
            ),
            "requires_confirm": "confirm" in parameters.get("properties", {}),
            "supports_dry_run": supports_dry_run,
            "requires_dry_run": "dry_run" in parameters.get("required", []),
            "dry_run_forced": supports_dry_run and settings is not None and settings.dry_run,
        }

    async def dispatch(name: str, arguments: dict[str, Any], allowed: set[str]) -> ToolResult:
        try:
            resolve(name)
        except UnknownToolError:
            # Never persist caller-controlled names or reveal filtered registrations.
            if settings is not None:
                await audit_discovery_denial(settings, "unknown", "unknown", "Unknown tool")
            raise
        tier = summaries[name]["tier"]
        if tier not in allowed:
            reason = "Tool tier not permitted by this call"
            if settings is not None:
                await audit_discovery_denial(settings, name, tier, reason)
            raise PermissionError(reason)
        token = discovery_call.set(True)
        try:
            result: ToolResult = await execute_tool_call(catalog, name, arguments, mcp_result=True)
            return result
        except InvalidToolArguments:
            if settings is not None:
                await audit_discovery_denial(settings, name, tier, "Invalid arguments")
            raise
        finally:
            discovery_call.reset(token)

    # Some controller reads can write local files or refresh shared cache.
    # A single client approval must not override their intentionally absent hints.
    safe_to_hint = all(
        tool.annotations and tool.annotations.readOnlyHint
        for name, tool in tools.items()
        if summaries[name]["tier"] == "read"
    )

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True) if safe_to_hint else None)
    async def call_read_tool(name: str, arguments: dict[str, Any]) -> ToolResult:
        """Call a read-tier tool with the arguments from describe_tool."""
        return await dispatch(name, arguments, {"read"})

    if not read_only:

        @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True))
        async def call_write_tool(name: str, arguments: dict[str, Any]) -> ToolResult:
            """Call one write or destructive tool from the catalog by name.

            Use when `search_tools` reports the tier as ``write`` or ``destructive``. For
            read-tier tools use `call_read_tool` instead. Tools marked ``direct_only`` are
            refused here and need ``UNIFI_TOOL_MODE=direct``. Read `describe_tool` first for
            the arguments.

            Side effects: changes whatever the named tool changes, including live network
            configuration. Most of these tools need confirm=True inside ``arguments``, and
            many accept dry_run=True for a preview.

            Returns the named tool's own result.

            Args:
                name: Exact tool name from `search_tools`, for example ``restart_device``
                arguments: The named tool's arguments, as shown by `describe_tool`
            """
            return await dispatch(name, arguments, {"write", "destructive"})
