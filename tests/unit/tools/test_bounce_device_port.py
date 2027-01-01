"""Port bounce through the registry and real client with an in-memory controller."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastmcp import FastMCP

from src.config import Settings
from src.tool_registry import register_module_tools
from src.tools import port_profiles
from src.utils import ResourceNotFoundError, ValidationError

MAC = "aa:bb:cc:dd:ee:ff"
ID = "a" * 24
SITE_UUID = "00000000-0000-4000-8000-000000000001"
SAVED = {
    "port_idx": 3,
    "name": "desk",
    "poe_mode": "off",
    "native_networkconf_id": "vlan",
    "custom": [1, 2],
}
OTHER = {"port_idx": 2, "name": "other"}
ARGS = {"site_id": "default", "device_id": MAC, "port_idx": 3}


@pytest.fixture
def controller(monkeypatch):
    monkeypatch.setenv("UNIFI_API_KEY", "test-api-key")
    monkeypatch.setenv("UNIFI_API_TYPE", "local")
    monkeypatch.setenv("UNIFI_LOCAL_HOST", "192.168.2.1")
    switch = {
        "_id": ID,
        "type": "usw",
        "state": 1,
        "mac": MAC,
        "port_table": [{"port_idx": 3, "up": True, "is_uplink": False}],
        "port_overrides": [SAVED, OTHER],
    }
    c = SimpleNamespace(
        settings=Settings(),
        devices=[switch],
        switch=switch,
        writes=[],
        clients=[{"sw_mac": MAC, "sw_port": 3, "mac": f"00:11:22:33:44:0{i}"} for i in range(2)],
        requests=[],
    )
    c.fault = None
    c.before_device_read = lambda: None
    c.after_put = lambda: None
    c.reject = None
    monkeypatch.setattr("src.utils.verify.DEFAULT_DELAY_SECONDS", 0)

    async def send(self, request, **kwargs):
        path = request.url.path
        c.requests.append(path)
        if request.method == "PUT":
            assert path.endswith("/s/default/rest/device/" + ID)
            body = json.loads(request.content)
            assert list(body) == ["port_overrides"]
            c.writes.append(body["port_overrides"])
            if c.reject is not None:
                return httpx.Response(
                    c.reject, request=request, json={"meta": {"rc": "error", "msg": "private"}}
                )
            if len(c.writes) == 2 and c.fault == "restore":
                return httpx.Response(
                    200, request=request, json={"meta": {"rc": "error", "msg": "private"}}
                )
            if c.fault != "ignored":
                switch.update(json.loads(request.content))
                c.after_put()
            if len(c.writes) == 1:
                if c.fault in ("timeout", "timeout_stale"):
                    raise httpx.ReadTimeout("lost reply")
                if c.fault == "disconnect":
                    raise httpx.RemoteProtocolError("lost reply")
            data = []
        elif path.endswith("/stat/device"):
            c.before_device_read()
            if c.fault == "read_timeout":
                c.fault = None
                raise httpx.ReadTimeout("lost recovery read")
            if len(c.writes) == 1 and c.fault in ("stale", "timeout_stale"):
                if c.fault == "timeout_stale":
                    c.fault = None
                data = [{**switch, "port_overrides": [SAVED, OTHER]}]
            else:
                data = c.devices
        elif path.endswith("/stat/sta"):
            data = c.clients
        else:
            assert path.endswith("/sites"), path
            data = [{"internalReference": "default", "id": SITE_UUID}]
        return httpx.Response(200, request=request, json={"meta": {"rc": "ok"}, "data": data})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return c


@pytest.mark.parametrize("value", ["true", "YES", "1"])
async def test_direct_preview_strings(controller, value):
    result = await port_profiles.bounce_device_port(
        **ARGS, settings=controller.settings, dry_run=value
    )
    assert result["dry_run"] is True and not controller.writes


async def test_invalid_client_inventory_prevents_disable(controller):
    controller.clients = [None]
    with pytest.raises(ValidationError, match="Incomplete controller response"):
        await port_profiles.bounce_device_port(**ARGS, settings=controller.settings, confirm=True)
    assert not controller.writes


async def test_switch_not_found_prevents_disable(controller):
    controller.devices = []
    with pytest.raises(ResourceNotFoundError):
        await port_profiles.bounce_device_port(**ARGS, settings=controller.settings, confirm=True)
    assert not controller.writes


@pytest.mark.parametrize(
    "port, reason",
    [({"port_idx": 3}, "Cannot exclude an uplink"), ({"port_idx": 4}, "matching switch port")],
)
async def test_missing_port_or_uplink_evidence_prevents_disable(controller, port, reason):
    controller.switch["port_table"] = [port]
    with pytest.raises(ValidationError, match=reason):
        await port_profiles.bounce_device_port(**ARGS, settings=controller.settings, confirm=True)
    assert not controller.writes


async def test_replaced_switch_blocks_restore(controller):
    async def replace_switch(seconds):
        controller.switch["mac"] = "00:11:22:33:44:99"

    with patch("asyncio.sleep", side_effect=replace_switch):
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert len(controller.writes) == 1
    assert not result["restored"] and not result["success"]
    assert result["saved_override"] == SAVED


async def test_registered_preview(controller):
    server = FastMCP("test")
    assert "bounce_device_port" in register_module_tools(server, port_profiles, controller.settings)
    tool = await server.get_tool("bounce_device_port")
    result = (await tool.run({**ARGS, "dry_run": True})).structured_content
    assert result["up"] is True and result["port_idx"] == 3 and result["seconds"] == 10
    assert len(result["connected_macs"]) == 2 and result["warnings"]
    assert not controller.writes


async def test_site_uuid_translated_for_reads_and_writes(controller):
    with patch("asyncio.sleep", new_callable=AsyncMock):
        result = await port_profiles.bounce_device_port(
            **{**ARGS, "site_id": SITE_UUID}, settings=controller.settings, confirm=True
        )
    assert all("/s/default/" in path for path in controller.requests if not path.endswith("/sites"))
    assert result["success"] and len(controller.writes) == 2


@pytest.mark.parametrize("saved", [SAVED, None])
async def test_bounce(controller, saved):
    c = controller
    if not saved:
        c.switch["port_overrides"] = [OTHER]
    before = c.switch["port_overrides"]

    async def wait(seconds):
        assert seconds == 10
        assert len(c.writes) == 1
        assert {p["port_idx"]: p for p in c.writes[0]} == {
            2: OTHER,
            3: {**(saved or {"port_idx": 3}), "forward": "disabled"},
        }

    with patch("asyncio.sleep", side_effect=wait) as sleep:
        result = await port_profiles.bounce_device_port(**ARGS, settings=c.settings, confirm=True)
    sleep.assert_awaited_once_with(10)
    assert result["success"] and result["restored"]
    assert len(c.writes) == 2 and c.writes[-1] == before
    assert c.requests[-1].endswith("/stat/device")


@pytest.mark.parametrize(
    "port, extra, reason",
    [
        ({"is_uplink": True}, {}, "uplink"),
        ({}, {"uplink": {"port_idx": 3}}, "uplink"),
        ({}, {"downlink_table": [{"port_idx": 3}]}, "downstream"),
        ({"op_mode": "aggregate"}, {}, "aggregation"),
        ({}, {"link_aggregation_groups": [{"aggregate_members": [2, 3]}]}, "aggregation"),
        ({"aggregated_by": 2}, {}, "aggregation"),
        (
            {},
            {"port_overrides": [{"port_idx": 2, "aggregate_num_ports": 2, "op_mode": "aggregate"}]},
            "aggregation",
        ),
        ({"forward": "disabled"}, {}, "disabled"),
        ({}, {"port_overrides": [SAVED, SAVED]}, "Duplicate"),
        ({}, {"port_overrides": None}, "invalid"),
        ({}, {"type": "uap"}, "switch"),
    ],
)
async def test_refuse(controller, port, extra, reason):
    c = controller
    c.switch["port_table"][0].update(port)
    c.switch.update(extra)
    with pytest.raises(ValidationError, match=reason):
        await port_profiles.bounce_device_port(**ARGS, settings=c.settings, confirm=True)
    assert not c.writes


@pytest.mark.parametrize(
    "child",
    [
        {"uplink": {"uplink_mac": MAC, "uplink_remote_port": "3"}},
        {"uplink": {"uplink_mac": MAC, "uplink_remote_port": None}, "uplink_remote_port": 3},
        {"uplink": {"uplink_mac": MAC, "uplink_remote_port": 2}, "uplink_remote_port": 3},
        {"mac": "00:11:22:33:44:00"},
    ],
)
async def test_unifi_child(controller, child):
    controller.devices.append(child)
    with pytest.raises(ValidationError, match="downstream"):
        await port_profiles.bounce_device_port(**ARGS, settings=controller.settings, confirm=True)
    assert not controller.writes


@pytest.mark.parametrize(
    "changes", [{}, {"mac": "00:11:22:33:44:99"}, {"_id": "b" * 24, "mac": MAC.upper()}]
)
async def test_ambiguous_switch(controller, changes):
    controller.devices.append({**controller.switch, **changes})
    with (
        patch("asyncio.sleep", new_callable=AsyncMock),
        pytest.raises(ValidationError, match="identity"),
    ):
        await port_profiles.bounce_device_port(**ARGS, settings=controller.settings, confirm=True)
    assert not controller.writes


@pytest.mark.parametrize("fault", ["timeout", "disconnect", "ignored", "restore"])
async def test_write_failures(controller, fault):
    c = controller
    c.fault = fault
    with patch("asyncio.sleep", new_callable=AsyncMock):
        result = await port_profiles.bounce_device_port(**ARGS, settings=c.settings, confirm=True)
    assert not result["success"] and "private" not in str(result)
    if fault == "restore":
        assert not result["restored"] and result["saved_override"] == SAVED
        assert "may still be disabled" in result["error"]
        assert c.requests[-1].endswith(ID) and "rejected" in result["error"]
    else:
        assert c.switch["port_overrides"] == [SAVED, OTHER]
    assert len(c.writes) == (1 if fault == "ignored" else 2)


@pytest.mark.parametrize("status", [200, 400, 403])
async def test_disable_rejection_is_definitive(controller, status):
    controller.reject = status
    result = await port_profiles.bounce_device_port(
        **ARGS, settings=controller.settings, confirm=True
    )
    assert not result["success"] and result["applied"] is False
    assert "rejected" in result["error"] and "private" not in str(result)
    assert "saved_override" not in result and "may still" not in result["error"]
    assert len(controller.writes) == 1 and controller.requests[-1].endswith(ID)


@pytest.mark.parametrize(
    "echo", [{"portconf_id": "default"}, {"forward": "customize", "enabled": False}]
)
async def test_normalized_target_and_unrelated_edits(controller, echo):
    def normalize():
        target, other = controller.switch["port_overrides"]
        if len(controller.writes) == 1:
            target.update(echo)
            other["name"] = "during disable"
        else:
            target["enabled"] = True
            other["name"] = "during restore"

    controller.after_put = normalize
    with patch("asyncio.sleep", new_callable=AsyncMock) as sleep:
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert result["success"] and result["restored"]
    sleep.assert_awaited_once_with(10)
    assert controller.writes[-1] == [SAVED, {**OTHER, "name": "during disable"}]


@pytest.mark.parametrize("fault", [None, "timeout"])
@pytest.mark.parametrize(
    "edit",
    [
        {"name": "other"},
        {"native_networkconf_id": "other"},
        {"portconf_id": "other"},
        {"forward": "all"},
    ],
)
async def test_target_conflict_before_first_echo(controller, fault, edit):
    def edit_target():
        if len(controller.writes) == 1:
            controller.switch["port_overrides"][0].update(edit)

    controller.after_put = edit_target
    controller.fault = fault
    with patch("asyncio.sleep", new_callable=AsyncMock) as sleep:
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert not result["success"] and not result["restored"]
    assert len(controller.writes) == 1 and result["saved_override"] == SAVED
    sleep.assert_not_called()


@pytest.mark.parametrize("edit", [{"native_networkconf_id": "new"}, {"poe_mode": "auto"}])
async def test_added_settings_block_restore_confirmation(controller, edit):
    saved = {"port_idx": 3, "name": "original"}
    controller.switch["port_overrides"] = [saved, OTHER]

    def edit_restore():
        if len(controller.writes) == 2:
            controller.switch["port_overrides"][0].update(edit)

    controller.after_put = edit_restore
    with patch("asyncio.sleep", new_callable=AsyncMock):
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert not result["success"] and not result["restored"]
    assert len(controller.writes) == 2 and result["saved_override"] == saved


async def test_conflicting_first_echo_cannot_be_undone_by_stale_reads(controller):
    reads = 0

    def out_of_order_echo():
        nonlocal reads
        if len(controller.writes) == 1:
            reads += 1
            controller.switch["port_overrides"][0]["name"] = (
                "edited" if reads == 1 else SAVED["name"]
            )

    controller.before_device_read = out_of_order_echo
    with patch("asyncio.sleep", new_callable=AsyncMock) as sleep:
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert not result["success"] and not result["restored"]
    assert len(controller.writes) == 1 and reads == 1
    assert result["saved_override"] == SAVED
    sleep.assert_not_called()


async def test_normalized_forward_during_hold(controller):
    async def normalize(seconds):
        controller.switch["port_overrides"][0].update(forward="customize", enabled=False)

    with patch("asyncio.sleep", side_effect=normalize):
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert result["success"] and controller.writes[-1] == [SAVED, OTHER]


async def test_second_bounce_on_same_switch_is_refused(controller):
    controller.switch["port_table"].append({"port_idx": 2, "is_uplink": False})

    async def overlap(seconds):
        with (
            patch("asyncio.sleep", new_callable=AsyncMock),
            pytest.raises(ValidationError, match="in progress"),
        ):
            await port_profiles.bounce_device_port(
                **{**ARGS, "port_idx": 2}, settings=controller.settings, confirm=True
            )

    with patch("asyncio.sleep", side_effect=overlap):
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert result["success"] and len(controller.writes) == 2


async def test_replaced_before_disable(controller):
    def replace():
        if sum(p.endswith("/stat/device") for p in controller.requests) == 2:
            controller.switch["mac"] = "00:11:22:33:44:99"

    controller.before_device_read = replace
    with pytest.raises(ValidationError, match="identity"):
        await port_profiles.bounce_device_port(**ARGS, settings=controller.settings, confirm=True)
    assert not controller.writes


@pytest.mark.parametrize("fault", ["timeout", "disabled", "vlan", "missing"])
async def test_restore_verification(controller, fault):
    def on_restore():
        if len(controller.writes) != 2:
            return
        rows = controller.switch["port_overrides"]
        if fault == "timeout":
            raise httpx.ReadTimeout("reply lost")
        if fault == "disabled":
            rows[0]["enabled"] = False
        if fault == "vlan":
            del rows[0]["native_networkconf_id"]
        if fault == "missing":
            rows.pop(0)

    controller.after_put = on_restore
    with patch("asyncio.sleep", new_callable=AsyncMock):
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert result["restored"] is (fault == "timeout")
    assert len(controller.writes) == 2


async def test_fresh_snapshot_preserves_edits(controller):
    edited = [{**SAVED, "name": "updated"}, {**OTHER, "name": "new"}]

    def edit():
        if (
            not controller.writes
            and len([p for p in controller.requests if p.endswith("/stat/device")]) == 2
        ):
            controller.switch["port_overrides"] = edited

    controller.before_device_read = edit
    with patch("asyncio.sleep", new_callable=AsyncMock):
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert result["success"]
    assert controller.writes == [[{**edited[0], "forward": "disabled"}, edited[1]], edited]


@pytest.mark.parametrize("change", [{"is_uplink": True}, {"lag_member": True}, {"port_idx": 4}])
async def test_edge_rechecked_before_disable(controller, change):
    def edit():
        if sum(p.endswith("/stat/device") for p in controller.requests) == 2:
            controller.switch["port_table"][0].update(change)

    controller.before_device_read = edit
    with patch("asyncio.sleep", new_callable=AsyncMock), pytest.raises(ValidationError):
        await port_profiles.bounce_device_port(**ARGS, settings=controller.settings, confirm=True)
    assert not controller.writes


async def test_timeout_then_stale_read_restores_once(controller):
    controller.fault = "timeout_stale"
    result = await port_profiles.bounce_device_port(
        **ARGS, settings=controller.settings, confirm=True
    )
    assert not result["success"] and result["restored"]
    assert controller.writes == [[{**SAVED, "forward": "disabled"}, OTHER], [SAVED, OTHER]]


async def test_cancel_restores_and_preserves_other_edit(controller):
    c = controller

    async def interrupt(seconds):
        c.switch["port_overrides"][1]["name"] = "changed"
        raise asyncio.CancelledError

    with patch("asyncio.sleep", side_effect=interrupt), pytest.raises(asyncio.CancelledError):
        await port_profiles.bounce_device_port(**ARGS, settings=c.settings, confirm=True)
    assert c.switch["port_overrides"] == [SAVED, {**OTHER, "name": "changed"}]


@pytest.mark.parametrize(
    "changes",
    [{"mac": "00:11:22:33:44:99"}, {"_id": "b" * 24, "mac": MAC.upper()}],
    ids=["duplicate_id", "duplicate_mac"],
)
async def test_ambiguous_identity_during_hold(controller, changes):
    async def duplicate(seconds):
        controller.devices.append({**controller.switch, **changes})

    with patch("asyncio.sleep", side_effect=duplicate):
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert len(controller.writes) == 1
    assert not result["success"] and not result["restored"]
    assert result["saved_override"] == SAVED


async def test_concurrent_target_change(controller):
    c = controller

    async def edit_target(seconds):
        c.switch["port_overrides"][0]["name"] = "changed"

    with patch("asyncio.sleep", side_effect=edit_target):
        result = await port_profiles.bounce_device_port(**ARGS, settings=c.settings, confirm=True)
    assert not result["restored"] and result["saved_override"] == SAVED
    assert len(c.writes) == 1


@pytest.mark.parametrize(
    "arguments",
    [{"confirm": "false"}, {"seconds": 0}, {"seconds": 61}, {"port_idx": False}, {"port_idx": 0}],
)
async def test_invalid(controller, arguments):
    with pytest.raises(ValidationError):
        await port_profiles.bounce_device_port(
            **{**ARGS, "confirm": True, **arguments}, settings=controller.settings
        )
    assert not controller.requests


@pytest.mark.parametrize("value", ["true ", "on", "maybe", ""])
async def test_direct_ambiguous_preview_never_writes(controller, value):
    with (
        patch("asyncio.sleep", new_callable=AsyncMock),
        pytest.raises(ValidationError, match="dry_run"),
    ):
        await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True, dry_run=value
        )
    assert not controller.requests


@pytest.mark.parametrize(
    "idx, table",
    [
        (1, [{"port_idx": True, "is_uplink": False}]),
        (3, [{"port_idx": 3, "is_uplink": False}, {"port_idx": "3", "is_uplink": True}]),
        (3, [{"port_idx": 3.0, "is_uplink": False}]),
        (3, [{"port_idx": 3, "is_uplink": False}, {"port_idx": 3, "is_uplink": True}]),
    ],
)
async def test_malformed_port_table_never_writes(controller, idx, table):
    controller.switch["port_table"] = table
    with (
        patch("asyncio.sleep", new_callable=AsyncMock),
        pytest.raises(ValidationError, match="port"),
    ):
        await port_profiles.bounce_device_port(
            **{**ARGS, "port_idx": idx}, settings=controller.settings, confirm=True
        )
    assert not controller.writes


async def test_registry_gates(controller):
    server = FastMCP("test")
    names = register_module_tools(
        server, port_profiles, controller.settings.model_copy(update={"read_only": True})
    )
    assert "get_device_port_overrides" in names and "bounce_device_port" not in names
    server = FastMCP("write")
    register_module_tools(server, port_profiles, controller.settings)
    tool = await server.get_tool("bounce_device_port")
    with pytest.raises(ValidationError):
        await tool.run(ARGS)
    assert not controller.requests
    with patch("asyncio.sleep", new_callable=AsyncMock):
        result = await tool.run({**ARGS, "confirm": True})
    assert result.structured_content["success"] and len(controller.writes) == 2


async def test_stale_disable_readback_returns_recovery_record(controller):
    controller.fault = "stale"
    result = await port_profiles.bounce_device_port(
        **ARGS, settings=controller.settings, confirm=True
    )
    assert not result["success"] and not result["restored"]
    assert result["saved_override"] == SAVED


async def test_card_preview(controller):
    from src.a2a.agent_card import _example_call_payload

    server = FastMCP("test")
    register_module_tools(server, port_profiles, controller.settings)
    tool = await server.get_tool("bounce_device_port")
    args = _example_call_payload(tool)["arguments"]
    assert args["dry_run"] and not args["confirm"]
    controller.switch["_id"] = args["device_id"]
    controller.switch["port_table"][0]["port_idx"] = args["port_idx"]
    assert (await tool.run(args)).structured_content["dry_run"]
    assert not controller.writes


async def test_retry_transient_recovery_read(controller):
    async def expire(seconds):
        if seconds:
            controller.fault = "read_timeout"

    with patch("asyncio.sleep", side_effect=expire):
        result = await port_profiles.bounce_device_port(
            **ARGS, settings=controller.settings, confirm=True
        )
    assert result["restored"] and controller.writes[-1] == [SAVED, OTHER]
