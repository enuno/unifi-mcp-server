"""Tests for changing one port's native network by assigning an existing profile."""

from unittest.mock import AsyncMock, patch

import pytest

from src.config import Settings
from src.utils.exceptions import ValidationError


@pytest.fixture
def local_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("UNIFI_API_KEY", "test-api-key")
    monkeypatch.setenv("UNIFI_API_TYPE", "local")
    monkeypatch.setenv("UNIFI_LOCAL_HOST", "192.0.2.10")
    return Settings()


def _client(get_responses: list[object]) -> AsyncMock:
    client = AsyncMock()
    client.is_authenticated = True
    client.get = AsyncMock(side_effect=get_responses)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


def _device(overrides: list[dict[str, object]]) -> dict[str, object]:
    return {"data": [{"_id": "device-1", "name": "Test Switch", "port_overrides": overrides}]}


def _profile(
    profile_id: str,
    name: str,
    *,
    native: str = "network-target",
    tagged_mgmt: str = "block_all",
    tagged_networks: list[str] | None = None,
) -> dict[str, object]:
    return {
        "_id": profile_id,
        "name": name,
        "native_networkconf_id": native,
        "tagged_vlan_mgmt": tagged_mgmt,
        "tagged_networkconf_ids": tagged_networks or [],
    }


@pytest.mark.asyncio
async def test_get_device_port_overrides_joins_profile_fields(local_settings: Settings) -> None:
    from src.tools.port_profiles import get_device_port_overrides

    device = _device(
        [
            {
                "port_idx": 2,
                "portconf_id": "profile-1",
                "name": "Test Port",
                "poe_mode": "auto",
                "op_mode": "switch",
            }
        ]
    )
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                device,
                {
                    "data": [
                        {
                            **_profile("profile-1", "Test Access"),
                            "excluded_networkconf_ids": ["network-excluded"],
                        }
                    ]
                },
            ]
        )
        mock_client.return_value = client

        result = await get_device_port_overrides("default", "device-1", local_settings)

    override = result["port_overrides"][0]
    assert override["port_idx"] == 2
    assert override["portconf_id"] == "profile-1"
    assert override["name"] == "Test Port"
    assert override["poe_mode"] == "auto"
    assert override["op_mode"] == "switch"
    assert override["profile_name"] == "Test Access"
    assert override["native_networkconf_id"] == "network-target"
    assert override["tagged_vlan_mgmt"] == "block_all"
    assert override["tagged_networkconf_ids"] == []
    assert override["excluded_networkconf_ids"] == ["network-excluded"]


@pytest.mark.asyncio
async def test_get_device_port_overrides_joins_effective_profiles_for_unoverridden_ports(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import get_device_port_overrides

    device = _device([])
    device["data"][0]["port_table"] = [
        {"port_idx": 1, "portconf_id": "effective-profile", "up": True}
    ]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                device,
                {
                    "data": [
                        {
                            **_profile(
                                "effective-profile",
                                "Test Access",
                                native="network-native",
                            ),
                            "tagged_networkconf_ids": ["network-tagged"],
                            "excluded_networkconf_ids": ["network-excluded"],
                            "poe_mode": "auto",
                        }
                    ]
                },
            ]
        )
        mock_client.return_value = client

        result = await get_device_port_overrides("default", "device-1", local_settings)

    port = result["port_table"][0]
    assert port["portconf_id"] == "effective-profile"
    assert port["effective_portconf_id"] == "effective-profile"
    assert port["profile_name"] == "Test Access"
    assert port["native_networkconf_id"] == "network-native"
    assert port["tagged_vlan_mgmt"] == "block_all"
    assert port["tagged_networkconf_ids"] == ["network-tagged"]
    assert port["excluded_networkconf_ids"] == ["network-excluded"]
    assert result["port_overrides"] == []


