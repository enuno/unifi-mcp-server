"""Update settings contracts. Controller I/O is mocked."""

from unittest.mock import AsyncMock, patch

import pytest

from src.config import APIType, Settings
from src.tools import devices
from src.utils.exceptions import APIError, ValidationError

_PLACEHOLDER = "private"


@pytest.fixture
def local():
    settings = Settings(
        UNIFI_API_TYPE="local", UNIFI_LOCAL_HOST="router.test", UNIFI_API_KEY=_PLACEHOLDER
    )
    client = AsyncMock()
    client.settings = settings
    client.__aenter__.return_value = client
    client.__aexit__.return_value = False
    client.resolve_site_id.return_value = "uuid"
    client._site_uuid_to_name = {"uuid": "default"}
    with (
        patch("src.api.UniFiClient", return_value=client),
        patch.object(devices, "UniFiClient", return_value=client),
    ):
        yield settings, client


def sections(hour=0, channel="beta", enabled=True):
    return [
        {
            "data": [
                {
                    "key": "mgmt",
                    "auto_upgrade": enabled,
                    "auto_upgrade_hour": hour,
                    "ssh_password": _PLACEHOLDER,
                }
            ]
        },
        {"data": [{"key": "super_fwupdate", "firmware_channel": channel}]},
    ]


async def test_site_fields_only(local):
    from src.tools import update_settings as tools

    settings, client = local
    client.get.side_effect = sections()
    assert await tools.get_device_update_settings("uuid", settings) == {
        "hour": 0,
        "auto_update": True,
        "release_channel": "beta",
    }
    assert [c.args[0] for c in client.get.await_args_list] == [
        f"/proxy/network/api/s/default/get/setting/{key}" for key in ("mgmt", "super_fwupdate")
    ]


async def test_device_preview_and_apply(local):
    from src.tools import update_settings as tools

    settings, c = local
    c.get.side_effect = sections() + sections() + sections(3) + sections(3, "release")
    change = {"hour": 3, "release_channel": "release"}
    preview = await tools.update_device_update_settings(
        "default", settings, **change, dry_run="true"
    )
    assert "downgrade" in str(preview["warnings"]) and "private" not in str(preview)
    c.put.assert_not_awaited()
    result = await tools.update_device_update_settings("default", settings, **change, confirm=True)
    assert result["settings"]["hour"] == 3 and c.get.await_count == 8
    assert [x.args[1] for x in c.put.await_args_list] == [
        {"key": "mgmt", "auto_upgrade_hour": 3},
        {"key": "super_fwupdate", "firmware_channel": "release"},
    ]


async def test_reject_and_verify(local):
    from src.tools import update_settings as tools

    settings, c = local
    for args in [
        {"hour": 1, "confirm": "false"},
        {"hour": 24, "confirm": True},
        {"confirm": True},
        {"release_channel": "bad", "confirm": True},
    ]:
        with pytest.raises(ValidationError):
            await tools.update_device_update_settings("default", settings, **args)
    c.get.assert_not_called()
    c.get.side_effect = sections() * 2
    with pytest.raises(APIError, match="verify"):
        await tools.update_device_update_settings(
            "default", settings, auto_update=False, confirm=True
        )


def system(hour=0, channel="release", shared=False):
    return {
        "ucore_version": "6.1.12",
        "deviceState": "setup",
        "firmware": {
            "token": "private",
            "releaseChannel": "beta",
            "autoUpdate": {"includeApplications": shared, "schedule": None},
        },
        "apps": {
            "controllers": [
                {
                    "name": "network",
                    "version": "11.2.51",
                    "state": "active",
                    "releaseChannel": channel,
                    "updateSchedule": {"frequency": "weekly", "day": 0, "hour": hour},
                }
            ]
        },
    }


async def test_console(local):
    from src.tools import update_settings as tools

    settings, c = local
    c.get.side_effect = [system(), system(), system(), system(4), system(4, "beta")]
    data = await tools.get_console_update_settings(settings)
    assert data["firmware"]["auto_update"] is False and data["firmware"]["version"] == "6.1.12"
    assert data["network"]["weekday"] == 0 and "private" not in str(data)
    change = {"hour": 4, "release_channel": "beta"}
    assert (
        await tools.update_console_update_settings("network", settings, **change, dry_run=True)
    )["warnings"]
    c._request.assert_not_called()
    result = await tools.update_console_update_settings("network", settings, **change, confirm=True)
    assert result["settings"]["release_channel"] == "beta"
    assert [x.kwargs["json_data"] for x in c._request.await_args_list] == [
        {
            "autoUpdates": {
                "useApplicationSchedules": True,
                "schedules": {"network": {"frequency": "weekly", "day": 0, "hour": 4}},
            }
        },
        {"applications": {"network": "beta"}},
    ]


