"""IPv6 configuration of gateway-managed networks (issue #381).

Response shapes follow the Network 11.1.61 OpenAPI schema. They are synthetic:
nothing here proves how a real controller stores or advertises the settings.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.config import Settings
from src.tools import integration_api
from src.utils.exceptions import ValidationError

SITE_UUID = "88f7af54-98f8-306a-a1c7-c9349722b1f6"
NETWORK_ID = "7b1f0a52-2f8e-4d6b-9f57-0c3c6c1f2a10"
WAN_ID = "0d3a6c0e-5a53-4d0f-8b44-3f4b7f0a9d21"
NETWORK_PATH = f"/proxy/network/integration/v1/sites/{SITE_UUID}/networks/{NETWORK_ID}"

DELEGATED_IPV6: dict[str, Any] = {
    "interfaceType": "PREFIX_DELEGATION",
    "prefixDelegationWanInterfaceId": WAN_ID,
    "clientAddressAssignment": {"slaacEnabled": True},
    "routerAdvertisement": {"priority": "HIGH"},
    "dnsServerIpAddressesOverride": ["2001:db8::53", "2001:db8::54"],
}
STATIC_IPV6: dict[str, Any] = {
    "interfaceType": "STATIC",
    "hostIpAddress": "2001:db8:10::1",
    "prefixLength": 64,
    "clientAddressAssignment": {
        "slaacEnabled": False,
        "dhcpConfiguration": {
            "ipAddressSuffixRange": {"start": "::2", "stop": "::7d1"},
            "leaseTimeSeconds": 86400,
        },
    },
    "routerAdvertisement": {"priority": "MEDIUM"},
    "additionalHostIpSubnets": ["fd00:10::1/64"],
}


def _network(ipv6: dict[str, Any] | None) -> dict[str, Any]:
    """Build a gateway-managed network record, without the IPv6 key when unset."""
    record: dict[str, Any] = {
        "management": "GATEWAY",
        "id": NETWORK_ID,
        "name": "LAN",
        "enabled": True,
        "vlanId": 10,
        "default": False,
        "metadata": {"origin": "USER_DEFINED"},
        "dhcpGuarding": {"trustedDhcpServerIpAddresses": ["192.0.2.1"]},
        "isolationEnabled": False,
        "cellularBackupEnabled": True,
        "internetAccessEnabled": True,
        "mdnsForwardingEnabled": True,
        "zoneId": "c1d1cf5f-7f0e-4d53-9c4b-5b8c5c8a2f11",
        "ipv4Configuration": {
            "autoScaleEnabled": False,
            "hostIpAddress": "192.0.2.1",
            "prefixLength": 24,
            "dhcpConfiguration": {
                "mode": "SERVER",
                "ipAddressRange": {"start": "192.0.2.10", "stop": "192.0.2.200"},
                "leaseTimeSeconds": 86400,
                "pingConflictDetectionEnabled": True,
                "dnsServerIpAddressesOverride": ["192.0.2.53"],
            },
        },
    }
    if ipv6 is not None:
        record["ipv6Configuration"] = copy.deepcopy(ipv6)
    return record


@pytest.fixture
def local_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Real settings, so the asserted path is the one sent to a gateway."""
    monkeypatch.setenv("UNIFI_API_KEY", "test-api-key")
    monkeypatch.setenv("UNIFI_API_TYPE", "local")
    monkeypatch.setenv("UNIFI_LOCAL_HOST", "192.0.2.1")
    return Settings()


@pytest.fixture
def client() -> Iterator[AsyncMock]:
    """Controller client whose PUT answers with the record it was sent."""
    mock = AsyncMock()
    mock.resolve_site_id = AsyncMock(return_value=SITE_UUID)
    mock.put = AsyncMock(
        side_effect=lambda _path, json_data: {
            **copy.deepcopy(json_data),
            "id": NETWORK_ID,
            "default": False,
            "metadata": {"origin": "USER_DEFINED"},
        }
    )
    mock.__aenter__ = AsyncMock(return_value=mock)
    mock.__aexit__ = AsyncMock(return_value=False)
    with patch.object(integration_api, "UniFiClient", return_value=mock) as client_class:
        mock.client_class = client_class
        yield mock


