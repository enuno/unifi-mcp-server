"""Tests for locking a wireless client to a specific access point."""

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


def _client(gets: list[object]) -> AsyncMock:
    client = AsyncMock()
    client.authenticate = AsyncMock()
    client.settings = Settings()
    client.get = AsyncMock(side_effect=gets)
    client.put = AsyncMock(return_value={})
    client._site_uuid_to_name = {}
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


def _user(**overrides: object) -> dict[str, object]:
    return {
        "_id": "user-1",
        "mac": "aa:bb:cc:00:00:01",
        "name": "Test Client",
        "use_fixedip": False,
        "fixed_ip": "192.0.2.80",
        "fixed_ap_enabled": False,
        **overrides,
    }


def _ap(name: str = "Test AP") -> dict[str, object]:
    return {
        "_id": "ap-1",
        "mac": "00:00:5e:00:53:41",
        "name": name,
        "type": "uap",
        "state": 1,
    }


@pytest.mark.asyncio
async def test_get_client_ap_lock_shows_lock_and_current_station_ap(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import get_client_ap_lock

    user = _user(fixed_ap_enabled=True, fixed_ap_mac="00:00:5e:00:53:41")
    station = {"mac": user["mac"], "ap_mac": "00:00:5e:00:53:41"}
    ap_inventory = {"data": [_ap()]}
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [user]}, {"data": [station]}, ap_inventory])
        mock_client.return_value = client

        result = await get_client_ap_lock("default", "aa:bb:cc:00:00:01", local_settings)

    assert result["enabled"] is True
    assert result["ap_mac"] == "00:00:5e:00:53:41"
    assert result["ap_name"] == "Test AP"
    assert result["connected_ap_mac"] == "00:00:5e:00:53:41"
    assert client.get.await_args_list[0].args[0] == "/ea/sites/default/rest/user"
    assert client.get.await_args_list[1].args[0] == "/ea/sites/default/sta"


@pytest.mark.asyncio
async def test_set_client_ap_lock_dry_run_resolves_ap_and_has_no_writes(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    user = _user()
    gateway = {
        "_id": "device-gateway-1",
        "mac": "00:00:5e:00:53:41",
        "name": "Gateway AP",
        "type": "ugw",
        "radio_table": [{"radio": "na"}],
        "state": 1,
    }
    all_ap_group = {
        "_id": "group-all-aps",
        "device_macs": [gateway["mac"]],
        "for_wlanconf": False,
        "attr_hidden_id": "default",
    }
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [user]}, {"data": [gateway]}, [all_ap_group]])
        client.settings = local_settings
        mock_client.return_value = client

        result = await set_client_ap_lock(
            "default",
            "aa:bb:cc:00:00:01",
            "Gateway AP",
            local_settings,
            dry_run=True,
        )

    assert result["old"] == {"enabled": False, "ap_mac": None}
    assert result["new"] == {"enabled": True, "ap_mac": "00:00:5e:00:53:41"}
    assert result["ap_name"] == "Gateway AP"
    assert result["ap_mac"] == "00:00:5e:00:53:41"
    assert result["ap_state"] == "connected"
    assert client.get.await_args_list[2].args[0] == "/proxy/network/v2/api/site/default/apgroups"
    client.put.assert_not_awaited()
    client.post.assert_not_awaited()
    client.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_client_ap_lock_rejects_unknown_client_before_ap_lookup(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": []}])
        mock_client.return_value = client

        with pytest.raises(ResourceNotFoundError, match="client"):
            await set_client_ap_lock(
                "default",
                "aa:bb:cc:00:00:01",
                "Test AP",
                local_settings,
                dry_run=True,
            )

    assert client.get.await_count == 1
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_client_ap_lock_rejects_unknown_ap_in_dry_run(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [_user()]}, {"data": []}])
        mock_client.return_value = client

        with pytest.raises(ResourceNotFoundError, match="access point"):
            await set_client_ap_lock(
                "default",
                "aa:bb:cc:00:00:01",
                "Missing AP",
                local_settings,
                dry_run=True,
            )

    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_client_ap_lock_rejects_ambiguous_ap_name_in_dry_run(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    aps = {"data": [_ap("Test AP"), {**_ap("Test AP"), "_id": "ap-2"}]}
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [_user()]}, aps])
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="ambiguous"):
            await set_client_ap_lock(
                "default",
                "aa:bb:cc:00:00:01",
                "Test AP",
                local_settings,
                dry_run=True,
            )

    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_client_ap_lock_puts_full_record_and_verifies(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    current = _user(description="keep this field")
    updated = {
        **current,
        "fixed_ap_enabled": True,
        "fixed_ap_mac": "00:00:5e:00:53:41",
    }
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [current]}, {"data": [_ap()]}, {"data": [updated]}])
        mock_client.return_value = client

        result = await set_client_ap_lock(
            "default",
            "aa:bb:cc:00:00:01",
            "00:00:5E:00:53:41",
            local_settings,
            confirm=True,
        )

    put_path, put_json = client.put.await_args.args[0], client.put.await_args.kwargs["json_data"]
    assert put_path == "/proxy/network/api/s/default/rest/user/user-1"
    assert put_json["description"] == "keep this field"
    assert put_json["use_fixedip"] is False
    assert put_json["fixed_ap_enabled"] is True
    assert put_json["fixed_ap_mac"] == "00:00:5e:00:53:41"
    assert result["enabled"] is True
    assert result["ap_mac"] == "00:00:5e:00:53:41"
    assert result["ap_name"] == "Test AP"
    assert result["ap_state"] == "connected"


