"""MCP tools for UniFi Protect camera read and write operations."""

from __future__ import annotations

from typing import Any

from ..api import ProtectClient
from ..config import Settings
from ..models import ProtectCamera
from ..utils import (
    ValidationError,
    coerce_bool,
    get_logger,
    sanitize_log_message,
    validate_confirmation,
    validate_limit_offset,
    validate_object_id,
)
from ..utils.tool_kind import read_tool, write_tool


def _validate_camera_id(camera_id: str) -> str:
    camera_id = camera_id.strip()
    if not camera_id:
        raise ValidationError("camera_id is required")
    return camera_id


def _validate_preset_slot(slot: int) -> int:
    if isinstance(slot, bool) or slot < -1:
        raise ValidationError("slot must be an integer greater than or equal to -1")
    return slot


def _validate_patrol_slot(slot: int) -> int:
    if isinstance(slot, bool) or not 0 <= slot <= 4:
        raise ValidationError("slot must be a patrol number between 0 and 4")
    return slot


async def _reject_if_not_ptz(client: ProtectClient, settings: Settings, camera_id: str) -> None:
    """Reject early only when Protect explicitly reports no PTZ support."""
    response = await client.get(settings.get_protect_integration_path(f"cameras/{camera_id}"))
    camera_data = response.get("data", response) if isinstance(response, dict) else response
    camera = ProtectCamera.model_validate(camera_data)
    if camera.can_ptz is False:
        raise ValidationError("this camera does not support PTZ")


@read_tool
async def list_protect_cameras(
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List UniFi Protect cameras.

    Use when you need a camera ID or an overview of the cameras on the console.

    For one known camera use `get_protect_camera` instead. For other Protect hardware use
    `list_protect_devices` instead.

    Side effects: none (read-only).

    Returns one page of cameras in ``data``, with ``count`` for this page and ``totalCount`` for
    all of them.

    Args:
        settings: Application settings
        limit: Most cameras to return, 1-1000 (default 100)
        offset: How many cameras to skip (default 0). For page two with limit=50, use 50
    """
    logger = get_logger(__name__, settings.log_level)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.get(
            settings.get_protect_integration_path("cameras"),
            params={"limit": final_limit, "offset": final_offset},
        )

    if isinstance(response, list):
        data = response
        count = len(data)
        total_count = count
    elif isinstance(response, dict):
        data = response.get("data", [])
        count = response.get("count", len(data))
        total_count = response.get("totalCount", len(data))
    else:
        raise ValueError(f"Unexpected Protect inventory response type: {type(response).__name__}")

    cameras = [ProtectCamera.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(sanitize_log_message(f"Listed {len(cameras)} Protect cameras"))

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": cameras,
    }


@read_tool
async def get_protect_camera(camera_id: str, settings: Settings) -> dict[str, Any]:
    """Get a single UniFi Protect camera."""
    logger = get_logger(__name__, settings.log_level)
    camera_id = _validate_camera_id(camera_id)

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.get(settings.get_protect_integration_path(f"cameras/{camera_id}"))

    camera_data = response.get("data", response) if isinstance(response, dict) else response
    camera = ProtectCamera.model_validate(camera_data)
    logger.info(sanitize_log_message(f"Retrieved Protect camera {camera_id}"))
    return camera.model_dump(by_alias=True)


@write_tool
async def goto_protect_camera_preset(
    camera_id: str,
    slot: int,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Move a UniFi Protect camera to a preset position.

    Args:
        camera_id: Protect camera identifier
        slot: Preset slot to move to. ``-1`` is the home position; ``0`` or
            higher selects a preset saved in Protect. The API numbers presets
            from ``0``, so slot ``0`` is the first preset in the Protect app
            (shown there as "Preset 1"). Protect returns an error for a slot
            with no saved preset, or for a camera without PTZ support.
        settings: Application settings
        confirm: Must be true to apply the move; not required for a dry run
        dry_run: Preview the planned move without calling the API

    Returns:
        A summary with success, camera_id and slot, or the planned action when
        dry_run is set.
    """
    validate_confirmation(confirm, "Moving camera to preset position", dry_run)
    logger = get_logger(__name__, settings.log_level)
    camera_id = validate_object_id(camera_id, "camera_id")
    slot = _validate_preset_slot(slot)

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "goto_protect_camera_preset",
            "camera_id": camera_id,
            "slot": slot,
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        await _reject_if_not_ptz(client, settings, camera_id)
        await client.post(
            settings.get_protect_integration_path(f"cameras/{camera_id}/ptz/goto/{slot}")
        )

    logger.info(sanitize_log_message("Moved Protect camera to preset position"))
    return {"success": True, "camera_id": camera_id, "slot": slot}


@write_tool
async def start_protect_camera_patrol(
    camera_id: str,
    slot: int,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Start a UniFi Protect camera patrol.

    Args:
        camera_id: Protect camera identifier
        slot: Patrol number to start (0-4). The API numbers patrols from ``0``,
            so slot ``0`` is the first patrol in the Protect app (shown there as
            "Patrol 1"). Protect returns an error if that patrol is not
            configured, or for a camera without PTZ support.
        settings: Application settings
        confirm: Must be true to start the patrol; not required for a dry run
        dry_run: Preview the planned action without calling the API

    Returns:
        A summary with success, camera_id and slot, or the planned action when
        dry_run is set.
    """
    validate_confirmation(confirm, "Starting camera patrol", dry_run)
    logger = get_logger(__name__, settings.log_level)
    camera_id = validate_object_id(camera_id, "camera_id")
    slot = _validate_patrol_slot(slot)

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "start_protect_camera_patrol",
            "camera_id": camera_id,
            "slot": slot,
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        await _reject_if_not_ptz(client, settings, camera_id)
        await client.post(
            settings.get_protect_integration_path(f"cameras/{camera_id}/ptz/patrol/start/{slot}")
        )

    logger.info(sanitize_log_message("Started Protect camera patrol"))
    return {"success": True, "camera_id": camera_id, "slot": slot}


@write_tool
async def stop_protect_camera_patrol(
    camera_id: str, settings: Settings, confirm: bool | str = False, dry_run: bool | str = False
) -> dict[str, Any]:
    """Stop a UniFi Protect camera patrol.

    Succeeds on a PTZ camera even when no patrol is running. Protect returns an
    error for a camera without PTZ support.

    Args:
        camera_id: Protect camera identifier
        settings: Application settings
        confirm: Must be true to stop the patrol; not required for a dry run
        dry_run: Preview the planned action without calling the API

    Returns:
        A summary with success and camera_id, or the planned action when
        dry_run is set.
    """
    validate_confirmation(confirm, "Stopping camera patrol", dry_run)
    logger = get_logger(__name__, settings.log_level)
    camera_id = validate_object_id(camera_id, "camera_id")

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "stop_protect_camera_patrol",
            "camera_id": camera_id,
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        await _reject_if_not_ptz(client, settings, camera_id)
        await client.post(
            settings.get_protect_integration_path(f"cameras/{camera_id}/ptz/patrol/stop")
        )

    logger.info(sanitize_log_message("Stopped Protect camera patrol"))
    return {"success": True, "camera_id": camera_id}