# ---------------------------------------------------------------------------
# get_integration_network
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ipv6",
    [
        pytest.param(DELEGATED_IPV6, id="delegated-slaac-dns-override"),
        pytest.param(STATIC_IPV6, id="static-dhcpv6"),
    ],
)
async def test_get_returns_the_whole_ipv6_configuration(
    local_settings: Settings, client: AsyncMock, ipv6: dict[str, Any]
) -> None:
    client.get = AsyncMock(return_value=_network(ipv6))

    result = await integration_api.get_integration_network("default", NETWORK_ID, local_settings)

    client.get.assert_awaited_once_with(NETWORK_PATH)
    assert result == _network(ipv6)


async def test_get_network_without_ipv6_does_not_invent_a_configuration(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(None))

    result = await integration_api.get_integration_network("default", NETWORK_ID, local_settings)

    assert "ipv6Configuration" not in result
    assert result["ipv4Configuration"]["hostIpAddress"] == "192.0.2.1"


async def test_get_refuses_an_id_that_leaves_the_networks_path(
    local_settings: Settings, client: AsyncMock
) -> None:
    with pytest.raises(ValidationError):
        await integration_api.get_integration_network("default", "../clients", local_settings)

    client.client_class.assert_not_called()


# ---------------------------------------------------------------------------
# update_integration_network_ipv6
# ---------------------------------------------------------------------------


async def _update(settings: Settings, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("confirm", True)
    return await integration_api.update_integration_network_ipv6(
        "default", NETWORK_ID, settings, **kwargs
    )


def _sent(client: AsyncMock) -> dict[str, Any]:
    client.put.assert_awaited_once()
    assert client.put.await_args.args == (NETWORK_PATH,)
    body: dict[str, Any] = client.put.await_args.kwargs["json_data"]
    return body


def _writable(record: dict[str, Any]) -> dict[str, Any]:
    """Drop the fields the update schema does not have."""
    return {k: v for k, v in record.items() if k not in {"id", "default", "metadata"}}


async def test_update_changes_dns_and_keeps_every_other_setting(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))

    result = await _update(
        local_settings,
        ipv6_configuration={"dnsServerIpAddressesOverride": ["2001:DB8:0::99"]},
    )

    expected = {**DELEGATED_IPV6, "dnsServerIpAddressesOverride": ["2001:db8::99"]}
    assert _sent(client) == _writable(_network(expected))
    assert result["ipv6Configuration"] == expected
    assert "warnings" not in result


async def test_update_keeps_settings_this_server_does_not_know(
    local_settings: Settings, client: AsyncMock
) -> None:
    record = _network({**DELEGATED_IPV6, "futureIpv6Setting": 1})
    record["futureNetworkSetting"] = {"a": None}
    client.get = AsyncMock(return_value=record)

    await _update(local_settings, ipv6_configuration={"routerAdvertisement": {"priority": "LOW"}})

    sent = _sent(client)
    assert sent["futureNetworkSetting"] == {"a": None}
    assert sent["ipv6Configuration"]["futureIpv6Setting"] == 1
    assert sent["ipv6Configuration"]["routerAdvertisement"] == {"priority": "LOW"}


async def test_update_merges_nested_dhcpv6_settings(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(STATIC_IPV6))

    await _update(
        local_settings,
        ipv6_configuration={
            "clientAddressAssignment": {"dhcpConfiguration": {"leaseTimeSeconds": 3600}}
        },
    )

    assert _sent(client)["ipv6Configuration"]["clientAddressAssignment"] == {
        "slaacEnabled": False,
        "dhcpConfiguration": {
            "ipAddressSuffixRange": {"start": "::2", "stop": "::7d1"},
            "leaseTimeSeconds": 3600,
        },
    }


