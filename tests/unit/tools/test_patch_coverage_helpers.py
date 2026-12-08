"""Cover PR helper branches that codecov/patch still reports missing."""

from unittest.mock import AsyncMock, patch

import pytest

from src.config import Settings
from src.utils.exceptions import ResourceNotFoundError, ValidationError


@pytest.fixture
def local_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("UNIFI_API_KEY", "test-api-key")
    monkeypatch.setenv("UNIFI_API_TYPE", "local")
    monkeypatch.setenv("UNIFI_LOCAL_HOST", "192.0.2.10")
    return Settings()


def test_network_id_map_from_records_skips_unusable_shapes() -> None:
    from src.utils.network_ids import network_id_map_from_records

    mapping = network_id_map_from_records(
        {
            "_id": "internal-1",
            "external_id": "external-1",
        }
    )
    assert mapping == {"internal-1": "internal-1", "external-1": "internal-1"}
    assert network_id_map_from_records(["skip", {"name": "no-id"}]) == {}


@pytest.mark.asyncio
async def test_access_point_helpers_cover_empty_default_group_and_dict_data(
    local_settings: Settings,
) -> None:
    from src.utils.access_points import _default_ap_group_macs, resolve_ap_macs, response_items

    assert response_items({"data": {"type": "uap", "mac": "00:00:5e:00:53:01"}}) == [
        {"type": "uap", "mac": "00:00:5e:00:53:01"}
    ]

    client = AsyncMock()
    client.settings = local_settings
    client._site_uuid_to_name = {}
    client.get = AsyncMock(return_value=[{"_id": "other", "attr_hidden_id": "not-default"}])
    assert await _default_ap_group_macs(client, "default") == set()

    gateway = {
        "type": "ugw",
        "mac": "00:00:5e:00:53:99",
        "name": "Gateway AP",
    }
    with pytest.raises(ResourceNotFoundError, match="access point"):
        await resolve_ap_macs(client, "default", ["Gateway AP"], devices=[gateway])


def test_mdns_empty_setting_and_auto_off_modes() -> None:
    from src.tools.mdns_proxy import _extract_mdns_setting, _public_mdns_state

    with pytest.raises(ValidationError, match="did not contain a record"):
        _extract_mdns_setting({"data": []})

    networks = [
        {"_id": "n1", "external_id": "e1", "name": "LAN", "mdns_enabled": True},
        {"_id": "n2", "external_id": "e2", "name": "Guest", "mdns_enabled": True},
    ]
    auto = _public_mdns_state(
        {"mode": "all", "enabled_for": "all", "enabled_for_network_ids": []},
        networks,
        {"n1": "n1", "n2": "n2"},
    )
    assert auto["mode"] == "auto"

    off_networks = [
        {"_id": "n1", "external_id": "e1", "name": "LAN", "mdns_enabled": False},
    ]
    off = _public_mdns_state(
        {"mode": "all", "enabled_for": "none", "enabled_for_network_ids": []},
        off_networks,
        {"n1": "n1"},
    )
    assert off["mode"] == "off"


def test_client_user_items_and_lock_payload_errors() -> None:
    from src.tools.client_management import _client_ap_lock_wire_update, _client_user_items

    assert _client_user_items([{"mac": "aa:bb:cc:00:00:01"}, "skip"]) == [
        {"mac": "aa:bb:cc:00:00:01"}
    ]
    assert _client_user_items("nope") == []
    assert _client_user_items({"data": {"mac": "aa:bb:cc:00:00:01"}}) == [
        {"mac": "aa:bb:cc:00:00:01"}
    ]
    assert _client_user_items({"data": "nope"}) == []

    with pytest.raises(ValidationError, match="has no _id"):
        _client_ap_lock_wire_update(
            "default", {"mac": "aa:bb:cc:00:00:01"}, enabled=False, ap_mac=None
        )
    with pytest.raises(ValidationError, match="AP MAC is required"):
        _client_ap_lock_wire_update(
            "default",
            {"_id": "user-1", "mac": "aa:bb:cc:00:00:01"},
            enabled=True,
            ap_mac=None,
        )


