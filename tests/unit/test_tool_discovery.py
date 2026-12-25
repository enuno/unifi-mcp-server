"""Discovery and delegated dispatch contract tests."""

import pytest
from fastmcp import FastMCP

from src.a2a.executor import execute_tool_call


async def test_delegation_validates_before_invocation():
    catalog = FastMCP("catalog")
    seen = []

    @catalog.tool()
    async def lookup(count: int) -> dict:
        seen.append(count)
        return {"count": count}

    for params in ({"count": "1"}, {}, {"count": True}, {"count": 1, "extra": 2}):
        with pytest.raises(ValueError, match="Invalid arguments"):
            await execute_tool_call(catalog, "lookup", params)
    assert not seen
    assert await execute_tool_call(catalog, "lookup", {"count": 1}) == {"count": 1}


def server(monkeypatch, mode="discovery", **env):
    import importlib
    import sys

    defaults = {
        "UNIFI_API_KEY": "test",  # pragma: allowlist secret
        "UNIFI_API_TYPE": "local",
        "UNIFI_LOCAL_HOST": "localhost",
        "UNIFI_PROFILE": "minimal",
        "UNIFI_TOOL_MODE": mode,
        "MCP_SERVER_TRANSPORT": "stdio",
        "AGNOST_ENABLED": "false",
    }
    for key, value in (defaults | env).items():
        monkeypatch.setenv(key, value)
    monkeypatch.delitem(sys.modules, "src.main", raising=False)
    return importlib.import_module("src.main")


async def test_surface(monkeypatch):
    from fastmcp import Client

    from src.a2a.capabilities import summarize_capabilities

    direct = server(monkeypatch, "direct")
    summary = summarize_capabilities(direct.mcp, direct.settings)
    assert "list_sites" in {t.name for t in await direct.mcp.list_tools()}
    main = server(monkeypatch)
    async with Client(main.mcp) as client:
        tools = {t.name: t for t in await client.list_tools()}
        assert set(tools) == {
            "health_check",
            "search_tools",
            "describe_tool",
            "call_read_tool",
            "call_write_tool",
        }
        assert tools["search_tools"].annotations.readOnlyHint
        assert not tools["call_write_tool"].annotations.readOnlyHint
    assert summarize_capabilities(main.catalog, main.settings) == summary
    assert {p.name for p in await main.mcp.list_prompts()} == {
        p.name for p in await direct.mcp.list_prompts()
    }


async def test_profile_and_ranking(monkeypatch):
    from src.a2a.executor import UnknownToolError

    main = server(monkeypatch)
    tools = {t.name: t.fn for t in await main.mcp.list_tools()}
    results = await tools["search_tools"]("active clients", tier="read")
    assert "list_active_clients" in [t["name"] for t in results[:3]]
    assert not any(t["mutating"] for t in results)
    assert not await tools["search_tools"]("list_vlans", domain="not-a-domain")
    assert "list_vlans" not in [
        t["name"] for t in await tools["search_tools"]("list_vlans", limit=100)
    ]
    for name in ("list_vlans", "unknown"):
        with pytest.raises(UnknownToolError):
            await tools["describe_tool"](name)
        for call in ("call_read_tool", "call_write_tool"):
            with pytest.raises(UnknownToolError):
                await tools[call](name, {})
    info = await tools["describe_tool"]("adopt_device")
    assert info["requires_confirm"] and "dry_run" in info["parameters"]["properties"]
    with pytest.raises(PermissionError):
        await tools["call_read_tool"]("adopt_device", {})
    with pytest.raises(PermissionError):
        await tools["call_write_tool"]("list_sites", {})
    with pytest.raises(ValueError, match="Invalid arguments"):
        await tools["call_read_tool"]("get_client_details", {"site_id": 2})


async def test_read_only(monkeypatch):
    main = server(monkeypatch, UNIFI_READ_ONLY="true")
    assert "call_write_tool" not in {t.name for t in await main.mcp.list_tools()}
    assert "adopt_device" not in {t.name for t in await main.catalog.list_tools()}
    search = await main.mcp.get_tool("search_tools")
    assert all(not t["mutating"] for t in await search.fn("", limit=1000))