@pytest.mark.asyncio
async def test_native_network_dry_run_selects_explicit_profile_and_has_no_writes(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [
        {"port_idx": 1, "portconf_id": "old-profile", "name": "Uplink", "op_mode": "switch"},
        {"port_idx": 3, "portconf_id": "other-profile", "poe_mode": "off"},
    ]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {
                    "data": [
                        _profile("old-profile", "Old Profile", native="network-old"),
                        _profile("profile-a", "Access A"),
                        _profile("profile-b", "Access B"),
                    ]
                },
            ]
        )
        mock_client.return_value = client

        result = await set_device_port_native_network(
            site_id="default",
            device_id="device-1",
            port_idx=1,
            native_networkconf_id="network-target",
            settings=local_settings,
            portconf_id="profile-b",
            dry_run=True,
        )

    assert result["old_portconf_id"] == "old-profile"
    assert result["new_portconf_id"] == "profile-b"
    assert result["native_networkconf_id"] == "network-target"
    assert result["old_profile"]["name"] == "Old Profile"
    assert result["new_profile"] == {
        "portconf_id": "profile-b",
        "name": "Access B",
        "native_networkconf_id": "network-target",
        "tagged_vlan_mgmt": "block_all",
        "tagged_networkconf_ids": [],
        "poe_mode": None,
    }
    assert client.put.await_count == 0
    assert client.post.await_count == 0
    assert client.delete.await_count == 0


@pytest.mark.asyncio
async def test_native_network_ambiguous_profiles_list_candidates(local_settings: Settings) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device([]),
                {"data": [_profile("profile-a", "Access A"), _profile("profile-b", "Access B")]},
            ]
        )
        mock_client.return_value = client

        with pytest.raises(ValidationError) as exc:
            await set_device_port_native_network(
                "default",
                "device-1",
                1,
                "network-target",
                local_settings,
                dry_run=True,
                allow_tagged_loss=True,
            )

    assert "profile-a" in str(exc.value) and "Access A" in str(exc.value)
    assert "profile-b" in str(exc.value) and "Access B" in str(exc.value)
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_native_network_no_suitable_profile_explains_rejections(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device([]),
                {
                    "data": [
                        _profile(
                            "profile-custom",
                            "Tagged Access",
                            tagged_mgmt="custom",
                            tagged_networks=["network-tagged"],
                        )
                    ]
                },
            ]
        )
        mock_client.return_value = client

        with pytest.raises(ValidationError) as exc:
            await set_device_port_native_network(
                "default",
                "device-1",
                1,
                "network-target",
                local_settings,
                dry_run=True,
                allow_tagged_loss=True,
            )

    assert "profile-custom" in str(exc.value)
    assert "Tagged Access" in str(exc.value)
    assert "tagged_vlan_mgmt" in str(exc.value)
    assert "tagged_networkconf_ids" in str(exc.value)
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_native_network_explicit_profile_must_match_network(local_settings: Settings) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [_device([]), {"data": [_profile("profile-other", "Other", native="network-other")]}]
        )
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="profile-other.*network-other"):
            await set_device_port_native_network(
                "default",
                "device-1",
                1,
                "network-target",
                local_settings,
                portconf_id="profile-other",
                dry_run=True,
                allow_tagged_loss=True,
            )

    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_native_network_rejects_tagged_loss_unless_explicitly_allowed(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [{"port_idx": 1, "portconf_id": "old-profile", "name": "Uplink"}]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {
                    "data": [
                        _profile(
                            "old-profile",
                            "Tagged Old",
                            native="network-old",
                            tagged_mgmt="custom",
                            tagged_networks=["network-tagged"],
                        ),
                        _profile("profile-target", "Target Access"),
                    ]
                },
            ]
        )
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="allow_tagged_loss"):
            await set_device_port_native_network(
                "default",
                "device-1",
                1,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                dry_run=True,
            )

    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_native_network_checks_effective_profile_from_port_table(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    device = _device([])
    device["data"][0]["port_table"] = [{"port_idx": 1, "portconf_id": "effective-profile"}]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                device,
                {
                    "data": [
                        _profile(
                            "effective-profile",
                            "Auto Tagged",
                            native="network-old",
                            tagged_mgmt="auto",
                        ),
                        _profile("profile-target", "Target Access"),
                    ]
                },
            ]
        )
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="tagged_vlan_mgmt.*auto"):
            await set_device_port_native_network(
                "default",
                "device-1",
                1,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                dry_run=True,
            )

    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_native_network_unknown_effective_profile_requires_explicit_tagged_loss(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    device = _device([])
    device["data"][0]["port_table"] = [{"port_idx": 1}]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        profiles = {"data": [_profile("profile-target", "Target Access")]}
        client = _client([device, profiles, device, profiles])
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="unknown.*allow_tagged_loss"):
            await set_device_port_native_network(
                "default",
                "device-1",
                1,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                dry_run=True,
                allow_tagged_loss="false",
            )

        result = await set_device_port_native_network(
            "default",
            "device-1",
            1,
            "network-target",
            local_settings,
            portconf_id="profile-target",
            dry_run=True,
            allow_tagged_loss="true",
        )

    assert result["new_portconf_id"] == "profile-target"
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_native_network_requires_port_in_present_port_table(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    device = _device([])
    device["data"][0]["port_table"] = [{"port_idx": 1}]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client([device, {"data": [_profile("profile-target", "Target Access")]}])
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="port_idx 2.*not present"):
            await set_device_port_native_network(
                "default",
                "device-1",
                2,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                dry_run=True,
            )

    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_native_network_write_preserves_all_other_port_fields_and_verifies(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [
        {
            "port_idx": 1,
            "portconf_id": "old-profile",
            "name": "Uplink",
            "poe_mode": "off",
            "op_mode": "switch",
            "custom_flag": "preserve-me",
        },
        {"port_idx": 3, "portconf_id": "other-profile", "poe_mode": "auto", "name": "Desk"},
    ]
    expected = [{**existing[0], "portconf_id": "profile-target"}, existing[1]]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {
                    "data": [
                        _profile("old-profile", "Old", native="network-old"),
                        _profile("profile-target", "Target Access"),
                    ]
                },
                _device(expected),
                {"data": [_profile("profile-target", "Target Access")]},
            ]
        )
        mock_client.return_value = client

        result = await set_device_port_native_network(
            "default",
            "device-1",
            1,
            "network-target",
            local_settings,
            portconf_id="profile-target",
            confirm=True,
        )

    sent = client.put.await_args.kwargs["json_data"]
    assert sent["port_overrides"] == expected
    assert sent["port_overrides"][1] == existing[1]
    assert sent["port_overrides"][0] == {**existing[0], "portconf_id": "profile-target"}
    assert result["native_networkconf_id"] == "network-target"
    assert client.get.await_count == 4
    assert client.put.await_count == 1
    assert client.post.await_count == 0
    assert client.delete.await_count == 0


