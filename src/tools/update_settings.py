"""Local Network and UniFi OS automatic update settings."""

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

from pydantic import StrictBool, StrictInt

from .. import api
from ..api.pool import active_pool
from ..config import APIType, Settings
from ..utils import ValidationError, validate_confirmation, validate_site_id
from ..utils.exceptions import APIError, UniFiMCPException
from ..utils.tool_kind import read_tool, write_tool
from ..utils.validators import coerce_bool

_FIELDS = {
    "mgmt": {"auto_update": "auto_upgrade", "hour": "auto_upgrade_hour"},
    "super_fwupdate": {"release_channel": "firmware_channel"},
}
_CHANNELS = ("release", "release-candidate", "beta")


@asynccontextmanager
async def _local(settings: Settings) -> AsyncIterator[api.UniFiClient]:
    if settings.api_type != APIType.LOCAL:
        raise ValidationError("Update settings require local mode")
    async with api.UniFiClient(settings) as client:
        await client.authenticate()
        yield client


async def _site(client: api.UniFiClient, site_id: str) -> str:
    resolved = await client.resolve_site_id(validate_site_id(site_id))
    name = validate_site_id(client._site_uuid_to_name.get(resolved, resolved))
    return client.settings.get_site_api_path(name, "").rstrip("/")


def _schedule_number(value: Any) -> Any:
    # Controllers may zero-pad the local hour or return a numeric weekday as text.
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,2}", value):
        return int(value)
    return value