async def test_update_null_clears_one_optional_setting(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))

    await _update(local_settings, ipv6_configuration={"dnsServerIpAddressesOverride": None})

    expected = {k: v for k, v in DELEGATED_IPV6.items() if k != "dnsServerIpAddressesOverride"}
    assert _sent(client)["ipv6Configuration"] == expected


async def test_update_configures_a_network_without_ipv6(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(None))

    await _update(local_settings, ipv6_configuration=STATIC_IPV6)

    assert _sent(client) == _writable(_network(STATIC_IPV6))


async def test_update_switching_interface_type_drops_the_old_prefix_source(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(STATIC_IPV6))

    await _update(
        local_settings,
        ipv6_configuration={
            "interfaceType": "PREFIX_DELEGATION",
            "prefixDelegationWanInterfaceId": WAN_ID,
        },
    )

    sent = _sent(client)["ipv6Configuration"]
    assert sent["prefixDelegationWanInterfaceId"] == WAN_ID
    assert "hostIpAddress" not in sent
    assert "prefixLength" not in sent
    assert sent["clientAddressAssignment"] == STATIC_IPV6["clientAddressAssignment"]


@pytest.mark.parametrize("flag", [True, "true"])
async def test_disable_removes_only_ipv6(
    local_settings: Settings, client: AsyncMock, flag: bool | str
) -> None:
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))

    await _update(local_settings, disable_ipv6=flag)

    assert _sent(client) == _writable(_network(None))


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({}, id="omitted"),
        pytest.param({"ipv6_configuration": None}, id="null"),
        pytest.param({"ipv6_configuration": {}}, id="empty"),
        pytest.param({"disable_ipv6": "false"}, id="disable-false"),
        pytest.param({"ipv6_configuration": DELEGATED_IPV6, "disable_ipv6": True}, id="both"),
        pytest.param({"ipv6_configuration": {}, "disable_ipv6": True}, id="empty-and-disable"),
    ],
)
async def test_ambiguous_input_never_disables_ipv6(
    local_settings: Settings, client: AsyncMock, kwargs: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError, match="disable_ipv6"):
        await _update(local_settings, **kwargs)

    client.client_class.assert_not_called()


@pytest.mark.parametrize(
    ("patch_value", "field"),
    [
        ({"dnsServers": ["2001:db8::1"]}, "dnsServers"),
        ({"dnsServerIpAddressesOverride": ["192.0.2.53"]}, "dnsServerIpAddressesOverride"),
        ({"dnsServerIpAddressesOverride": ["fe80::1%eth0"]}, "dnsServerIpAddressesOverride"),
        ({"dnsServerIpAddressesOverride": []}, "dnsServerIpAddressesOverride"),
        ({"dnsServerIpAddressesOverride": ["::1"] * 5}, "dnsServerIpAddressesOverride"),
        ({"additionalHostIpSubnets": ["fd00::1"]}, "additionalHostIpSubnets"),
        ({"additionalHostIpSubnets": ["fe80::1%eth0/64"]}, "additionalHostIpSubnets"),
        ({"routerAdvertisement": {"priority": "URGENT"}}, "routerAdvertisement.priority"),
        ({"prefixLength": 63}, "prefixLength"),
        ({"hostIpAddress": "2001:db8::1/64"}, "hostIpAddress"),
        (
            {
                "clientAddressAssignment": {
                    "dhcpConfiguration": {"ipAddressSuffixRange": {"start": "192.0.2.10"}}
                }
            },
            "ipAddressSuffixRange.start",
        ),
        ({"interfaceType": None}, "interfaceType"),
        ({"interfaceType": "NONE"}, "interfaceType"),
        ({"prefixDelegationWanInterfaceId": "wan1"}, "prefixDelegationWanInterfaceId"),
        ({"interfaceType": "STATIC", "prefixDelegationWanInterfaceId": WAN_ID}, "STATIC"),
        (
            {"clientAddressAssignment": {"dhcpConfiguration": {"leaseTimeSeconds": -1}}},
            "clientAddressAssignment.dhcpConfiguration.leaseTimeSeconds",
        ),
    ],
)
async def test_invalid_values_are_refused_even_in_a_dry_run(
    local_settings: Settings, client: AsyncMock, patch_value: dict[str, Any], field: str
) -> None:
    with pytest.raises(ValidationError, match=field):
        await _update(local_settings, ipv6_configuration=patch_value, confirm=False, dry_run=True)

    client.client_class.assert_not_called()