@pytest.mark.asyncio
async def test_native_network_retries_a_lagging_stat_device_readback(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [{"port_idx": 1, "portconf_id": "old-profile", "name": "Test Port"}]
    expected = [{**existing[0], "portconf_id": "profile-target"}]
    profiles_before = {
        "data": [
            _profile("old-profile", "Old", native="network-old"),
            _profile("profile-target", "Target Access"),
        ]
    }
    profiles_after = {"data": [_profile("profile-target", "Target Access")]}
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                profiles_before,
                _device(existing),
                profiles_before,
                _device(expected),
                profiles_after,
            ]
        )
        mock_client.return_value = client

        result = await set_device_port_native_network(
            "default",
            "device-1",
            1,
            "network-target",
            local_settings,
            portconf_id="profile-target",
            confirm=True,
        )

    assert result["native_networkconf_id"] == "network-target"
    assert client.get.await_count == 6


@pytest.mark.asyncio
async def test_native_network_readback_mismatch_reports_observed_port(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [{"port_idx": 2, "portconf_id": "old-profile", "name": "Desk"}]
    actual = [{"port_idx": 2, "portconf_id": "profile-other", "name": "Desk"}]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {
                    "data": [
                        _profile("old-profile", "Old", native="network-old"),
                        _profile("profile-target", "Target Access"),
                    ]
                },
                *[
                    item
                    for _ in range(6)
                    for item in (
                        _device(actual),
                        {
                            "data": [
                                _profile("old-profile", "Old", native="network-old"),
                                _profile("profile-target", "Target Access"),
                                _profile("profile-other", "Other", native="network-observed"),
                            ]
                        },
                    )
                ],
            ]
        )
        mock_client.return_value = client

        with pytest.raises(
            ValidationError,
            match="write was applied; state not rolled back.*network-observed",
        ):
            await set_device_port_native_network(
                "default",
                "device-1",
                2,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                confirm=True,
            )