async def _device(client: api.UniFiClient, base: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for section, fields in _FIELDS.items():
        try:
            raw = await client.get(f"{base}/get/setting/{section}")
        except UniFiMCPException:
            raise APIError(f"Cannot read {section} update settings") from None
        rows = raw.get("data", raw) if isinstance(raw, dict) else raw
        if isinstance(rows, list) and len(rows) == 1:
            rows = rows[0]
        if not isinstance(rows, dict) or rows.get("key", section) != section:
            raise APIError(f"Unexpected {section} update settings")
        for field, key in fields.items():
            value = rows.get(key)
            if field == "hour":
                value = _schedule_number(value)
            if (
                (field == "hour" and type(value) is int and 0 <= value <= 23)
                or (field == "auto_update" and isinstance(value, bool))
                or (field == "release_channel" and value in (*_CHANNELS, "alpha", "internal"))
            ):
                result[field] = value
    if not result:
        raise APIError("No recognized device update settings")
    return result


@read_tool
async def get_device_update_settings(site_id: str, settings: Settings) -> dict[str, Any]:
    """Read device auto-update, daily local hour and firmware channel for a site.

    Args:
        site_id: Site name or UUID.
        settings: Server settings.
    """
    validate_site_id(site_id)
    async with _local(settings) as client:
        return await _device(client, await _site(client, site_id))


Channel = Literal["release", "release-candidate", "beta"]


def _changes(
    auto_update: bool | None, hour: int | None, release_channel: str | None, **extra: Any
) -> dict[str, Any]:
    if auto_update is not None and type(auto_update) is not bool:
        raise ValidationError("auto_update must be a boolean")
    if hour is not None and (type(hour) is not int or not 0 <= hour <= 23):
        raise ValidationError("hour must be 0-23")
    if release_channel is not None and release_channel not in _CHANNELS:
        raise ValidationError("Use release, release-candidate or beta")
    fields = dict(auto_update=auto_update, hour=hour, release_channel=release_channel, **extra)
    changes = {k: v for k, v in fields.items() if v is not None}
    if not changes:
        raise ValidationError("Specify at least one change")
    return changes


def _preview(changes: dict[str, Any]) -> dict[str, Any]:
    warnings = []
    if "release_channel" in changes and changes.get("auto_update") is not False:
        warnings.append(
            "Changing channels with automatic updates may cause an unattended downgrade. Check the offered version first."
        )
    return {"dry_run": True, "changes": changes, "warnings": warnings}


_VERIFY = "Could not verify update settings. Changes may be partially applied; read settings before retrying."


def _verify(after: dict[str, Any], changes: dict[str, Any]) -> None:
    if any(after.get(k) != v for k, v in changes.items()):
        raise APIError(_VERIFY)


@write_tool
async def update_device_update_settings(
    site_id: str,
    settings: Settings,
    auto_update: StrictBool | None = None,
    hour: StrictInt | None = None,
    release_channel: Channel | None = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Change only supplied site device settings. Hour is local (0-23); beta is Early Access. Preview with dry_run, apply with confirm. The firmware channel can affect other sites on the controller.

    Args:
        site_id: Site name or UUID.
        auto_update: Enable or disable scheduled updates.
        hour: Local hour from 0 to 23.
        release_channel: release (Official), release-candidate or beta (Early Access).
        confirm: Required to apply changes.
        dry_run: Preview without writing.
        settings: Server settings.
    """
    op = "update_device_update_settings"
    if isinstance(dry_run, str) and dry_run.lower() not in ("true", "false", "yes", "no", "1", "0"):
        raise ValidationError("Invalid dry_run value")
    validate_confirmation(confirm, op, dry_run)
    validate_site_id(site_id)
    changes = _changes(auto_update, hour, release_channel)
    if coerce_bool(dry_run):
        return {"site_id": site_id, **_preview(changes)}
    async with _local(settings) as client:
        base = await _site(client, site_id)
        current = await _device(client, base)
        # Disable first, or set the new channel before enabling automatic updates.
        order = list(_FIELDS)
        if auto_update is True:
            order.reverse()
        try:
            for section in order:
                fields = _FIELDS[section]
                delta = {k: v for k, v in changes.items() if k in fields and current.get(k) != v}
                if not delta:
                    continue
                body = {"key": section, **{fields[k]: v for k, v in delta.items()}}
                await client.put(f"{base}/set/setting/{section}", body)
                current = await _device(client, base)
                _verify(current, delta)
            _verify(current, changes)
        except UniFiMCPException:
            raise APIError(_VERIFY) from None
        return {"success": True, "settings": current}


_APPS = ("network", "protect", "access", "talk", "connect", "innerspace")


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _item(data: dict[str, Any], schedule: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for field, key in (
        ("release_channel", "releaseChannel"),
        ("version", "version"),
        ("status", "state"),
        ("offered_version", "updateAvailable"),
    ):
        value = data.get(key)
        if isinstance(value, str):
            result[field] = value
    if schedule is None:
        result["auto_update"] = False
    elif isinstance(schedule, dict):
        frequency = schedule.get("frequency")
        day = _schedule_number(schedule.get("day"))
        hour = _schedule_number(schedule.get("hour"))
        if (
            frequency in ("daily", "weekly")
            and type(hour) is int
            and 0 <= hour <= 23
            and (frequency == "daily" or (type(day) is int and 0 <= day <= 6))
        ):
            result.update(auto_update=True, frequency=frequency, hour=hour)
            if frequency == "weekly":
                result["weekday"] = day
    return result


@asynccontextmanager
async def _console_client(
    settings: Settings, *, write: bool = False
) -> AsyncIterator[api.UniFiClient]:
    if not settings.console_session:
        async with _local(settings) as client:
            yield client
        return
    if settings.api_type != APIType.LOCAL or not settings.verify_ssl:
        raise ValidationError("Console sessions require local mode with TLS verification")
    if write and not settings.console_csrf:
        raise ValidationError("Console session writes require UNIFI_CONSOLE_CSRF")
    for secret in (settings.console_session, settings.console_csrf):
        if secret and not re.fullmatch(r"[a-zA-Z0-9._~+/=-]+", secret.get_secret_value()):
            raise ValidationError("Invalid console session header format")
    # An OS cookie must never enter the shared Network client or its cookie jar.
    token = active_pool.set(None)
    try:
        isolated = api.UniFiClient(settings)
    finally:
        active_pool.reset(token)
    async with isolated:
        headers = isolated.client.headers
        headers.pop("X-API-KEY", None)
        headers["Cookie"] = "TOKEN=" + settings.console_session.get_secret_value()
        if settings.console_csrf:
            headers["X-CSRF-Token"] = settings.console_csrf.get_secret_value()
        yield isolated


async def _console(client: api.UniFiClient) -> dict[str, Any]:
    try:
        raw = await client.get("/api/system")
    except UniFiMCPException:
        raise APIError(
            "Cannot read /api/system. The console may require UniFi OS session authentication rather than a Network API key."
        ) from None
    root = _object(raw)
    system = _object(root.get("data", root))
    # Some consoles accept a Network API key but return only metadata (HTTP 200).
    if system and "firmware" not in system and "apps" not in system:
        raise APIError(
            "/api/system returned neither firmware nor application settings. "
            "A Network API key may only expose console metadata. Check Updates in the "
            "UniFi OS UI or use an authorized UniFi OS session (UNIFI_CONSOLE_SESSION) "
            "on the base console with verified TLS."
        )
    firmware = _object(system.get("firmware"))
    auto = _object(firmware.get("autoUpdate"))
    result: dict[str, Any] = {}
    if firmware:
        info = dict(
            firmware,
            version=system.get("ucore_version") or firmware.get("version"),
            state=_object(firmware.get("update")).get("state") or system.get("deviceState"),
            updateAvailable=_object(firmware.get("latest")).get("version"),
        )
        os_item = _item(info, auto.get("schedule", ...))
        if isinstance(auto.get("includeApplications"), bool):
            os_item["include_applications"] = auto["includeApplications"]
        if os_item:
            result["firmware"] = os_item
    apps = _object(system.get("apps")).get("controllers")
    if isinstance(apps, list):
        for app in apps:
            name = _object(app).get("name")
            if name not in _APPS:
                continue
            if name in result:
                raise APIError("Ambiguous console application")
            row = _item(app, app.get("updateSchedule", ...))
            if (
                auto.get("includeApplications") is True
                and result.get("firmware", {}).get("auto_update") is True
                and not row.get("auto_update")
            ):
                row.update(
                    {
                        k: v
                        for k, v in result["firmware"].items()
                        if k in ("auto_update", "frequency", "hour", "weekday")
                    }
                )
                row["inherited"] = True
            result[name] = row
    if not result:
        raise APIError("Console returned no recognized update settings")
    return result


@read_tool
async def get_console_update_settings(settings: Settings) -> dict[str, Any]:
    """Read firmware and installed application schedules, versions, status and channels from UniFi OS. Requires console API access.

    Args:
        settings: Server settings.
    """
    async with _console_client(settings) as client:
        return await _console(client)


def _require_independent_schedule(items: dict[str, Any], item: str) -> None:
    shared = items.get("firmware", {}).get("include_applications")
    if shared is not False or items.get(item, {}).get("inherited"):
        raise ValidationError(
            "Independent application schedules required; schedule mode is shared, inherited or unknown"
        )


def _schedule(items: dict[str, Any], item: str, changes: dict[str, Any]) -> dict[str, Any] | None:
    _require_independent_schedule(items, item)
    current = items.get(item, {})
    if "auto_update" not in current:
        raise ValidationError("Unknown schedule; refusing to overwrite it")
    if not changes.get("auto_update", current["auto_update"]):
        if changes.keys() - {"auto_update"}:
            raise ValidationError("Enable auto_update to set a schedule")
        return None
    target = current | changes
    freq = target.get("frequency")
    if freq not in ("daily", "weekly") or "hour" not in target:
        raise ValidationError("Enabling requires frequency and hour")
    schedule = {"frequency": freq, "hour": target["hour"]}
    if freq == "weekly":
        if "weekday" not in target:
            raise ValidationError("Weekly updates require weekday")
        schedule["day"] = target["weekday"]
    elif "weekday" in changes:
        raise ValidationError("weekday requires weekly frequency")
    return schedule


@write_tool
async def update_console_update_settings(
    item: str,
    settings: Settings,
    auto_update: StrictBool | None = None,
    frequency: Literal["daily", "weekly"] | None = None,
    weekday: StrictInt | None = None,
    hour: StrictInt | None = None,
    release_channel: Channel | None = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Change firmware (UniFi OS) or an installed application by name. Use local hour 0-23 and controller weekday 0-6. Preview with dry_run; confirm to apply. Requires console API access.

    Args:
        item: firmware, network, protect, access, talk, connect or innerspace.
        auto_update: Enable or disable scheduled updates.
        frequency: daily or weekly.
        weekday: Controller day number, 0-6 (weekly only).
        hour: Local hour from 0 to 23.
        release_channel: release (Official), release-candidate or beta (Early Access).
        confirm: Required to apply changes.
        dry_run: Preview without writing.
        settings: Server settings.
    """
    op = "update_console_update_settings"
    if isinstance(dry_run, str) and dry_run.lower() not in ("true", "false", "yes", "no", "1", "0"):
        raise ValidationError("Invalid dry_run value")
    validate_confirmation(confirm, op, dry_run)
    if item not in ("firmware", *_APPS):
        raise ValidationError(
            "Use firmware or an application name from get_console_update_settings"
        )
    if weekday is not None and (type(weekday) is not int or not 0 <= weekday <= 6):
        raise ValidationError("weekday must be 0-6")
    changes = _changes(auto_update, hour, release_channel, frequency=frequency, weekday=weekday)
    if frequency is not None and frequency not in ("daily", "weekly"):
        raise ValidationError("frequency must be daily or weekly")
    if auto_update is False and any(v is not None for v in (frequency, weekday, hour)):
        raise ValidationError("Enable auto_update to set a schedule")
    if frequency == "daily" and weekday is not None:
        raise ValidationError("weekday requires weekly frequency")
    if coerce_bool(dry_run):
        return {"item": item, **_preview(changes)}
    async with _console_client(settings, write=True) as client:
        items = await _console(client)
        if item not in items:
            raise ValidationError("Item not reported by this console")
        current = items[item]
        steps: list[str] = []
        timing = {k: v for k, v in changes.items() if k != "release_channel"}
        if timing:
            # Preflight before any channel write.
            _schedule(items, item, timing)
            steps.append("/api/system")
        if release_channel is not None:
            if not current.get("release_channel"):
                raise ValidationError("Console did not report a channel; cannot verify a change")
            steps.append("/api/system/updates/channels")
        if auto_update is True:
            steps.reverse()
        try:
            for endpoint in steps:
                if endpoint == "/api/system":
                    schedule = _schedule(items, item, timing)
                    payload: dict[str, Any] = {
                        "autoUpdates": {
                            "useApplicationSchedules": True,
                            "schedules": {item: schedule},
                        }
                    }
                    expected = _item({}, schedule)
                else:
                    payload = (
                        {"firmware": release_channel}
                        if item == "firmware"
                        else {"applications": {item: release_channel}}
                    )
                    expected = {"release_channel": release_channel}
                if all(current.get(k) == v for k, v in expected.items()):
                    continue
                await client._request("PATCH", endpoint, json_data=payload)
                items = await _console(client)
                current = items.get(item, {})
                if endpoint == "/api/system":
                    _require_independent_schedule(items, item)
                _verify(current, expected)
            if timing:
                _require_independent_schedule(items, item)
            _verify(current, changes)
        except UniFiMCPException:
            raise APIError(_VERIFY) from None
        return {"success": True, "item": item, "settings": current}
