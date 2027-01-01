"""MCP tools for UniFi Protect key fobs (Protect v7 surface, Phase 5a)."""

from __future__ import annotations

from typing import Any

from ..api import ProtectClient
from ..config import Settings
from ..models import ProtectFob
from ..utils import ValidationError, get_logger, sanitize_log_message, validate_limit_offset
from ..utils.tool_kind import read_tool, write_tool
from ..utils.validators import coerce_bool, validate_confirmation


def _validate_fob_id(fob_id: str) -> str:
    fob_id = fob_id.strip()
    if not fob_id:
        raise ValidationError("fob_id is required")
    return fob_id


def _extract_collection(response: Any) -> list[dict[str, Any]]:
    if isinstance(response, list):
        return [item for item in response if isinstance(item, dict)]
    if isinstance(response, dict):
        data = response.get("data", [])
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    return []


def _extract_item(response: Any) -> dict[str, Any]:
    if isinstance(response, dict):
        data = response.get("data", response)
        if isinstance(data, dict):
            return data
        return response
    return {}


@read_tool
async def list_protect_fobs(
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List UniFi Protect key fobs.

    Use when you need a fob ID or its current settings.

    For one known fob use `get_protect_fob` instead.

    Side effects: none (read-only).

    Returns one page of key fobs in ``data``, with ``count`` for this page and ``totalCount``
    for all of them.

    Args:
        settings: Application settings
        limit: Most key fobs to return, 1-1000 (default 100)
        offset: How many key fobs to skip (default 0). For page two with limit=50, use 50
    """
    logger = get_logger(__name__, settings.log_level)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.get(
            settings.get_protect_integration_path("fobs"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = _extract_collection(response)
    fobs = [ProtectFob.model_validate(item).model_dump(by_alias=True) for item in data]
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)
    logger.info(sanitize_log_message(f"Listed {len(fobs)} Protect fobs"))

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": fobs,
    }


@read_tool
async def get_protect_fob(fob_id: str, settings: Settings) -> dict[str, Any]:
    """Get a single UniFi Protect key fob."""
    logger = get_logger(__name__, settings.log_level)
    fob_id = _validate_fob_id(fob_id)

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.get(settings.get_protect_integration_path(f"fobs/{fob_id}"))

    fob = ProtectFob.model_validate(_extract_item(response))
    logger.info(sanitize_log_message(f"Retrieved Protect fob {fob_id}"))
    return fob.model_dump(by_alias=True)


@write_tool
async def update_protect_fob(
    fob_id: str,
    settings: Settings,
    name: str | None = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Update Protect key fob settings.

    Args:
        fob_id: Protect fob identifier
        settings: Application settings
        name: New display name
        confirm: Must be true to apply the change (required unless dry_run)
        dry_run: Preview the change without applying it

    Returns:
        The updated record as returned by the controller
    """
    validate_confirmation(confirm, "update Protect fob", dry_run)
    logger = get_logger(__name__, settings.log_level)
    fob_id = _validate_fob_id(fob_id)

    payload: dict[str, Any] = {}
    if name is not None:
        payload["name"] = name

    if not payload:
        raise ValidationError("No updates provided: pass at least one of name")

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "update_protect_fob",
            "fob_id": fob_id,
            "payload": payload,
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.patch(
            settings.get_protect_integration_path(f"fobs/{fob_id}"),
            json_data=payload,
        )

    fob = ProtectFob.model_validate(_extract_item(response))
    logger.info(sanitize_log_message(f"Updated Protect fob {fob_id}"))
    return fob.model_dump(by_alias=True)