@pytest.mark.asyncio
async def test_native_network_readback_allows_governed_keys_dropped_on_other_profile_port(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    governed = {
        "autoneg": True,
        "voice_networkconf_id": "",
        "forward": "native",
        "native_networkconf_id": "network-old",
        "tagged_vlan_mgmt": "block_all",
        "tagged_networkconf_ids": [],
        "excluded_networkconf_ids": [],
    }
    existing = [
        {"port_idx": 1, "portconf_id": "old-profile", "name": "Uplink", "poe_mode": "off"},
        {
            "port_idx": 3,
            "portconf_id": "other-profile",
            "name": "Desk",
            "poe_mode": "off",
            **governed,
        },
    ]
    actual = [
        {"port_idx": 1, "portconf_id": "profile-target", "name": "Uplink", "poe_mode": "off"},
        {key: value for key, value in existing[1].items() if key not in governed},
    ]
    target_profile = _profile("profile-target", "Target Access")
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {
                    "data": [
                        _profile("old-profile", "Old", native="network-old"),
                        _profile("other-profile", "Other", native="network-old"),
                        target_profile,
                    ]
                },
                *[item for _ in range(6) for item in (_device(actual), {"data": [target_profile]})],
            ]
        )
        mock_client.return_value = client
        result = await set_device_port_native_network(
            "default",
            "device-1",
            1,
            "network-target",
            local_settings,
            portconf_id="profile-target",
            confirm=True,
        )
    assert result["portconf_id"] == "profile-target"
    assert result["port_overrides"][1] == {
        "port_idx": 3,
        "portconf_id": "other-profile",
        "name": "Desk",
        "poe_mode": "off",
    }


@pytest.mark.asyncio
async def test_native_network_readback_detects_dropped_target_override_fields(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [
        {
            "port_idx": 2,
            "portconf_id": "old-profile",
            "name": "Desk",
            "poe_mode": "off",
            "op_mode": "switch",
        }
    ]
    actual = [{"port_idx": 2, "portconf_id": "profile-target", "name": "Desk"}]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {
                    "data": [
                        _profile("old-profile", "Old", native="network-old"),
                        _profile("profile-target", "Target Access"),
                    ]
                },
                *[
                    item
                    for _ in range(6)
                    for item in (
                        _device(actual),
                        {"data": [_profile("profile-target", "Target Access")]},
                    )
                ],
            ]
        )
        mock_client.return_value = client

        with pytest.raises(
            ValidationError,
            match="write was applied; state not rolled back.*observed",
        ):
            await set_device_port_native_network(
                "default",
                "device-1",
                2,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                confirm=True,
            )


@pytest.mark.asyncio
async def test_native_network_readback_allows_missing_profile_governed_fields(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [
        {
            "port_idx": 2,
            "portconf_id": "old-profile",
            "name": "Desk",
            "poe_mode": "off",
            "autoneg": True,
            "voice_networkconf_id": "",
            "forward": "native",
            "native_networkconf_id": "network-old",
            "tagged_vlan_mgmt": "block_all",
            "tagged_networkconf_ids": [],
            "excluded_networkconf_ids": [],
        }
    ]
    actual = [
        {
            "port_idx": 2,
            "portconf_id": "profile-target",
            "name": "Desk",
            "poe_mode": "off",
        }
    ]
    target_profile = _profile("profile-target", "Target Access")
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {"data": [_profile("old-profile", "Old", native="network-old"), target_profile]},
                *[
                    record
                    for _ in range(6)
                    for record in (_device(actual), {"data": [target_profile]})
                ],
            ]
        )
        mock_client.return_value = client

        result = await set_device_port_native_network(
            "default",
            "device-1",
            2,
            "network-target",
            local_settings,
            portconf_id="profile-target",
            confirm=True,
        )

    assert result["native_networkconf_id"] == "network-target"
    assert result["port_overrides"][0] == actual[0]
    assert client.put.await_count == 1