@pytest.mark.parametrize("mode", ["shared", "unknown", "missing_schedule"])
async def test_channel_first_rechecks_schedule_safety(local, mode):
    from src.tools import update_settings as tools

    settings, c = local
    refreshed = system(channel="beta", shared=mode == "shared")
    if mode == "unknown":
        del refreshed["firmware"]["autoUpdate"]["includeApplications"]
    if mode == "missing_schedule":
        del refreshed["apps"]["controllers"][0]["updateSchedule"]
    c.get.side_effect = [system(), refreshed, system(4, "beta")]
    with pytest.raises(APIError, match="verify"):
        await tools.update_console_update_settings(
            "network", settings, auto_update=True, hour=4, release_channel="beta", confirm=True
        )
    c._request.assert_awaited_once_with(
        "PATCH", "/api/system/updates/channels", json_data={"applications": {"network": "beta"}}
    )


async def test_matching_inherited_schedule_stops_before_channel_patch(local):
    from src.tools import update_settings as tools

    settings, c = local
    inherited = system(4, shared=True)
    inherited["firmware"]["autoUpdate"]["schedule"] = inherited["apps"]["controllers"][0].pop(
        "updateSchedule"
    )
    c.get.side_effect = [system(), inherited, system(4, "beta")]
    with pytest.raises(APIError, match="verify"):
        await tools.update_console_update_settings(
            "network", settings, hour=4, release_channel="beta", confirm=True
        )
    c._request.assert_awaited_once()
    assert c._request.await_args.args[1] == "/api/system"


@pytest.mark.parametrize("mode", ["shared", "unknown"])
async def test_final_channel_readback_requires_independent_schedule(local, mode):
    from src.tools import update_settings as tools

    settings, c = local
    after = system(4, "beta", shared=True)
    if mode == "unknown":
        del after["firmware"]["autoUpdate"]["includeApplications"]
    c.get.side_effect = [system(), system(4), after]
    with pytest.raises(APIError, match="verify"):
        await tools.update_console_update_settings(
            "network", settings, hour=4, release_channel="beta", confirm=True
        )
    assert c._request.await_count == 2


async def test_channel_only_allows_shared_schedule(local):
    from src.tools import update_settings as tools

    settings, c = local
    c.get.side_effect = [system(shared=True), system(channel="beta", shared=True)]
    result = await tools.update_console_update_settings(
        "network", settings, release_channel="beta", confirm=True
    )
    assert result["success"] is True
    c._request.assert_awaited_once_with(
        "PATCH", "/api/system/updates/channels", json_data={"applications": {"network": "beta"}}
    )


async def test_channel_first_preserves_refreshed_day(local):
    from src.tools import update_settings as tools

    settings, c = local
    refreshed, after = system(channel="beta"), system(4, "beta")
    for state in (refreshed, after):
        state["apps"]["controllers"][0]["updateSchedule"]["day"] = 3
    c.get.side_effect = [system(), refreshed, after]
    await tools.update_console_update_settings(
        "network", settings, auto_update=True, hour=4, release_channel="beta", confirm=True
    )
    assert c._request.await_args.kwargs["json_data"]["autoUpdates"]["schedules"] == {
        "network": {"frequency": "weekly", "day": 3, "hour": 4}
    }


async def test_console_safety(local):
    from src.tools import update_settings as tools

    settings, c = local
    c.get.return_value = system()
    for args in [
        {"hour": 0},
        {"auto_update": True},
        {"auto_update": True, "hour": 3, "frequency": "weekly"},
        {"weekday": 7},
        {"auto_update": False, "hour": 1},
    ]:
        with pytest.raises(ValidationError):
            await tools.update_console_update_settings("firmware", settings, **args, confirm=True)
    c.get.return_value = system(shared=True)
    with pytest.raises(ValidationError):
        await tools.update_console_update_settings(
            "network", settings, auto_update=False, confirm=True
        )
    c._request.assert_not_called()
    c.get.side_effect = APIError("private")
    with pytest.raises(APIError) as exc:
        await tools.get_console_update_settings(settings)
    assert "private" not in str(exc.value)