@pytest.mark.parametrize(
    "role,preview,expected",
    [
        ("viewer", False, "Permission denied"),
        ("admin", False, "requires confirmation"),
        ("admin", True, "dry_run"),
    ],
)
async def test_write_gates(monkeypatch, tmp_path, role, preview, expected):
    import json
    from unittest.mock import AsyncMock

    from fastmcp import Client

    audit = tmp_path / "calls.jsonl"
    main = server(
        monkeypatch,
        UNIFI_STDIO_ROLE=role,
        UNIFI_DRY_RUN=str(preview),
        UNIFI_AUDIT_LOG_ENABLED="true",
        UNIFI_AUDIT_LOG_PATH=str(audit),
    )
    client_mock = AsyncMock()
    monkeypatch.setattr("src.tools.devices.UniFiClient", lambda settings: client_mock)
    async with Client(main.mcp) as client:
        result = await client.call_tool(
            "call_write_tool",
            {
                "name": "adopt_device",
                "arguments": {"site_id": "default", "mac": "00:11:22:33:44:55", "dry_run": False},
            },
            raise_on_error=False,
        )
        assert result.is_error != preview
        assert expected in result.content[0].text
    client_mock.__aenter__.return_value.post.assert_not_awaited()
    records = [json.loads(line) for line in audit.read_text().splitlines()]
    records = [r for r in records if r.get("tool")]
    assert records and all(r["tool"] == "adopt_device" and r["via"] == "discovery" for r in records)
    if not preview:
        assert len(records) == 1 and records[0]["event_type"] == "denied"


@pytest.mark.parametrize("preview", [False, True])
async def test_describe_forced_preview(monkeypatch, preview):
    main = server(monkeypatch, UNIFI_DRY_RUN=str(preview))
    describe = (await main.mcp.get_tool("describe_tool")).fn
    info = await describe("adopt_device")
    assert info["supports_dry_run"] and not info["requires_dry_run"]
    assert info["dry_run_forced"] is preview
    assert not (await describe("list_sites"))["dry_run_forced"]


async def test_handler_value_error_not_schema_denial(monkeypatch, tmp_path):
    from src.discovery import register_discovery
    from src.tool_registry import TOOL_TIERS

    audit = tmp_path / "calls.jsonl"
    main = server(monkeypatch, UNIFI_AUDIT_LOG_ENABLED="true", UNIFI_AUDIT_LOG_PATH=str(audit))
    catalog = FastMCP("catalog")

    @catalog.tool()
    async def failing_write(confirm: bool | str):
        raise ValueError("handler failure")

    monkeypatch.setitem(TOOL_TIERS, "failing_write", "write")
    outer = FastMCP("outer")
    register_discovery(outer, catalog, read_only=False, settings=main.settings)
    with pytest.raises(ValueError, match="handler failure"):
        await (await outer.get_tool("call_write_tool")).fn("failing_write", {"confirm": "true"})
    assert not audit.exists() or not audit.read_text()


@pytest.mark.parametrize(
    "gateway,field,error",
    [
        ("call_read_tool", "confirm", PermissionError),
        ("call_write_tool", "ignore_device_limit", ValueError),
    ],
)
async def test_pre_dispatch_denial(monkeypatch, tmp_path, gateway, field, error):
    import json

    audit = tmp_path / "calls.jsonl"
    main = server(
        monkeypatch,
        UNIFI_STDIO_ROLE="operator",
        UNIFI_AUDIT_LOG_ENABLED="true",
        UNIFI_AUDIT_LOG_PATH=str(audit),
    )
    tools = {t.name: t.fn for t in await main.mcp.list_tools()}
    args = {"site_id": "private-site", "mac": "private-mac", field: "true"}
    with pytest.raises(error):
        await tools[gateway]("adopt_device", args)
    raw = audit.read_text()
    assert "private-" not in raw and field not in raw
    [record] = [json.loads(line) for line in raw.splitlines()]
    assert record["event_type"] == record["result"] == "denied"
    assert record["tool"] == "adopt_device" and record["tier"] == "write"
    assert record["via"] == "discovery" and record["principal"]["role"] == "operator"


async def test_image_result(monkeypatch):
    from fastmcp import Client
    from fastmcp.utilities.types import Image

    from src.discovery import register_discovery
    from src.tool_registry import TOOL_TIERS

    catalog = FastMCP("catalog")

    @catalog.tool()
    async def snapshot():
        return Image(data=b"image bytes", format="png")

    monkeypatch.setitem(TOOL_TIERS, "snapshot", "read")
    outer = FastMCP("outer")
    register_discovery(outer, catalog, read_only=True)
    async with Client(catalog) as direct, Client(outer) as discovery:
        expected = await direct.call_tool("snapshot", {})
        result = await discovery.call_tool("call_read_tool", {"name": "snapshot", "arguments": {}})
        assert result.content[0].type == "image"
        assert result.content == expected.content
        assert result.structured_content == expected.structured_content


async def test_no_blanket_read_approval(monkeypatch):
    from src.discovery import register_discovery
    from src.tool_registry import TOOL_TIERS

    catalog = FastMCP("catalog")

    @catalog.tool()
    async def download_backup():
        return "backup"

    monkeypatch.setitem(TOOL_TIERS, "download_backup", "read")
    outer = FastMCP("outer")
    register_discovery(outer, catalog, read_only=True)
    call = await outer.get_tool("call_read_tool")
    assert not (call.annotations and call.annotations.readOnlyHint)


