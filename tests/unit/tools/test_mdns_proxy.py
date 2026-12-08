"""Tests for the read-only derived mDNS view and per-network state."""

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


def _network(internal_id: str, external_id: str, enabled: bool, name: str) -> dict[str, object]:
    return {
        "_id": internal_id,
        "external_id": external_id,
        "name": name,
        "mdns_enabled": enabled,
    }


def _client(networks: list[dict[str, object]], setting: dict[str, object]) -> AsyncMock:
    client = AsyncMock()
    client.authenticate = AsyncMock()
    client._site_uuid_to_name = {}
    client.get = AsyncMock(
        side_effect=[
            {"meta": {"rc": "ok"}, "data": networks},
            {"meta": {"rc": "ok"}, "data": [setting]},
        ]
    )
    client.put = AsyncMock()
    client.post = AsyncMock()
    client.delete = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ([{"_id": "setting-1"}], [{"_id": "setting-1"}]),
        ({"data": [{"_id": "setting-1"}]}, [{"_id": "setting-1"}]),
        ({"data": {"_id": "setting-1"}}, [{"_id": "setting-1"}]),
        ({"_id": "setting-1"}, [{"_id": "setting-1"}]),
        ({"meta": {}, "data": [{"_id": "setting-1"}, "skip"]}, [{"_id": "setting-1"}]),
    ],
)
def test_extract_collection_accepts_supported_response_shapes(response, expected) -> None:
    from src.tools.mdns_proxy import _extract_collection

    assert _extract_collection(response, "mDNS settings") == expected


def test_extract_collection_rejects_non_collection_shape() -> None:
    from src.tools.mdns_proxy import _extract_collection

    with pytest.raises(ValidationError, match="Unexpected mDNS settings response shape"):
        _extract_collection("not-a-response", "mDNS settings")


@pytest.mark.asyncio
async def test_read_returns_derived_view_and_each_network_flag(local_settings: Settings) -> None:
    from src.tools.mdns_proxy import get_mdns_proxy_settings

    networks = [
        _network("network-i-1", "network-e-1", True, "Test Zone"),
        _network("network-i-2", "network-e-2", False, "Guest WiFi"),
    ]
    setting = {
        "_id": "setting-placeholder",
        "key": "mdns",
        "mode": "all",
        "enabled_for": "some",
        "enabled_for_network_ids": ["network-i-1"],
        "predefined_services": [{"name": "Built in", "port": 5353}],
        "custom_services": [{"name": "Test Service", "port": 5353}],
    }
    with patch("src.tools.mdns_proxy.UniFiClient") as mock_client:
        client = _client(networks, setting)
        mock_client.return_value = client

        result = await get_mdns_proxy_settings("default", local_settings)

    assert result["mode"] == "custom"
    assert result["network_ids"] == ["network-i-1"]
    assert [network["mdns_enabled"] for network in result["networks"]] == [True, False]
    assert [network["name"] for network in result["networks"]] == ["Test Zone", "Guest WiFi"]
    assert result["settings"] == setting
    assert client.get.await_args_list[0].args[0] == "/ea/sites/default/rest/networkconf"
    assert client.get.await_args_list[1].args[0] == "/proxy/network/api/s/default/rest/setting/mdns"
    client.put.assert_not_awaited()
    client.post.assert_not_awaited()
    client.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_unmapped_state_remains_readable_with_raw_setting(local_settings: Settings) -> None:
    from src.tools.mdns_proxy import get_mdns_proxy_settings

    networks = [_network("network-i", "network-e", True, "Test Zone")]
    setting = {
        "_id": "setting-placeholder",
        "key": "mdns",
        "mode": "all",
        "enabled_for": "all",
        "enabled_for_network_ids": ["stale-id"],
        "custom_services": [],
    }
    with patch("src.tools.mdns_proxy.UniFiClient") as mock_client:
        client = _client(networks, setting)
        mock_client.return_value = client

        result = await get_mdns_proxy_settings("default", local_settings)

    assert result["mode"] == "unknown"
    assert result["settings"] == setting
    assert result["networks"][0]["mdns_enabled"] is True


@pytest.mark.asyncio
async def test_network_without_boolean_flag_remains_visible(local_settings: Settings) -> None:
    from src.tools.mdns_proxy import get_mdns_proxy_settings

    networks: list[dict[str, object]] = [
        _network("network-i", "network-e", False, "Test Zone"),
        {"_id": "network-wan", "external_id": "wan-external", "name": "Test WAN"},
    ]
    setting = {
        "_id": "setting-placeholder",
        "key": "mdns",
        "mode": "all",
        "enabled_for": "all",
        "enabled_for_network_ids": [],
    }
    with patch("src.tools.mdns_proxy.UniFiClient") as mock_client:
        client = _client(networks, setting)
        mock_client.return_value = client

        result = await get_mdns_proxy_settings("default", local_settings)

    assert result["mode"] == "unknown"
    assert result["networks"][0]["mdns_enabled"] is False
    assert result["networks"][1]["mdns_enabled"] is None


@pytest.mark.asyncio
async def test_setting_read_uses_normalized_site_name(local_settings: Settings) -> None:
    from src.tools.mdns_proxy import get_mdns_proxy_settings

    setting = {"_id": "setting-placeholder", "key": "mdns", "mode": "all"}
    with patch("src.tools.mdns_proxy.UniFiClient") as mock_client:
        client = _client([_network("network-i", "network-e", True, "Test Zone")], setting)
        client._site_uuid_to_name = {"site-uuid": "site-name"}
        mock_client.return_value = client

        await get_mdns_proxy_settings("site-uuid", local_settings)

    client.authenticate.assert_awaited_once()
    assert (
        client.get.await_args_list[-1].args[0] == "/proxy/network/api/s/site-name/rest/setting/mdns"
    )