@pytest.mark.asyncio
async def test_find_client_user_rejects_record_without_id(local_settings: Settings) -> None:
    from src.tools.client_management import _find_client_user

    client = AsyncMock()
    client.get = AsyncMock(return_value={"data": [{"mac": "aa:bb:cc:00:00:01"}]})
    with pytest.raises(ValidationError, match="has no _id"):
        await _find_client_user(client, "default", "aa:bb:cc:00:00:01")


@pytest.mark.asyncio
async def test_resolve_ap_device_none_paths(local_settings: Settings) -> None:
    from src.tools.client_management import _resolve_ap_device

    client = AsyncMock()
    assert await _resolve_ap_device(client, "default", None) is None
    client.get = AsyncMock(return_value={"data": [{"type": "uap", "mac": "00:00:5e:00:53:01"}]})
    with patch(
        "src.tools.client_management._resolve_ap_macs",
        AsyncMock(return_value=[]),
    ):
        assert await _resolve_ap_device(client, "default", "Office AP") is None


@pytest.mark.asyncio
async def test_set_client_ap_lock_rejects_blank_selector(local_settings: Settings) -> None:
    from src.tools.client_management import set_client_ap_lock

    with pytest.raises(ValidationError, match="cannot be empty"):
        await set_client_ap_lock(
            "default",
            "aa:bb:cc:00:00:01",
            "   ",
            local_settings,
            confirm=True,
            dry_run=True,
        )


def test_wifi_response_items_wraps_a_single_record() -> None:
    from src.tools.wifi import _response_items

    assert _response_items({"data": {"_id": "wlan-1", "name": "Test"}}) == [
        {"_id": "wlan-1", "name": "Test"}
    ]


@pytest.mark.asyncio
async def test_rollback_unidentified_ap_group_failure_paths(local_settings: Settings) -> None:
    from src.tools.wifi import ResourceNotFoundError as WifiNotFound
    from src.tools.wifi import _rollback_unidentified_ap_group

    client = AsyncMock()
    client._site_uuid_to_name = {}
    with patch("src.tools.wifi.poll_until", AsyncMock(return_value=(False, []))):
        assert (
            await _rollback_unidentified_ap_group(
                client, local_settings, "default", "group", ["00:00:5e:00:53:01"]
            )
            is False
        )

    with patch(
        "src.tools.wifi.poll_until",
        AsyncMock(return_value=(True, [{"name": "group"}])),
    ):
        assert (
            await _rollback_unidentified_ap_group(
                client, local_settings, "default", "group", ["00:00:5e:00:53:01"]
            )
            is False
        )

    client.delete = AsyncMock(side_effect=WifiNotFound("ap group", "group-1"))
    with patch(
        "src.tools.wifi.poll_until",
        AsyncMock(return_value=(True, [{"_id": "group-1", "name": "group"}])),
    ):
        assert (
            await _rollback_unidentified_ap_group(
                client, local_settings, "default", "group", ["00:00:5e:00:53:01"]
            )
            is True
        )