@pytest.mark.asyncio
async def test_native_network_readback_allows_full_override_replaced_by_profile(
    local_settings: Settings,
) -> None:
    """Live case: a port with a full override came back with only its own fields."""
    from src.tools.port_profiles import set_device_port_native_network

    existing = [
        {
            "port_idx": 2,
            "portconf_id": None,
            "name": "Port 2",
            "poe_mode": "off",
            "setting_preference": "auto",
            "port_security_enabled": False,
            "link_debounce_auto": True,
            "egress_rate_limit_kbps_enabled": False,
            "multicast_router_mode": "NONE",
            "stp_uplink": False,
            "stp_port_mode": True,
            "stp_edge_state": "auto",
            "isolation": False,
            "lldpmed_enabled": True,
            "dot1x_ctrl": "force_authorized",
            "dot1x_idle_timeout": 300,
            "autoneg": True,
            "forward": "all",
            "native_networkconf_id": "network-old",
            "tagged_vlan_mgmt": "auto",
        }
    ]
    actual = [{"port_idx": 2, "portconf_id": "profile-target", "name": "Port 2", "poe_mode": "off"}]
    target_profile = _profile("profile-target", "Target Access")
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {"data": [target_profile]},
                *[
                    record
                    for _ in range(6)
                    for record in (_device(actual), {"data": [target_profile]})
                ],
            ]
        )
        mock_client.return_value = client

        result = await set_device_port_native_network(
            "default",
            "device-1",
            2,
            "network-target",
            local_settings,
            portconf_id="profile-target",
            allow_tagged_loss=True,
            confirm=True,
        )

    assert result["native_networkconf_id"] == "network-target"
    assert result["port_overrides"][0] == actual[0]


@pytest.mark.asyncio
async def test_native_network_readback_still_rejects_changed_governed_value(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [
        {
            "port_idx": 2,
            "portconf_id": "old-profile",
            "name": "Desk",
            "poe_mode": "off",
            "autoneg": True,
        }
    ]
    actual = [{**existing[0], "portconf_id": "profile-target", "autoneg": False}]
    target_profile = _profile("profile-target", "Target Access")
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {"data": [_profile("old-profile", "Old", native="network-old"), target_profile]},
                *[
                    record
                    for _ in range(6)
                    for record in (_device(actual), {"data": [target_profile]})
                ],
            ]
        )
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="write was applied; state not rolled back"):
            await set_device_port_native_network(
                "default",
                "device-1",
                2,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                confirm=True,
            )


@pytest.mark.asyncio
@pytest.mark.parametrize("missing_key", ["poe_mode", "name"])
async def test_native_network_readback_rejects_missing_non_profile_target_fields(
    local_settings: Settings, missing_key: str
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [
        {
            "port_idx": 2,
            "portconf_id": "old-profile",
            "name": "Desk",
            "poe_mode": "off",
            "autoneg": True,
            "forward": "native",
            "native_networkconf_id": "network-old",
            "tagged_vlan_mgmt": "block_all",
        }
    ]
    observed_target = {
        key: value for key, value in existing[0].items() if key not in {"portconf_id", missing_key}
    }
    observed_target["portconf_id"] = "profile-target"
    actual = [observed_target]
    target_profile = _profile("profile-target", "Target Access")
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {"data": [_profile("old-profile", "Old", native="network-old"), target_profile]},
                *[
                    record
                    for _ in range(6)
                    for record in (_device(actual), {"data": [target_profile]})
                ],
            ]
        )
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="write was applied; state not rolled back"):
            await set_device_port_native_network(
                "default",
                "device-1",
                2,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                confirm=True,
            )

    assert client.put.await_count == 1


@pytest.mark.asyncio
async def test_native_network_readback_detects_other_port_changes(local_settings: Settings) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    existing = [
        {"port_idx": 1, "portconf_id": "old-profile", "name": "Uplink"},
        {"port_idx": 3, "portconf_id": "other-profile", "name": "Desk"},
    ]
    actual = [{**existing[0], "portconf_id": "profile-target"}, {**existing[1], "name": "Changed"}]
    with patch("src.tools.port_profiles.UniFiClient") as mock_client:
        client = _client(
            [
                _device(existing),
                {
                    "data": [
                        _profile("old-profile", "Old", native="network-old"),
                        _profile("profile-target", "Target Access"),
                    ]
                },
                *[
                    item
                    for _ in range(6)
                    for item in (
                        _device(actual),
                        {"data": [_profile("profile-target", "Target Access")]},
                    )
                ],
            ]
        )
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="other_port_overrides_changed.*3"):
            await set_device_port_native_network(
                "default",
                "device-1",
                1,
                "network-target",
                local_settings,
                portconf_id="profile-target",
                confirm=True,
            )
