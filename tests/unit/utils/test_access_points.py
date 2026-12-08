"""Tests for AP selector resolution shared by WiFi and client tools."""

from unittest.mock import AsyncMock

import pytest

from src.config import Settings
from src.utils.access_points import ap_connection_state, resolve_ap_macs
from src.utils.exceptions import ResourceNotFoundError, ValidationError


@pytest.fixture
def local_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("UNIFI_API_KEY", "test-api-key")
    monkeypatch.setenv("UNIFI_API_TYPE", "local")
    monkeypatch.setenv("UNIFI_LOCAL_HOST", "192.0.2.10")
    return Settings()


@pytest.mark.asyncio
@pytest.mark.parametrize("selector", ["Gateway AP", "00:00:5E:00:53:41"])
async def test_resolves_gateway_radio_from_default_ap_group(
    local_settings: Settings, selector: str
) -> None:
    gateway = {
        "_id": "device-gateway-1",
        "type": "ugw",
        "mac": "00:00:5e:00:53:41",
        "name": "Gateway AP",
        "radio_table": [{"radio": "na"}],
    }
    client = AsyncMock()
    client.settings = local_settings
    client._site_uuid_to_name = {"site-uuid": "default"}
    client.get = AsyncMock(
        return_value=[
            {
                "_id": "group-other",
                "device_macs": [gateway["mac"]],
                "attr_hidden_id": None,
            },
            {
                "_id": "group-all-aps",
                "device_macs": [gateway["mac"]],
                "attr_hidden_id": "default",
                "for_wlanconf": False,
            },
        ]
    )

    result = await resolve_ap_macs(client, "site-uuid", [selector], devices=[gateway])

    assert result == ["00:00:5e:00:53:41"]
    client.get.assert_awaited_once_with("/proxy/network/v2/api/site/default/apgroups")


@pytest.mark.asyncio
async def test_rejects_switch_not_listed_in_default_ap_group(local_settings: Settings) -> None:
    switch = {
        "_id": "device-switch-1",
        "type": "usw",
        "mac": "00:00:5e:00:53:42",
        "name": "Test Switch",
    }
    client = AsyncMock()
    client.settings = local_settings
    client._site_uuid_to_name = {}
    client.get = AsyncMock(
        return_value=[
            {
                "_id": "group-all-aps",
                "device_macs": ["00:00:5e:00:53:41"],
                "attr_hidden_id": "default",
            }
        ]
    )

    with pytest.raises(ResourceNotFoundError, match="access point"):
        await resolve_ap_macs(client, "default", ["Test Switch"], devices=[switch])


@pytest.mark.asyncio
async def test_group_read_failure_falls_back_to_uap_only(local_settings: Settings) -> None:
    uap = {
        "_id": "device-ap-1",
        "type": "uap",
        "mac": "00:00:5e:00:53:43",
        "name": "Test AP",
    }
    gateway = {
        "_id": "device-gateway-1",
        "type": "ugw",
        "mac": "00:00:5e:00:53:44",
        "name": "Gateway AP",
    }
    client = AsyncMock()
    client.settings = local_settings
    client._site_uuid_to_name = {}
    client.get = AsyncMock(side_effect=RuntimeError("mock group read failure"))

    assert await resolve_ap_macs(client, "default", ["Test AP"], devices=[uap]) == [
        "00:00:5e:00:53:43"
    ]
    with pytest.raises(ResourceNotFoundError, match="access point"):
        await resolve_ap_macs(client, "default", ["Gateway AP"], devices=[gateway])


@pytest.mark.asyncio
async def test_rejects_empty_ap_selector_list(local_settings: Settings) -> None:
    with pytest.raises(ValidationError, match="at least one access point"):
        await resolve_ap_macs(AsyncMock(), "default", [], devices=[])


@pytest.mark.asyncio
async def test_rejects_ambiguous_ap_name(local_settings: Settings) -> None:
    devices = [
        {"type": "uap", "mac": "00:00:5e:00:53:45", "name": "Office AP"},
        {"type": "uap", "mac": "00:00:5e:00:53:46", "name": "Office AP"},
    ]
    with pytest.raises(ValidationError, match="ambiguous"):
        await resolve_ap_macs(AsyncMock(), "default", ["Office AP"], devices=devices)


@pytest.mark.asyncio
async def test_rejects_selected_ap_without_mac(local_settings: Settings) -> None:
    devices = [{"type": "uap", "name": "Unaddressed AP"}]
    with pytest.raises(ValidationError, match="has no MAC address"):
        await resolve_ap_macs(AsyncMock(), "default", ["Unaddressed AP"], devices=devices)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (0, "disconnected"),
        (1, "connected"),
        (2, "pending"),
        (4, "upgrading"),
        (5, "provisioning"),
        (6, "heartbeat missed"),
        (7, "adopting"),
    ],
)
def test_ap_connection_state_names_each_device_state(code: int, expected: str) -> None:
    assert ap_connection_state({"state": code}) == expected


@pytest.mark.parametrize(
    ("device", "expected"),
    [
        ({}, "offline"),
        ({"state": None}, "offline"),
        ({"state": 99}, "offline"),
        ({"state": False}, "offline"),
        ({"state": "7"}, "adopting"),
        ({"state": "online"}, "connected"),
        ({"state": "heartbeat_missed"}, "heartbeat missed"),
        ({"state": "unknown-status"}, "offline"),
    ],
)
def test_ap_connection_state_handles_missing_and_textual_values(
    device: dict[str, object], expected: str
) -> None:
    assert ap_connection_state(device) == expected