@pytest.mark.asyncio
async def test_set_client_ap_lock_rejects_non_online_ap_unless_explicitly_allowed(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [_user()]}, {"data": [{**_ap(), "state": 2}]}])
        mock_client.return_value = client
        with pytest.raises(ValidationError, match="pending"):
            await set_client_ap_lock(
                "default", "aa:bb:cc:00:00:01", "Test AP", local_settings, dry_run=True
            )
    client.put.assert_not_awaited()

    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [_user()]}, {"data": [{**_ap(), "state": 0}]}])
        mock_client.return_value = client
        result = await set_client_ap_lock(
            "default",
            "aa:bb:cc:00:00:01",
            "Test AP",
            local_settings,
            dry_run=True,
            allow_offline_ap="true",
        )
    assert result["ap_state"] == "disconnected"


@pytest.mark.asyncio
async def test_set_client_ap_lock_string_false_does_not_allow_offline_ap(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [_user()]}, {"data": [{**_ap(), "state": 0}]}])
        mock_client.return_value = client
        with pytest.raises(ValidationError, match="disconnected"):
            await set_client_ap_lock(
                "default",
                "aa:bb:cc:00:00:01",
                "Test AP",
                local_settings,
                dry_run=True,
                allow_offline_ap="false",
            )


@pytest.mark.asyncio
async def test_set_client_ap_lock_waits_for_gateway_ap_provisioning_to_finish(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    user = _user()
    gateway = {
        **_ap("Gateway AP"),
        "type": "ugw",
        "radio_table": [{"radio": "na"}],
        "state": 5,
    }
    connected_gateway = {**gateway, "state": 1}
    group = {
        "_id": "group-all-aps",
        "device_macs": [gateway["mac"]],
        "for_wlanconf": False,
        "attr_hidden_id": "default",
    }
    updated = {
        **user,
        "fixed_ap_enabled": True,
        "fixed_ap_mac": gateway["mac"],
    }
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client(
            [
                {"data": [user]},
                {"data": [gateway]},
                [group],
                {"data": [gateway]},
                {"data": [connected_gateway]},
                {"data": [updated]},
            ]
        )
        client.settings = local_settings
        mock_client.return_value = client

        result = await set_client_ap_lock(
            "default", "aa:bb:cc:00:00:01", "Gateway AP", local_settings, confirm=True
        )

    assert result["ap_state"] == "connected"
    assert client.get.await_count == 6
    client.put.assert_awaited_once()


@pytest.mark.asyncio
async def test_set_client_ap_lock_refuses_gateway_ap_still_provisioning(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    gateway = {
        **_ap("Gateway AP"),
        "type": "ugw",
        "radio_table": [{"radio": "na"}],
        "state": 5,
    }
    group = {
        "_id": "group-all-aps",
        "device_macs": [gateway["mac"]],
        "for_wlanconf": False,
        "attr_hidden_id": "default",
    }
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client(
            [
                {"data": [_user()]},
                {"data": [gateway]},
                [group],
                *[{"data": [gateway]} for _ in range(25)],
            ]
        )
        client.settings = local_settings
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="provisioning.*retry"):
            await set_client_ap_lock(
                "default", "aa:bb:cc:00:00:01", "Gateway AP", local_settings, confirm=True
            )

    assert client.get.await_count == 28
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_client_ap_lock_refuses_when_provisioning_ap_becomes_disconnected(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    gateway = {
        **_ap("Gateway AP"),
        "type": "ugw",
        "radio_table": [{"radio": "na"}],
        "state": 5,
    }
    group = {
        "_id": "group-all-aps",
        "device_macs": [gateway["mac"]],
        "for_wlanconf": False,
        "attr_hidden_id": "default",
    }
    disconnected_gateway = {**gateway, "state": 0}
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client(
            [
                {"data": [_user()]},
                {"data": [gateway]},
                [group],
                *[{"data": [disconnected_gateway]} for _ in range(25)],
            ]
        )
        client.settings = local_settings
        mock_client.return_value = client

        with pytest.raises(ValidationError, match="disconnected"):
            await set_client_ap_lock(
                "default", "aa:bb:cc:00:00:01", "Gateway AP", local_settings, confirm=True
            )

    assert client.get.await_count == 28
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_client_ap_lock_dry_run_does_not_poll_provisioning_ap(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    gateway = {
        **_ap("Gateway AP"),
        "type": "ugw",
        "radio_table": [{"radio": "na"}],
        "state": 5,
    }
    group = {
        "_id": "group-all-aps",
        "device_macs": [gateway["mac"]],
        "for_wlanconf": False,
        "attr_hidden_id": "default",
    }
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [_user()]}, {"data": [gateway]}, [group]])
        client.settings = local_settings
        mock_client.return_value = client

        result = await set_client_ap_lock(
            "default",
            "aa:bb:cc:00:00:01",
            "Gateway AP",
            local_settings,
            dry_run=True,
        )

    assert result["ap_state"] == "provisioning"
    assert client.get.await_count == 3
    client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_client_ap_lock_allows_runtime_fields_to_change(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    current = _user(name="Test Client", use_fixedip=False)
    changed = {
        **current,
        "disconnect_timestamp": 1730000000,
        "fixed_ap_enabled": True,
        "fixed_ap_mac": "00:00:5e:00:53:41",
    }
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client(
            [{"data": [current]}, {"data": [_ap()]}, *[{"data": [changed]} for _ in range(6)]]
        )
        mock_client.return_value = client
        result = await set_client_ap_lock(
            "default", "aa:bb:cc:00:00:01", "Test AP", local_settings, confirm=True
        )
    assert result["enabled"] is True


@pytest.mark.asyncio
async def test_set_client_ap_lock_still_verifies_configured_user_fields(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    current = _user(use_fixedip=False)
    changed = {
        **current,
        "use_fixedip": True,
        "fixed_ap_enabled": True,
        "fixed_ap_mac": "00:00:5e:00:53:41",
    }
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client(
            [{"data": [current]}, {"data": [_ap()]}, *[{"data": [changed]} for _ in range(6)]]
        )
        mock_client.return_value = client
        with pytest.raises(ValidationError, match="use_fixedip"):
            await set_client_ap_lock(
                "default", "aa:bb:cc:00:00:01", "Test AP", local_settings, confirm=True
            )


@pytest.mark.asyncio
async def test_clear_client_ap_lock_allows_runtime_fields_to_change(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import clear_client_ap_lock

    current = _user(fixed_ap_enabled=True, fixed_ap_mac="00:00:5e:00:53:41")
    changed = {**current, "disconnect_timestamp": 1730000000, "fixed_ap_enabled": False}
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [current]}, *[{"data": [changed]} for _ in range(6)]])
        mock_client.return_value = client
        result = await clear_client_ap_lock(
            "default", "aa:bb:cc:00:00:01", local_settings, confirm=True
        )
    assert result["enabled"] is False