@pytest.mark.parametrize(
    ("stored", "patch_value", "message"),
    [
        pytest.param(
            None,
            {"dnsServerIpAddressesOverride": ["2001:db8::1"]},
            "interfaceType",
            id="new-config-incomplete",
        ),
        pytest.param(
            DELEGATED_IPV6,
            {"interfaceType": "STATIC"},
            "hostIpAddress",
            id="switch-without-prefix",
        ),
        pytest.param(
            DELEGATED_IPV6,
            {"clientAddressAssignment": {"slaacEnabled": False}},
            "SLAAC",
            id="no-addressing-left",
        ),
        pytest.param(
            DELEGATED_IPV6,
            {"clientAddressAssignment": {"dhcpConfiguration": {"leaseTimeSeconds": 60}}},
            "ipAddressSuffixRange",
            id="dhcpv6-without-range",
        ),
        pytest.param(
            DELEGATED_IPV6,
            {"prefixLength": 64},
            "PREFIX_DELEGATION",
            id="static-field-on-delegated",
        ),
        pytest.param(
            STATIC_IPV6,
            {"clientAddressAssignment": None},
            "clientAddressAssignment",
            id="required-object-cleared",
        ),
    ],
)
async def test_invalid_result_is_refused_before_the_write(
    local_settings: Settings,
    client: AsyncMock,
    stored: dict[str, Any] | None,
    patch_value: dict[str, Any],
    message: str,
) -> None:
    client.get = AsyncMock(return_value=_network(stored))

    with pytest.raises(ValidationError, match=message):
        await _update(local_settings, ipv6_configuration=patch_value)

    client.put.assert_not_awaited()


@pytest.mark.parametrize("management", ["SWITCH", "UNMANAGED"])
async def test_update_refuses_networks_the_gateway_does_not_manage(
    local_settings: Settings, client: AsyncMock, management: str
) -> None:
    client.get = AsyncMock(return_value={**_network(None), "management": management})

    with pytest.raises(ValidationError, match=management):
        await _update(local_settings, disable_ipv6=True)

    client.put.assert_not_awaited()


@pytest.mark.parametrize("suffix", ["::1000", "1000", "0:0:0:1000"])
async def test_dhcpv6_suffix_is_sent_as_written(
    local_settings: Settings, client: AsyncMock, suffix: str
) -> None:
    """The schema does not define the suffix format, so only nonsense is refused."""
    client.get = AsyncMock(return_value=_network(STATIC_IPV6))

    await _update(
        local_settings,
        ipv6_configuration={
            "clientAddressAssignment": {
                "dhcpConfiguration": {"ipAddressSuffixRange": {"stop": suffix}}
            }
        },
    )

    assignment = _sent(client)["ipv6Configuration"]["clientAddressAssignment"]
    assert assignment["dhcpConfiguration"]["ipAddressSuffixRange"] == {
        "start": "::2",
        "stop": suffix,
    }


async def test_update_refuses_a_record_without_management(
    local_settings: Settings, client: AsyncMock
) -> None:
    record = _network(None)
    del record["management"]
    client.get = AsyncMock(return_value=record)

    with pytest.raises(ValidationError, match="did not report"):
        await _update(local_settings, disable_ipv6=True)

    client.put.assert_not_awaited()


async def test_update_refuses_a_record_without_ipv4(
    local_settings: Settings, client: AsyncMock
) -> None:
    """Older firmware omits fields; writing that record back could erase them."""
    record = _network(None)
    del record["ipv4Configuration"]
    client.get = AsyncMock(return_value=record)

    with pytest.raises(ValidationError, match="ipv4Configuration"):
        await _update(local_settings, ipv6_configuration=STATIC_IPV6)

    client.put.assert_not_awaited()


