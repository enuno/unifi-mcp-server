"""Network identifier validation for firewall zones and policies."""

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


@pytest.mark.asyncio
async def test_create_firewall_zone_dry_run_resolves_object_id(local_settings: Settings) -> None:
    from src.tools.firewall_zones import create_firewall_zone

    with patch("src.tools.firewall_zones.UniFiClient") as mock_client:
        client = AsyncMock()
        client.is_authenticated = True
        client.resolve_site_id = AsyncMock(return_value="site-uuid")
        client.get = AsyncMock(
            return_value={"data": [{"_id": "network-object-1", "external_id": "network-ext-1"}]}
        )
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        result = await create_firewall_zone(
            "default",
            "Test Zone",
            local_settings,
            network_ids=["network-object-1"],
            confirm=True,
            dry_run=True,
        )

    assert result["payload"]["networkIds"] == ["network-ext-1"]
    client.get.assert_awaited_once_with("/ea/sites/site-uuid/rest/networkconf")
    client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_firewall_zone_dry_run_rejects_unknown_external_id(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_zones import create_firewall_zone

    with patch("src.tools.firewall_zones.UniFiClient") as mock_client:
        client = AsyncMock()
        client.is_authenticated = True
        client.resolve_site_id = AsyncMock(return_value="site-uuid")
        client.get = AsyncMock(return_value={"data": []})
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        with pytest.raises(ValueError, match="Could not resolve network"):
            await create_firewall_zone(
                "default",
                "Test Zone",
                local_settings,
                network_ids=["network-ext-missing"],
                confirm=True,
                dry_run=True,
            )

    client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_firewall_zone_propagates_network_list_read_failure(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_zones import create_firewall_zone

    with patch("src.tools.firewall_zones.UniFiClient") as mock_client:
        client = AsyncMock()
        client.is_authenticated = True
        client.resolve_site_id = AsyncMock(return_value="site-uuid")
        client.get = AsyncMock(side_effect=RuntimeError("network list unavailable"))
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        with pytest.raises(RuntimeError, match="network list unavailable"):
            await create_firewall_zone(
                "default",
                "Test Zone",
                local_settings,
                network_ids=["network-ext-1"],
                confirm=True,
                dry_run=True,
            )

    client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_firewall_zone_rejects_network_without_external_id(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_zones import create_firewall_zone

    with patch("src.tools.firewall_zones.UniFiClient") as mock_client:
        client = AsyncMock()
        client.is_authenticated = True
        client.resolve_site_id = AsyncMock(return_value="site-uuid")
        client.get = AsyncMock(return_value={"data": [{"_id": "network-object-1"}]})
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        with pytest.raises(ValueError, match="Could not resolve network"):
            await create_firewall_zone(
                "default",
                "Test Zone",
                local_settings,
                network_ids=["network-object-1"],
                confirm=True,
                dry_run=True,
            )

    client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_firewall_zone_dry_run_rejects_unknown_network(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_zones import update_firewall_zone

    with patch("src.tools.firewall_zones.UniFiClient") as mock_client:
        client = AsyncMock()
        client.is_authenticated = True
        client.resolve_site_id = AsyncMock(return_value="site-uuid")
        client.get = AsyncMock(side_effect=[{"data": {"networkIds": []}}, {"data": []}])
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        with pytest.raises(ValueError, match="Could not resolve network"):
            await update_firewall_zone(
                "default",
                "zone-1",
                local_settings,
                network_ids=["network-missing"],
                confirm=True,
                dry_run=True,
            )

    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_firewall_zone_dry_run_resolves_object_id(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_zones import update_firewall_zone

    with patch("src.tools.firewall_zones.UniFiClient") as mock_client:
        client = AsyncMock()
        client.is_authenticated = True
        client.resolve_site_id = AsyncMock(return_value="site-uuid")
        client.get = AsyncMock(
            side_effect=[
                {"data": {"networkIds": ["old-external"]}},
                {"data": [{"_id": "network-object-1", "external_id": "network-ext-1"}]},
            ]
        )
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        result = await update_firewall_zone(
            "default",
            "zone-1",
            local_settings,
            network_ids=["network-object-1"],
            confirm=True,
            dry_run=True,
        )

    assert result["payload"]["networkIds"] == ["network-ext-1"]
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_firewall_zone_empty_network_list_clears_networks(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_zones import update_firewall_zone

    with patch("src.tools.firewall_zones.UniFiClient") as mock_client:
        client = AsyncMock()
        client.is_authenticated = True
        client.resolve_site_id = AsyncMock(return_value="site-uuid")
        client.get = AsyncMock(return_value={"data": {"networkIds": ["old-external"]}})
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        result = await update_firewall_zone(
            "default",
            "zone-1",
            local_settings,
            network_ids=[],
            confirm=True,
            dry_run=True,
        )

    assert result["payload"]["networkIds"] == []
    client.get.assert_awaited_once()
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_assign_network_to_zone_rejects_unknown_uuid(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_zones import assign_network_to_zone

    with patch("src.tools.firewall_zones.UniFiClient") as mock_client:
        client = AsyncMock()
        client.is_authenticated = True
        client.resolve_site_id = AsyncMock(return_value="site-uuid")
        client.get = AsyncMock(return_value={"data": []})
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        with pytest.raises(ValueError, match="Could not resolve network"):
            await assign_network_to_zone(
                "default",
                "zone-1",
                "00000000-0000-0000-0000-000000000001",
                local_settings,
                confirm=True,
                dry_run=True,
            )

    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_firewall_policy_dry_run_translates_external_id_to_internal(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_policies import create_firewall_policy

    with patch("src.tools.firewall_policies.UniFiClient") as mock_client:
        client = AsyncMock()
        client._site_uuid_to_name = {}
        client.is_authenticated = True
        client.get = AsyncMock(
            return_value={"data": [{"_id": "network-object-1", "external_id": "network-ext-1"}]}
        )
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        result = await create_firewall_policy(
            name="Test Policy",
            action="ALLOW",
            site_id="default",
            settings=local_settings,
            source_network_ids=["network-ext-1"],
            dry_run=True,
        )

    assert result["policy"]["source"]["network_ids"] == ["network-object-1"]
    client.get.assert_awaited_once_with("/ea/sites/default/rest/networkconf")
    client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_firewall_policy_dry_run_rejects_unknown_network(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_policies import create_firewall_policy

    with patch("src.tools.firewall_policies.UniFiClient") as mock_client:
        client = AsyncMock()
        client._site_uuid_to_name = {}
        client.is_authenticated = True
        client.get = AsyncMock(return_value={"data": []})
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        with pytest.raises(ValidationError, match="network.*not found"):
            await create_firewall_policy(
                name="Test Policy",
                action="ALLOW",
                site_id="default",
                settings=local_settings,
                destination_network_ids=["network-missing"],
                dry_run=True,
            )

    client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_firewall_policy_dry_run_translates_external_id_to_internal(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_policies import update_firewall_policy

    existing = {
        "_id": "policy-1",
        "name": "Test Policy",
        "action": "ALLOW",
        "enabled": True,
        "source": {"matching_target": "ANY"},
        "destination": {"matching_target": "ANY"},
    }
    with patch("src.tools.firewall_policies.UniFiClient") as mock_client:
        client = AsyncMock()
        client._site_uuid_to_name = {}
        client.is_authenticated = True
        client.get = AsyncMock(
            side_effect=[
                {"data": [{"_id": "network-object-1", "external_id": "network-ext-1"}]},
                existing,
            ]
        )
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        result = await update_firewall_policy(
            policy_id="policy-1",
            site_id="default",
            settings=local_settings,
            destination_network_ids=["network-ext-1"],
            dry_run=True,
        )

    assert result["merged_payload"]["destination"]["network_ids"] == ["network-object-1"]
    assert client.get.await_count == 2
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_firewall_policy_dry_run_rejects_unknown_network(
    local_settings: Settings,
) -> None:
    from src.tools.firewall_policies import update_firewall_policy

    with patch("src.tools.firewall_policies.UniFiClient") as mock_client:
        client = AsyncMock()
        client._site_uuid_to_name = {}
        client.is_authenticated = True
        client.get = AsyncMock(return_value={"data": []})
        mock_client.return_value.__aenter__.return_value = client
        mock_client.return_value.__aexit__.return_value = False

        with pytest.raises(ValidationError, match="network.*not found"):
            await update_firewall_policy(
                policy_id="policy-1",
                site_id="default",
                settings=local_settings,
                source_network_ids=["network-missing"],
                dry_run=True,
            )

    client.get.assert_awaited_once_with("/ea/sites/default/rest/networkconf")
    client.put.assert_not_awaited()