@pytest.mark.asyncio
async def test_set_client_ap_lock_fails_loudly_on_readback_mismatch(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import set_client_ap_lock

    current = _user()
    unchanged = _user()
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client(
            [
                {"data": [current]},
                {"data": [_ap()]},
                *[{"data": [unchanged]} for _ in range(6)],
            ]
        )
        mock_client.return_value = client

        with pytest.raises(
            ValidationError,
            match="write was applied; state not rolled back.*fixed_ap_enabled",
        ):
            await set_client_ap_lock(
                "default",
                "aa:bb:cc:00:00:01",
                "Test AP",
                local_settings,
                confirm=True,
            )

    client.put.assert_awaited_once()


@pytest.mark.asyncio
async def test_set_client_ap_lock_verifies_readback_mac_too(local_settings: Settings) -> None:
    from src.tools.client_management import set_client_ap_lock

    current = _user()
    wrong_mac = {
        **current,
        "fixed_ap_enabled": True,
        "fixed_ap_mac": "00:00:5e:00:53:42",
    }
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client(
            [{"data": [current]}, {"data": [_ap()]}, *[{"data": [wrong_mac]} for _ in range(6)]]
        )
        mock_client.return_value = client

        with pytest.raises(
            ValidationError,
            match="write was applied; state not rolled back.*fixed_ap_mac",
        ):
            await set_client_ap_lock(
                "default",
                "aa:bb:cc:00:00:01",
                "Test AP",
                local_settings,
                confirm=True,
            )

    client.put.assert_awaited_once()


@pytest.mark.asyncio
async def test_clear_client_ap_lock_leaves_mac_and_verifies_disabled(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import clear_client_ap_lock

    current = _user(fixed_ap_enabled=True, fixed_ap_mac="00:00:5e:00:53:41")
    cleared = {**current, "fixed_ap_enabled": False, "fixed_ap_mac": ""}
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [current]}, {"data": [cleared]}])
        mock_client.return_value = client

        result = await clear_client_ap_lock(
            "default", "aa:bb:cc:00:00:01", local_settings, confirm=True
        )

    put_json = client.put.await_args.kwargs["json_data"]
    assert put_json["fixed_ap_enabled"] is False
    assert put_json["fixed_ap_mac"] == "00:00:5e:00:53:41"
    assert result["enabled"] is False
    assert result["ap_mac"] is None
    assert client.put.await_count == 1


@pytest.mark.asyncio
async def test_clear_client_ap_lock_dry_run_and_unknown_client(
    local_settings: Settings,
) -> None:
    from src.tools.client_management import clear_client_ap_lock

    user = _user(fixed_ap_enabled=True, fixed_ap_mac="00:00:5e:00:53:41")
    with patch("src.tools.client_management.UniFiClient") as mock_client:
        client = _client([{"data": [user]}, {"data": []}])
        mock_client.return_value = client

        result = await clear_client_ap_lock(
            "default", "aa:bb:cc:00:00:01", local_settings, dry_run=True
        )

    assert result["old"] == {"enabled": True, "ap_mac": "00:00:5e:00:53:41"}
    assert result["new"] == {"enabled": False, "ap_mac": "00:00:5e:00:53:41"}
    client.put.assert_not_awaited()

    with patch("src.tools.client_management.UniFiClient") as mock_client:
        missing_client = _client([{"data": []}])
        mock_client.return_value = missing_client

        with pytest.raises(ResourceNotFoundError, match="client"):
            await clear_client_ap_lock("default", "aa:bb:cc:00:00:01", local_settings, dry_run=True)

    missing_client.put.assert_not_awaited()
