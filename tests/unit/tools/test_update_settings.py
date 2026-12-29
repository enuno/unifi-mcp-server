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
    client.device_stats_cache = {}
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
    c.get.side_effect = sections() + sections(3) + sections(3, "release")
    change = {"hour": 3, "release_channel": "release"}
    preview = await tools.update_device_update_settings(
        "default", settings, **change, dry_run="true"
    )
    assert "downgrade" in str(preview["warnings"]) and "private" not in str(preview)
    c.put.assert_not_awaited()
    result = await tools.update_device_update_settings("default", settings, **change, confirm=True)
    assert result["settings"]["hour"] == 3 and c.get.await_count == 6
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
    c.get.side_effect = [system(), system(), system(4), system(4, "beta")]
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


@pytest.mark.parametrize("console", [False, True])
@pytest.mark.parametrize("forced", [False, True])
async def test_preview_never_opens_client(local, console, forced):
    from src.tool_registry import _make_tool_wrapper
    from src.tools import update_settings as tools

    settings, _ = local
    settings = settings.model_copy(update={"audit_log_enabled": False, "dry_run": forced})
    fn = tools.update_console_update_settings if console else tools.update_device_update_settings
    target = {"item": "network"} if console else {"site_id": "default"}
    with patch("src.api.UniFiClient", side_effect=AssertionError("controller contacted")) as client:
        result = await _make_tool_wrapper(fn, settings)(
            **target, release_channel="beta", dry_run=not forced, confirm=True
        )
        client.assert_not_called()
    assert result["changes"] == {"release_channel": "beta"}
    assert result["dry_run"] and result["warnings"] and "current" not in result
    assert target.items() <= result.items()


@pytest.mark.parametrize("console", [False, True])
async def test_disabled_audit_stays_off(local, console):
    from src.tool_registry import _make_tool_wrapper
    from src.tools import update_settings as tools

    settings, c = local
    settings = settings.model_copy(update={"audit_log_enabled": False})
    fn = tools.update_console_update_settings if console else tools.update_device_update_settings
    target = {"item": "network"} if console else {"site_id": "default"}
    wrapped = _make_tool_wrapper(fn, settings)
    with (
        patch("src.utils.audit.get_audit_logger") as direct,
        patch("src.tool_registry.get_audit_logger") as registry,
    ):
        c.get.side_effect = [system()] if console else sections()
        await wrapped(**target, hour=4, dry_run=True)
        c.get.side_effect = [system(), system(4)] if console else sections() + sections(4)
        await wrapped(**target, hour=4, confirm=True)
        c.get.side_effect = [system(), system()] if console else sections() * 2
        with pytest.raises(APIError):
            await wrapped(**target, hour=4, confirm=True)
        direct.assert_not_called()
        registry.assert_not_called()


async def test_string_schedule_readback(local):
    from src.tools import update_settings as tools

    settings, c = local
    before, after = system("04"), system("00")
    for state in (before, after):
        state["apps"]["controllers"][0]["updateSchedule"]["day"] = "6"
    c.get.side_effect = [before, after]
    result = await tools.update_console_update_settings("network", settings, hour=0, confirm=True)
    assert result["settings"]["hour"] == 0 and result["settings"]["weekday"] == 6
    assert (
        c._request.await_args.kwargs["json_data"]["autoUpdates"]["schedules"]["network"]["day"] == 6
    )


async def test_invalid_reference_preserves_inventory(local):
    settings, c = local
    c._site_uuid_to_name["uuid"] = "bad.site"
    c.get.return_value = [_ap()]
    result = await devices.list_devices_by_type("uuid", "U7", settings)
    assert result[0]["id"] == "a" * 24 and c.get.await_count == 1


def _ap():
    return {
        "macAddress": "00:11:22:33:44:55",
        "model": "U7",
        "id": "a" * 24,
        "firmwareUpdatable": True,
    }


@pytest.mark.parametrize("detail", [True, False])
async def test_single_offer_is_mac_scoped(local, detail):
    settings, c = local
    ap = _ap()
    mac = ap["macAddress"]
    c.get.side_effect = [ap if detail else [ap], [{"mac": mac, "upgrade_to_firmware": "2"}]]
    row = await devices.get_device_details("uuid", ap["id"] if detail else mac, settings)
    assert row["offered_firmware_version"] == "2"
    assert c.get.await_args.args[0] == f"/proxy/network/api/s/default/stat/device/{mac}"