def test_port_profile_helper_error_paths() -> None:
    from src.tools.port_profiles import (
        _choose_native_network_profile,
        _existing_port_state,
        _index_port_profiles,
        _native_port_observed_state,
        _other_port_records_match,
        _safe_port_override_state,
    )

    assert _safe_port_override_state(None) is None
    assert _other_port_records_match([{"port_idx": 1}], []) is False
    matched, observed = _native_port_observed_state(None, [], 1, [], [], "profile-1", "network-1")
    assert matched is False
    assert observed["observed_state"]["device_found"] is False

    with pytest.raises(ValidationError, match="duplicate overrides"):
        _existing_port_state(
            {
                "port_overrides": [
                    {"port_idx": 2, "portconf_id": "a"},
                    {"port_idx": 2, "portconf_id": "b"},
                ]
            },
            2,
            {},
            True,
        )

    profiles = [
        {
            "_id": "profile-1",
            "name": "Access",
            "native_networkconf_id": "network-other",
            "tagged_vlan_mgmt": "block_all",
            "tagged_networkconf_ids": [],
        }
    ]
    by_id = _index_port_profiles(profiles)
    with pytest.raises(ValidationError, match="does not exist"):
        _choose_native_network_profile(profiles, by_id, "network-target", "missing", "default")
    with pytest.raises(ValidationError, match="No existing profile"):
        _choose_native_network_profile(profiles, by_id, "network-target", None, "default")
    rejected = [
        {
            "_id": "profile-2",
            "name": "Trunk",
            "native_networkconf_id": "network-target",
            "tagged_vlan_mgmt": "auto",
            "tagged_networkconf_ids": ["vlan-2"],
        }
    ]
    rejected_by_id = _index_port_profiles(rejected)
    with pytest.raises(ValidationError, match="Matching profiles were rejected"):
        _choose_native_network_profile(rejected, rejected_by_id, "network-target", None, "default")
    with pytest.raises(ValidationError, match="is not"):
        _choose_native_network_profile(
            rejected, rejected_by_id, "network-target", "profile-2", "default"
        )


@pytest.mark.asyncio
async def test_set_device_port_native_network_validates_inputs(
    local_settings: Settings,
) -> None:
    from src.tools.port_profiles import set_device_port_native_network

    with pytest.raises(ValidationError, match="Device ID cannot be empty"):
        await set_device_port_native_network(
            "default", "", 1, "network-1", local_settings, confirm=True, dry_run=True
        )
    with pytest.raises(ValidationError, match="positive"):
        await set_device_port_native_network(
            "default",
            "device-1",
            0,
            "network-1",
            local_settings,
            confirm=True,
            dry_run=True,
        )
    with pytest.raises(ValidationError, match="native_networkconf_id cannot be empty"):
        await set_device_port_native_network(
            "default", "device-1", 1, "", local_settings, confirm=True, dry_run=True
        )

    client = AsyncMock()
    client.authenticate = AsyncMock()
    client.get = AsyncMock(return_value={"data": []})
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    with patch("src.tools.port_profiles.UniFiClient", return_value=client):
        with pytest.raises(ResourceNotFoundError, match="device"):
            await set_device_port_native_network(
                "default",
                "device-missing",
                1,
                "network-1",
                local_settings,
                confirm=True,
                dry_run=True,
            )