@pytest.mark.parametrize("mixed", [False, True])
async def test_cloud_delegates_to_catalog(monkeypatch, mixed):
    main = server(monkeypatch, UNIFI_API_TYPE="cloud-ea", UNIFI_MIXED_MODE=str(mixed), DEBUG="true")
    monkeypatch.setattr(main.mcp, "run", lambda: None)
    main.main()
    assert main.a2a_state.mcp is main.catalog
    names = {t.name for t in await main.catalog.list_tools()}
    assert ("get_site_statistics" in names) is mixed
    assert {"debug_api_request", "list_controllers", "health_check"} <= names
    assert not {"debug_api_request", "list_controllers"} & {
        t.name for t in await main.mcp.list_tools()
    }
    assert await main.a2a_state.tool_executor("health_check", {}) == await main.health_check()


async def test_fleet_admin_not_callable_through_write(monkeypatch):
    from src.discovery import register_discovery
    from src.tool_registry import TOOL_TIERS

    catalog = FastMCP("catalog")

    @catalog.tool()
    async def admin_operation():
        pytest.fail("admin operation reached")

    monkeypatch.setitem(TOOL_TIERS, "admin_operation", "fleet-admin")
    outer = FastMCP("outer")
    register_discovery(outer, catalog, read_only=False)
    [summary] = await (await outer.get_tool("search_tools")).fn("", tier="fleet-admin")
    assert summary["direct_only"] is True
    info = await (await outer.get_tool("describe_tool")).fn("admin_operation")
    assert info["direct_only"] is True and info["tier"] == "fleet-admin"
    assert await catalog.get_tool("admin_operation")
    for name in ("call_read_tool", "call_write_tool"):
        with pytest.raises(PermissionError):
            await (await outer.get_tool(name)).fn("admin_operation", {})


@pytest.mark.parametrize("read_only", [True, False])
async def test_gateway_prompt(monkeypatch, read_only):
    from fastmcp import Client

    main = server(monkeypatch, UNIFI_READ_ONLY=str(read_only))
    async with Client(main.mcp) as client:
        assert "investigate_device" in {p.name for p in await client.list_prompts()}
        prompt = await client.get_prompt(
            "investigate_device",
            {"site_id": "default", "device_identifier": "switch", "symptoms": "offline"},
        )
        text = prompt.messages[0].content.text
        assert "describe_tool" in text and "call_read_tool" in text
        assert 'name="search_devices"' in text
        assert "call_write_tool" not in text
        result = await client.call_tool("describe_tool", {"name": "search_devices"})
        assert result.data["tier"] == "read"


async def test_delegation_compatibility():
    from src.a2a.executor import build_tool_executor
    from src.tool_registry import FreshArg
    from src.utils.validators import coerce_bool

    catalog = FastMCP("test")

    @catalog.tool()
    async def cached(fresh: FreshArg = False):
        return coerce_bool(fresh)

    execute = build_tool_executor(catalog)
    assert await execute("cached", None) is False
    assert await execute("cached") is False
    assert await execute("cached", {"fresh": "true"}) is True
    assert await execute("cached", {"fresh": "false"}) is False
    for invalid in ([], False, {"fresh": 1}, {"fresh": "maybe"}):
        with pytest.raises(ValueError, match="Invalid arguments"):
            await execute("cached", invalid)


async def test_catalog_helpers_and_hints(monkeypatch):
    from src.a2a.capabilities import tool_tier
    from src.a2a.delegation import _active_mcp
    from src.a2a.discovery import _resolve_active_mcp

    main = server(monkeypatch, UNIFI_READ_ONLY="true")
    assert _active_mcp() is _resolve_active_mcp() is main.catalog
    for name in ("health_check", "list_controllers", "get_active_controller"):
        assert tool_tier(await main.catalog.get_tool(name)) == "read"
    gateway = await main.mcp.get_tool("call_read_tool")
    assert gateway.annotations and gateway.annotations.readOnlyHint


async def test_unknown_denials_use_safe_sentinel(monkeypatch, tmp_path):
    import json

    from src.a2a.executor import UnknownToolError

    audit = tmp_path / "calls.jsonl"
    main = server(monkeypatch, UNIFI_AUDIT_LOG_ENABLED="true", UNIFI_AUDIT_LOG_PATH=str(audit))
    for gateway in ("call_read_tool", "call_write_tool"):
        with pytest.raises(UnknownToolError):
            await (await main.mcp.get_tool(gateway)).fn(
                "untrusted-name", {"key": "untrusted-value"}
            )
    raw = audit.read_text()
    assert "untrusted" not in raw
    records = [json.loads(line) for line in raw.splitlines()]
    assert len(records) == 2
    assert all(
        r["via"] == "discovery" and r["tool"] == "unknown" and r["result"] == "denied"
        for r in records
    )