async def test_no_offer_fetch_outside_page_or_cloud(local):
    settings, c = local
    c.get.return_value = [_ap()]
    assert await devices.list_devices_by_type("uuid", "switch", settings) == []
    assert await devices.search_devices("uuid", "U7", settings)
    for mode in (APIType.CLOUD_EA, APIType.CLOUD_V1):
        cloud = settings.model_copy(update={"api_type": mode})
        assert await devices.list_devices_by_type("uuid", "U7", cloud)
    assert c.get.await_count == 4


async def test_reuse_site_stats_within_client(local):
    settings, c = local
    ap = _ap()
    another = dict(ap, macAddress="00:11:22:33:44:66", id="b" * 24)
    c.get.side_effect = [
        [ap, another],
        [{"mac": ap["macAddress"], "upgrade_to_firmware": "2"}],
        [ap, another],
    ]
    for _ in range(2):
        rows = await devices.list_devices_by_type("uuid", "U7", settings)
        assert rows[0]["offered_firmware_version"] == "2"
    assert c.get.await_count == 3


def test_offer_serialization_alias():
    from src.models import IntegrationDevice

    model = IntegrationDevice.model_validate({**_ap(), "upgrade_to_firmware": "2"})
    assert model.model_dump(by_alias=True)["firmwareUpdateVersion"] == "2"


@pytest.mark.parametrize(
    "payload",
    [
        [APIError("private")],
        [{"data": []}],
        [{"key": "other"}],
        [{"auto_upgrade_hour": "24"}, {"firmware_channel": "unknown"}],
    ],
)
async def test_device_errors_do_not_expose_payload(local, payload):
    from src.tools import update_settings as tools

    settings, c = local
    c.get.side_effect = payload
    with pytest.raises(APIError) as error:
        await tools.get_device_update_settings("uuid", settings)
    assert "private" not in str(error.value)


async def test_device_enable_channel_before_autoupdate(local):
    from src.tools import update_settings as tools

    settings, c = local
    c.get.side_effect = (
        sections("03", "beta", False)
        + sections("03", "release", False)
        + sections("03", "release", True)
    )
    result = await tools.update_device_update_settings(
        "uuid", settings, confirm=True, auto_update=True, release_channel="release"
    )
    assert result["settings"]["hour"] == 3
    assert [call.args[1]["key"] for call in c.put.await_args_list] == ["super_fwupdate", "mgmt"]
    preview = await tools.update_device_update_settings(
        "uuid", settings, dry_run=True, auto_update=False, release_channel="beta"
    )
    assert not preview["warnings"]


async def test_local_validation(local):
    from src.tools import update_settings as tools

    settings, c = local
    with pytest.raises(ValidationError, match="local mode"):
        await tools.get_device_update_settings(
            "uuid", settings.model_copy(update={"api_type": APIType.CLOUD_V1})
        )
    with pytest.raises(ValidationError, match="boolean"):
        await tools.update_device_update_settings("uuid", settings, dry_run=True, auto_update=1)
    for args in [
        {"item": "invalid"},
        {"dry_run": "typo"},
        {"frequency": "monthly"},
        {"weekday": 3, "frequency": "daily"},
        {"weekday": True},
    ]:
        with pytest.raises(ValidationError):
            await tools.update_console_update_settings(
                settings=settings, **({"item": "network", "dry_run": True, "hour": 3} | args)
            )
    c.get.assert_not_called()


@pytest.mark.parametrize("wrapped", [False, True])
async def test_console_metadata_only_explains_api_key_limit(local, wrapped):
    """UniFi OS 6.1.12 can return HTTP 200 without either update section (#415)."""
    from src.tools import update_settings as tools

    settings, c = local
    metadata = {"hardware": {}, "name": "private-console", "deviceState": "setup"}
    c.get.return_value = {"data": metadata} if wrapped else metadata
    with pytest.raises(APIError) as error:
        await tools.get_console_update_settings(settings)
    message = str(error.value)
    assert "/api/system" in message and "Network API key" in message
    assert "UniFi OS session" in message and "UNIFI_CONSOLE_SESSION" in message
    assert "private-console" not in message
    c.get.assert_awaited_once_with("/api/system")
    with pytest.raises(APIError, match="UNIFI_CONSOLE_SESSION"):
        await tools.update_console_update_settings("network", settings, hour=3, confirm=True)
    c._request.assert_not_called()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"firmware": {}},
        {"firmware": {"unexpected": 1}},
        {"apps": {"controllers": [{"name": "unlisted"}]}},
        {"apps": {"controllers": [{"name": "network"}] * 2}},
    ],
)
async def test_unrecognized_or_ambiguous_console(local, payload):
    from src.tools import update_settings as tools

    settings, c = local
    c.get.return_value = payload
    with pytest.raises(APIError):
        await tools.get_console_update_settings(settings)