@pytest.mark.parametrize("detail", [True, False])
@pytest.mark.parametrize("primary", [None, "", "  ", "5.0"])
@pytest.mark.parametrize("direct", [True, False])
async def test_offered_version(local, detail, primary, direct):
    settings, c = local
    mac = "00:11:22:33:44:55"
    row = {
        "id": "a" * 24,
        "macAddress": mac,
        "model": "U7",
        "firmwareVersion": "4.0",
        "firmwareUpdatable": True,
        "firmwareUpdateVersion": primary,
    }
    if direct:
        row["upgrade_to_firmware"] = "3.5"
    c.get.side_effect = [
        {"data": row if detail else [row]},
        {"data": [{"mac": mac, "upgrade_to_firmware": "3.5"}]},
    ]
    if detail:
        result = await devices.get_device_details("default", row["id"], settings)
    else:
        result = (await devices.list_devices_by_type("default", "U7", settings))[0]
    assert result["offered_firmware_version"] == ("5.0" if primary == "5.0" else "3.5")
    assert result["firmware_version"] == "4.0"
    assert c.get.await_count == (1 if direct or primary == "5.0" else 2)


async def test_console_session_is_scoped():
    import httpx

    from src.api.pool import ClientPool, active_pool
    from src.fleet.registry import ControllerProfile, EnvRegistry
    from src.fleet.router import FleetRouter
    from src.tools import update_settings as tools

    settings = Settings(
        UNIFI_API_TYPE="local",
        UNIFI_LOCAL_HOST="router.test",
        UNIFI_API_KEY=_PLACEHOLDER,
        UNIFI_CONSOLE_SESSION="fixture",
        UNIFI_CONSOLE_CSRF="test",
    )
    other = ControllerProfile(
        name="other", api_type=APIType.LOCAL, local_host="other.test", api_key=_PLACEHOLDER
    ).apply_to(settings)
    assert other.console_session is None and other.console_csrf is None
    assert "console_session" not in settings.model_dump()
    registry = EnvRegistry(settings)
    router = FleetRouter(settings, registry)
    routed = (await router.resolve(None, mutating=True)).settings
    assert routed is settings
    profile = await registry.get_controller("default")
    for isolated in (
        router.settings_for(profile.model_copy()),
        FleetRouter(settings.model_copy(), registry).settings_for(profile),
    ):
        assert isolated.console_session is None and isolated.console_csrf is None
    assert router.settings_for(profile) is settings
    seen = []

    async def send(client, request, **kwargs):
        assert request.url.host == "router.test"
        assert request.headers.get("Cookie") == "TOKEN=fixture"
        assert request.headers.get("X-CSRF-Token") == "test"
        assert "X-API-Key" not in request.headers
        seen.append((request.method, request.url.path))
        if request.method == "PATCH":
            return httpx.Response(204, request=request)
        return httpx.Response(200, json=system(hour=0 if len(seen) == 1 else 2), request=request)

    with patch.object(httpx.AsyncClient, "send", send):
        pool = ClientPool()
        token = active_pool.set(pool)
        try:
            with pytest.raises(ValidationError):
                await tools.update_console_update_settings("network", routed, hour=2)
            with pytest.raises(ValidationError, match="CSRF"):
                await tools.update_console_update_settings(
                    "network",
                    routed.model_copy(update={"console_csrf": None}),
                    hour=2,
                    confirm=True,
                )
            assert not seen
            await tools.update_console_update_settings("network", routed, hour=2, confirm=True)
            assert active_pool.get() is pool and len(pool) == 0
        finally:
            active_pool.reset(token)
            await pool.aclose()
        assert seen == [("GET", "/api/system"), ("PATCH", "/api/system"), ("GET", "/api/system")]
        with pytest.raises(ValidationError):
            await tools.get_console_update_settings(
                settings.model_copy(update={"local_verify_ssl": False})
            )


async def test_firmware_disable(local):
    from src.tools import update_settings as tools

    settings, c = local
    before = system()
    before["firmware"]["autoUpdate"]["schedule"] = {"frequency": "daily", "hour": 5}
    c.get.side_effect = [before, system()]
    await tools.update_console_update_settings(
        "firmware", settings, auto_update=False, confirm=True
    )
    c._request.assert_awaited_once_with(
        "PATCH",
        "/api/system",
        json_data={
            "autoUpdates": {"useApplicationSchedules": True, "schedules": {"firmware": None}}
        },
    )


async def test_invalid_dry_run_does_not_apply(local):
    from src.tools import update_settings as tools

    settings, c = local
    c.get.side_effect = sections() + sections(1)
    with pytest.raises(ValidationError):
        await tools.update_device_update_settings(
            "default", settings, hour=1, confirm=True, dry_run="treu"
        )
    c.put.assert_not_called()