@pytest.mark.asyncio
async def test_firewall_helpers_cover_empty_and_invalid_inputs(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_policies import (
        _resolve_policy_network_lists,
        _validate_connection_state_options,
        _validated_policy_action,
    )
    from src.tools.firewall_zones import _resolve_network_uuid

    assert await _resolve_policy_network_lists(AsyncMock(), "default", None, None) == (
        None,
        None,
    )
    assert _validated_policy_action(None) is None
    assert _validated_policy_action("allow") == "ALLOW"
    with pytest.raises(ValueError, match="Invalid action"):
        _validated_policy_action("drop")
    with pytest.raises(ValueError, match="connection_state_type"):
        _validate_connection_state_options(None, ["ESTABLISHED"])

    client = AsyncMock()
    client.get = AsyncMock(return_value={"data": {"_id": "mongo-1", "external_id": "uuid-1"}})
    resolved = await _resolve_network_uuid(
        client,
        local_settings,
        "default",
        "mongo-1",
        require_existing=True,
    )
    assert resolved == "uuid-1"


@pytest.mark.asyncio
async def test_restore_wlan_without_id_records_failure() -> None:
    from src.tools.wifi import _restore_wlan_record

    errors: list[str] = []
    assert await _restore_wlan_record(AsyncMock(), None, True, errors) is False
    assert errors and "created WLAN ID unavailable" in errors[0]


def test_select_named_ap_group_reuses_mutable_unshared_group() -> None:
    from src.tools.wifi import _select_named_ap_group

    group = {
        "name": "Office",
        "_id": "group-1",
        "for_wlanconf": True,
        "attr_no_delete": False,
        "attr_hidden_id": None,
    }
    name, selected = _select_named_ap_group([group], "Office", "", [], None, [])
    assert name == "Office"
    assert selected == group


@pytest.mark.asyncio
async def test_verify_wlan_ap_group_rejects_non_dict_observation(
    local_settings: Settings,
) -> None:
    from src.tools.wifi import _verify_wlan_ap_group

    with patch(
        "src.tools.wifi.poll_until",
        AsyncMock(return_value=(True, {"step": "ok", "wlan": "not-a-dict"})),
    ):
        with pytest.raises(ValidationError, match="invalid state"):
            await _verify_wlan_ap_group(
                AsyncMock(), local_settings, "default", "wlan-1", "group-1", []
            )


def test_expected_other_port_record_keeps_unrelated_profile() -> None:
    from src.tools.port_profiles import _expected_other_port_record

    before = {"port_idx": 3, "name": "Uplink"}
    assert _expected_other_port_record(before, {"port_idx": 3, "portconf_id": "p1"}) == before


def test_wlan_payload_builders_set_iot_and_vlan_fields() -> None:
    from src.tools.wifi import (
        _append_group_rollback_detail,
        _build_create_wlan_data,
        _build_wlan_update_data,
    )

    created = _build_create_wlan_data(
        "Test",
        "open",
        None,
        True,
        False,
        False,
        False,
        "wpa2",
        "ccmp",
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        True,
        None,
        None,
    )
    assert created["b_supported"] is True
    assert created["no2ghz_oui"] is False

    changes = {
        "name": None,
        "security": None,
        "password": None,
        "enabled": None,
        "is_guest": None,
        "wpa_mode": None,
        "wpa_enc": None,
        "vlan_id": 20,
        "networkconf_id": None,
        "ap_group_ids": None,
        "ap_group_mode": None,
        "ap_names_or_macs": None,
        "wlan_bands": None,
        "optimize_iot_wifi_connectivity": True,
        "minrate_ng_enabled": None,
        "minrate_ng_data_rate_kbps": None,
        "hide_ssid": None,
        "client_isolation": None,
        "roaming_assistant_enabled": None,
        "roaming_assistant_rssi": None,
        "roaming_assistant_6e_enabled": None,
        "roaming_assistant_6e_rssi": None,
        "fast_roaming_enabled": None,
        "bss_transition": None,
    }
    updated = _build_wlan_update_data({"name": "Test"}, changes, "")
    assert updated["vlan"] == 20
    assert updated["vlan_enabled"] is True
    assert updated["optimize_iot_wifi_connectivity"] is True
    assert updated["b_supported"] is True

    errors: list[str] = []
    _append_group_rollback_detail("update_wlan", False, errors)
    assert errors and "group is missing" in errors[0]


@pytest.mark.asyncio
async def test_prepare_scoped_ap_group_wraps_lookup_errors(local_settings: Settings) -> None:
    from src.tools.wifi import _prepare_scoped_ap_group

    client = AsyncMock()
    with patch("src.tools.wifi._resolve_ap_macs", AsyncMock(return_value=["00:00:5e:00:53:01"])):
        with patch("src.tools.wifi._prepare_ap_group", AsyncMock(side_effect=RuntimeError("boom"))):
            with pytest.raises(ValidationError, match="AP group lookup failed"):
                await _prepare_scoped_ap_group(
                    client,
                    local_settings,
                    "default",
                    "create_wlan",
                    "Office",
                    ["Office AP"],
                    [],
                )