@pytest.mark.parametrize(
    "hour,day", [(True, 0), (0, False), ("24", "6"), ("23", "7"), ("-1", "0"), ("4.0", 2)]
)
async def test_malformed_schedule_not_treated_as_disabled(local, hour, day):
    from src.tools import update_settings as tools

    settings, c = local
    state = system(hour)
    state["apps"]["controllers"][0]["updateSchedule"]["day"] = day
    c.get.return_value = state
    assert "auto_update" not in (await tools.get_console_update_settings(settings))["network"]
    with pytest.raises(ValidationError, match="Unknown schedule"):
        await tools.update_console_update_settings("network", settings, hour=3, confirm=True)
    c._request.assert_not_called()


async def test_firmware_channel_and_daily_schedule(local):
    from src.tools import update_settings as tools

    settings, c = local
    after = system()
    after["firmware"]["releaseChannel"] = "release"
    after["firmware"]["autoUpdate"]["schedule"] = {"hour": "00", "frequency": "daily"}
    c.get.side_effect = [system(), after, after, after]
    await tools.update_console_update_settings(
        "firmware", settings, release_channel="release", confirm=True
    )
    c._request.assert_awaited_once_with(
        "PATCH", "/api/system/updates/channels", json_data={"firmware": "release"}
    )
    await tools.update_console_update_settings("firmware", settings, hour=0, confirm=True)
    assert c._request.await_count == 1
    with pytest.raises(ValidationError, match="weekly"):
        await tools.update_console_update_settings("firmware", settings, weekday=1, confirm=True)


async def test_absent_app_or_channel(local):
    from src.tools import update_settings as tools

    settings, c = local
    state = system()
    del state["firmware"]["releaseChannel"]
    c.get.return_value = state
    for item in ("talk", "firmware"):
        with pytest.raises(ValidationError):
            await tools.update_console_update_settings(
                item, settings, release_channel="beta", confirm=True
            )
    c._request.assert_not_called()


async def test_console_session_read_without_csrf(local):
    from pydantic import SecretStr

    from src.tools import update_settings as tools

    settings, c = local
    settings = settings.model_copy(update={"console_session": SecretStr("fixture")})
    c.client.headers = {}
    c.get.return_value = system()
    await tools.get_console_update_settings(settings)
    assert "X-CSRF-Token" not in c.client.headers
    with pytest.raises(ValidationError, match="format"):
        await tools.get_console_update_settings(
            settings.model_copy(update={"console_session": SecretStr("invalid; value")})
        )


async def test_legacy_mac_lookup_safety(local):
    settings, c = local
    row = _ap()
    mac = row["macAddress"]
    legacy = {"mac": mac, "upgrade_to_firmware": "2"}
    c.get.side_effect = [[row], [legacy, legacy, {"mac": ""}, None]]
    result = await devices.list_devices_by_type("uuid", "U7", settings)
    assert "offered_firmware_version" not in result[0]
    assert await devices._device_stats(c, settings, "uuid", [{"id": "only"}]) == {}


async def test_missing_id_and_offer_only_attempts_stats_once(local):
    settings, c = local
    row = _ap()
    del row["id"]
    c.get.side_effect = [[row], APIError("unavailable")]
    result = await devices.list_devices_by_type("uuid", "U7", settings)
    assert result[0]["model"] == "U7" and c.get.await_count == 2


async def test_channel_readback_must_report_channel(local):
    from src.tools import update_settings as tools

    settings, c = local
    after = system()
    del after["firmware"]["releaseChannel"]
    c.get.side_effect = [system(), after]
    with pytest.raises(APIError, match="verify"):
        await tools.update_console_update_settings(
            "firmware", settings, release_channel="release", confirm=True
        )
    c._request.assert_awaited_once()