@pytest.mark.parametrize("confirm", [False, "false"])
async def test_update_needs_confirmation(
    local_settings: Settings, client: AsyncMock, confirm: bool | str
) -> None:
    with pytest.raises(ValidationError, match="confirm"):
        await _update(local_settings, disable_ipv6=True, confirm=confirm)

    client.client_class.assert_not_called()


@pytest.mark.parametrize(
    ("kwargs", "change"),
    [
        (
            {"ipv6_configuration": {"dnsServerIpAddressesOverride": None}},
            {"dnsServerIpAddressesOverride": None},
        ),
        ({"disable_ipv6": True}, None),
    ],
)
async def test_dry_run_reports_the_change_without_contacting_the_controller(
    local_settings: Settings,
    client: AsyncMock,
    kwargs: dict[str, Any],
    change: dict[str, Any] | None,
) -> None:
    result = await _update(local_settings, confirm=False, dry_run="true", **kwargs)

    assert result["dry_run"] is True
    assert result["changes"] == {"ipv6Configuration": change}
    client.client_class.assert_not_called()


async def test_update_warns_when_the_controller_stored_something_else(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))
    client.put = AsyncMock(return_value=_network(DELEGATED_IPV6))

    result = await _update(
        local_settings, ipv6_configuration={"routerAdvertisement": {"priority": "LOW"}}
    )

    assert result["ipv6Configuration"] == DELEGATED_IPV6
    assert "routerAdvertisement" in result["warnings"][0]
    assert "dnsServerIpAddressesOverride" not in result["warnings"][0]


async def test_disable_warns_when_ipv6_is_still_configured(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))
    client.put = AsyncMock(return_value=_network(DELEGATED_IPV6))

    result = await _update(local_settings, disable_ipv6=True)

    assert "still" in result["warnings"][0]


async def test_update_warns_when_a_cleared_setting_is_still_stored(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))
    client.put = AsyncMock(return_value=_network(DELEGATED_IPV6))

    result = await _update(
        local_settings, ipv6_configuration={"dnsServerIpAddressesOverride": None}
    )

    assert "dnsServerIpAddressesOverride" in result["warnings"][0]


async def test_update_accepts_null_for_a_cleared_setting(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))
    client.put = AsyncMock(
        return_value=_network({**DELEGATED_IPV6, "dnsServerIpAddressesOverride": None})
    )

    result = await _update(
        local_settings, ipv6_configuration={"dnsServerIpAddressesOverride": None}
    )

    assert "warnings" not in result


async def test_update_succeeds_when_the_reply_is_a_partial_record(
    local_settings: Settings, client: AsyncMock
) -> None:
    """The write was applied, so an incomplete reply must not look like a failure."""
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))
    client.put = AsyncMock(return_value={"id": NETWORK_ID})

    result = await _update(local_settings, disable_ipv6=True)

    assert result["id"] == NETWORK_ID
    assert "get_integration_network" in result["warnings"][0]


async def test_disable_dry_run_says_the_settings_are_removed(
    local_settings: Settings, client: AsyncMock
) -> None:
    result = await _update(local_settings, disable_ipv6=True, confirm=False, dry_run=True)

    assert result["disable_ipv6"] is True
    assert "removes the whole IPv6 configuration" in result["note"]
    assert "merged" not in result["note"]


async def test_update_reports_an_empty_reply_as_unverified(
    local_settings: Settings, client: AsyncMock
) -> None:
    client.get = AsyncMock(return_value=_network(DELEGATED_IPV6))
    client.put = AsyncMock(return_value={})

    result = await _update(local_settings, disable_ipv6=True)

    assert result["id"] == NETWORK_ID
    assert "get_integration_network" in result["warnings"][0]


async def test_update_refuses_cloud_modes(
    local_settings: Settings, client: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("UNIFI_API_TYPE", "cloud-v1")

    with pytest.raises(NotImplementedError, match="local"):
        await _update(Settings(), disable_ipv6=True)

    client.client_class.assert_not_called()
