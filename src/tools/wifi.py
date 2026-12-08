"""WiFi network (SSID) management MCP tools."""

import re
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from ..api import UniFiClient
from ..config import Settings
from ..utils import (
    ResourceNotFoundError,
    ValidationError,
    first_response_item,
    get_logger,
    log_audit,
    sanitize_log_message,
    validate_confirmation,
    validate_limit_offset,
    validate_site_id,
)
from ..utils.access_points import resolve_ap_macs as _resolve_ap_macs
from ..utils.tool_kind import read_tool, write_tool
from ..utils.tool_responses import dry_run_update_result
from ..utils.verify import poll_until

_REDACTED = "***REDACTED***"
# Lists of per-client keys, mapped to the item fields that hold the secret.
_WLAN_KEY_LISTS = {
    "private_preshared_keys": ("password",),
    "sae_psk": ("psk", "password"),
}


def _redact_wlan(wlan: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a WLAN record with secrets masked.

    The controller prefixes secret fields with ``x_`` (``x_passphrase``,
    ``x_iapp_key`` and others), and returns per-client private and SAE
    pre-shared keys in plaintext. Those must not be handed to an MCP client,
    where they end up in model context and transcripts. Every non-empty
    ``x_*`` field is masked, so secrets added by newer firmware are covered.
    """
    if not isinstance(wlan, dict):
        return wlan
    redacted = dict(wlan)
    for field, value in wlan.items():
        if field.startswith("x_") and value:
            redacted[field] = _REDACTED
    for list_field, secret_keys in _WLAN_KEY_LISTS.items():
        items = redacted.get(list_field)
        if isinstance(items, list):
            redacted[list_field] = [
                (
                    {k: (_REDACTED if k in secret_keys and v else v) for k, v in item.items()}
                    if isinstance(item, dict)
                    else item
                )
                for item in items
            ]
    return redacted


@read_tool
async def list_wlans(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> list[dict[str, Any]]:
    """List all wireless networks (SSIDs) in a site (read-only).

    Args:
        site_id: Site identifier
        settings: Application settings
        limit: Maximum number of WLANs to return
        offset: Number of WLANs to skip

    Returns:
        List of WLAN dictionaries
    """
    site_id = validate_site_id(site_id)
    limit, offset = validate_limit_offset(limit, offset)
    logger = get_logger(__name__, settings.log_level)

    async with UniFiClient(settings) as client:
        await client.authenticate()

        response = await client.get(f"/ea/sites/{site_id}/rest/wlanconf")
        # Handle both list and dict responses
        wlans_data: list[dict[str, Any]] = (
            response if isinstance(response, list) else response.get("data", [])
        )

        # Apply pagination
        paginated = wlans_data[offset : offset + limit]

        logger.info(sanitize_log_message(f"Retrieved {len(paginated)} WLANs for site '{site_id}'"))
        return [_redact_wlan(wlan) for wlan in paginated]


def _response_items(response: Any) -> list[dict[str, Any]]:
    """Normalize common legacy collection response shapes."""
    data = response if isinstance(response, list) else response.get("data", [])
    if isinstance(data, dict):
        return [data]
    return [item for item in data if isinstance(item, dict)]


class _WlanStepFailure(Exception):
    """Keep the failing WLAN write/read-back stage attached to its cause."""

    def __init__(
        self,
        step: str,
        cause: Exception,
        *,
        request_path: str | None = None,
        request_body_keys: list[str] | None = None,
    ) -> None:
        """Capture the failed step and safe request metadata for diagnostics."""
        super().__init__(str(cause))
        self.step = step
        self.cause = cause
        self.request_path = request_path
        self.request_body_keys = request_body_keys


def _safe_error_value(value: Any) -> str:
    """Sanitize controller error text and redact any echoed secret assignments."""
    message = sanitize_log_message(str(value))
    return re.sub(
        r"(?i)([\"']?(?:x_)?(?:passphrase|password|token|secret|api[_-]?key)[\"']?\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^,\s}]+)",
        r"\1<redacted>",
        message,
    )[:300]


def _controller_error_summary(error: Exception) -> str:
    """Return safe status and controller error details without request secrets."""
    request_path = None
    request_body_keys = None
    if isinstance(error, _WlanStepFailure):
        request_path = error.request_path
        request_body_keys = error.request_body_keys
        error = error.cause
    status_code = getattr(error, "status_code", None)
    response_data = getattr(error, "response_data", None)
    details: list[str] = []
    if isinstance(response_data, dict):
        for key in ("code", "errorCode", "error", "message"):
            value = response_data.get(key)
            if isinstance(value, str | int) and str(value):
                details.append(f"{key}={_safe_error_value(value)}")
    if not details:
        details.append(_safe_error_value(getattr(error, "message", str(error))))
    status = str(status_code) if status_code is not None else "unknown"
    summary = f"status={status}; controller_error={' | '.join(details)}"
    if request_path is not None:
        summary += f"; request_path={request_path}"
    if request_body_keys is not None:
        summary += f"; request_body_keys={request_body_keys!r}"
    return summary


def _step_failure(step: str, error: Exception) -> _WlanStepFailure:
    """Attach a stable operation label to a failure cause."""
    return _WlanStepFailure(step, error)


async def _read_ap_groups(
    client: UniFiClient, settings: Settings, site_id: str
) -> list[dict[str, Any]]:
    """Read AP groups from the confirmed v2 collection endpoint."""
    site_uuid_to_name = getattr(client, "_site_uuid_to_name", None)
    site_name = (
        site_uuid_to_name.get(site_id, site_id) if isinstance(site_uuid_to_name, dict) else site_id
    )
    return _response_items(await client.get(f"{settings.get_v2_api_path(site_name)}/apgroups"))


def _is_mutable_wlan_ap_group(group: dict[str, Any]) -> bool:
    """Return whether the group is a mutable per-WLAN AP group."""
    return (
        group.get("for_wlanconf") is True
        and not group.get("attr_no_delete")
        and group.get("attr_hidden_id") is None
    )


async def _write_ap_group(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    name: str,
    device_macs: list[str],
    group_id: str | None = None,
) -> str:
    """Write AP groups through the v2 route.

    POST/PUT bodies and their object response are confirmed. DELETE has an empty
    HTTP 204 response; the caller treats that as success without parsing a body.
    """
    site_uuid_to_name = getattr(client, "_site_uuid_to_name", None)
    site_name = (
        site_uuid_to_name.get(site_id, site_id) if isinstance(site_uuid_to_name, dict) else site_id
    )
    path = f"{settings.get_v2_api_path(site_name)}/apgroups"
    payload = {"name": name, "device_macs": device_macs, "for_wlanconf": True}
    request_path = f"{path}/{group_id}" if group_id else path
    try:
        if group_id:
            response = await client.put(request_path, json_data=payload)
        else:
            response = await client.post(request_path, json_data=payload)
    except Exception as exc:
        method = "PUT" if group_id else "POST"
        raise _WlanStepFailure(
            f"AP group {method}",
            exc,
            request_path=request_path,
            request_body_keys=sorted(payload),
        ) from exc
    group = response if isinstance(response, dict) else {}
    if not (group.get("_id") or group.get("id")):
        group = first_response_item(response)
    resolved_id = group.get("_id") or group.get("id") or group_id
    if not resolved_id:
        raise _WlanStepFailure(
            "AP group response",
            ValidationError(
                "AP group write returned no group identifier; "
                f"request_path={request_path}; request_body_keys={sorted(payload)!r}"
            ),
            request_path=request_path,
            request_body_keys=sorted(payload),
        )
    return str(resolved_id)


async def _rollback_unidentified_ap_group(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    group_name: str,
    device_macs: list[str],
) -> bool:
    """Delete only the exact safe group created when its POST omitted the ID."""
    try:
        expected_macs = {mac.casefold() for mac in device_macs}

        async def find_exact_group() -> tuple[bool, list[dict[str, Any]]]:
            """Find one mutable group matching the exact name and member set."""
            matches = [
                group
                for group in await _read_ap_groups(client, settings, site_id)
                if group.get("name") == group_name
                and _is_mutable_wlan_ap_group(group)
                and {
                    str(mac).casefold()
                    for mac in (group.get("device_macs") or [])
                    if isinstance(mac, str)
                }
                == expected_macs
            ]
            return len(matches) == 1, matches

        found, matches = await poll_until(find_exact_group)
        if not found or len(matches) != 1:
            return False
        group_id = matches[0].get("_id") or matches[0].get("id")
        if not group_id:
            return False
        site_uuid_to_name = getattr(client, "_site_uuid_to_name", None)
        site_name = (
            site_uuid_to_name.get(site_id, site_id)
            if isinstance(site_uuid_to_name, dict)
            else site_id
        )
        try:
            await client.delete(f"{settings.get_v2_api_path(site_name)}/apgroups/{group_id}")
        except ResourceNotFoundError:
            # The v2 list may retain a deleted group temporarily; 404 means cleanup is done.
            return True

        async def group_is_absent() -> tuple[bool, bool]:
            """Check whether the deleted group is absent from the current list."""
            groups = await _read_ap_groups(client, settings, site_id)
            absent = not any(
                str(group.get("_id") or group.get("id")) == str(group_id) for group in groups
            )
            return absent, absent

        # A stale list entry after a successful DELETE is expected; do not make
        # rollback success depend on immediate removal from the collection.
        await poll_until(group_is_absent)
        return True
    except Exception:
        return False


async def _prepare_ap_group(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    wlan_name: str,
    ap_names_or_macs: list[str],
    wlans: list[dict[str, Any]],
    current_wlan: dict[str, Any] | None = None,
    resolved_device_macs: list[str] | None = None,
) -> tuple[str, str, list[str], dict[str, Any] | None]:
    """Resolve APs and choose only an unshared, safe group without writing."""
    device_macs = resolved_device_macs or await _resolve_ap_macs(client, site_id, ap_names_or_macs)
    base_name = f"MCP AP group for {wlan_name}"
    groups = await _read_ap_groups(client, settings, site_id)
    current_group_ids = (
        [str(value) for value in (current_wlan.get("ap_group_ids") or [])] if current_wlan else []
    )
    current_id = str(current_wlan.get("_id")) if current_wlan else ""
    group, group_name = _find_linked_ap_group(
        groups, base_name, current_id, current_group_ids, current_wlan, wlans
    )
    if group is None:
        group_name, group = _select_named_ap_group(
            groups, base_name, current_id, current_group_ids, current_wlan, wlans
        )
    group_id = str(group.get("_id") or group.get("id")) if group else ""
    return group_name, group_id, device_macs, group


def _is_group_referenced_by_other_wlan(
    group_id: str, current_id: str, wlans: list[dict[str, Any]]
) -> bool:
    """Return whether another WLAN references an AP group."""
    return any(
        str(wlan.get("_id")) != current_id
        and group_id in [str(value) for value in (wlan.get("ap_group_ids") or [])]
        for wlan in wlans
    )


def _find_linked_ap_group(
    groups: list[dict[str, Any]],
    base_name: str,
    current_id: str,
    current_group_ids: list[str],
    current_wlan: dict[str, Any] | None,
    wlans: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, str]:
    """Find the linked mutable tool-created AP group for an update."""
    if not current_id or not current_wlan or current_wlan.get("ap_group_mode") != "devices":
        return None, base_name
    valid_names = {base_name, f"{base_name} [{current_id}]"}
    for candidate in groups:
        candidate_id = str(candidate.get("_id") or candidate.get("id") or "")
        if (
            candidate_id in current_group_ids
            and candidate.get("name") in valid_names
            and _is_mutable_wlan_ap_group(candidate)
            and not _is_group_referenced_by_other_wlan(candidate_id, current_id, wlans)
        ):
            return candidate, str(candidate.get("name") or base_name)
    return None, base_name


def _select_named_ap_group(
    groups: list[dict[str, Any]],
    base_name: str,
    current_id: str,
    current_group_ids: list[str],
    current_wlan: dict[str, Any] | None,
    wlans: list[dict[str, Any]],
) -> tuple[str, dict[str, Any] | None]:
    """Select an available deterministic group or a safe WLAN-specific fallback."""
    named_group = next((item for item in groups if item.get("name") == base_name), None)
    if named_group is None:
        return base_name, None
    named_id = str(named_group.get("_id") or named_group.get("id") or "")
    if _can_reuse_named_ap_group(
        named_group, named_id, current_id, current_group_ids, current_wlan, wlans
    ):
        return base_name, named_group
    group_name = f"{base_name} [{current_id or 'selected APs'}]"
    fallback = _find_safe_fallback_ap_group(
        groups, group_name, current_id, current_group_ids, current_wlan, wlans
    )
    return group_name, fallback


def _can_reuse_named_ap_group(
    group: dict[str, Any],
    group_id: str,
    current_id: str,
    current_group_ids: list[str],
    current_wlan: dict[str, Any] | None,
    wlans: list[dict[str, Any]],
) -> bool:
    """Check whether a deterministic group is safe to reuse."""
    current_is_devices = bool(current_wlan and current_wlan.get("ap_group_mode") == "devices")
    return bool(
        _is_mutable_wlan_ap_group(group)
        and not _is_group_referenced_by_other_wlan(group_id, current_id, wlans)
        and (current_wlan is None or (current_is_devices and group_id in current_group_ids))
    )


def _fallback_ap_group_is_reserved(
    group: dict[str, Any],
    group_id: str,
    current_id: str,
    current_group_ids: list[str],
    current_wlan: dict[str, Any] | None,
    wlans: list[dict[str, Any]],
) -> bool:
    """Check whether a deterministic fallback is protected, shared, or unlinked."""
    return bool(
        not _is_mutable_wlan_ap_group(group)
        or _is_group_referenced_by_other_wlan(group_id, current_id, wlans)
        or (current_wlan is not None and group_id not in current_group_ids)
    )


def _find_safe_fallback_ap_group(
    groups: list[dict[str, Any]],
    group_name: str,
    current_id: str,
    current_group_ids: list[str],
    current_wlan: dict[str, Any] | None,
    wlans: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Return a safe deterministic fallback, raising on a name collision."""
    fallback = next((item for item in groups if item.get("name") == group_name), None)
    if fallback is None:
        return None
    fallback_id = str(fallback.get("_id") or fallback.get("id") or "")
    if _fallback_ap_group_is_reserved(
        fallback, fallback_id, current_id, current_group_ids, current_wlan, wlans
    ):
        raise ValidationError(
            f"AP group name '{group_name}' is reserved or already used by another WLAN"
        )
    return fallback


async def _verify_wlan_ap_group(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    wlan_id: str,
    group_id: str,
    expected_device_macs: list[str],
) -> dict[str, Any]:
    """Poll WLAN and group records until the full assignment is visible."""
    verified, observation = await poll_until(
        partial(
            _read_and_check_wlan_ap_group,
            client,
            settings,
            site_id,
            wlan_id,
            group_id,
            expected_device_macs,
        )
    )
    if not verified:
        if observation["step"] == "read-back WLAN":
            expected = f"expected_group_id={group_id!r}"
        else:
            expected = f"expected_device_macs={expected_device_macs!r}"
        raise _step_failure(
            observation["step"],
            ValidationError(f"observed_state={observation['observed']!r}; {expected}"),
        )
    wlan = observation.get("wlan")
    if isinstance(wlan, dict):
        return wlan
    raise ValidationError("WLAN read-back returned an invalid state")


async def _read_and_check_wlan_ap_group(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    wlan_id: str,
    group_id: str,
    expected_device_macs: list[str],
) -> tuple[bool, dict[str, Any]]:
    """Read WLAN first, then its AP group, preserving the verification order."""
    wlan_ok, wlan_state = await _wlan_assignment_state(client, site_id, wlan_id, group_id)
    if not wlan_ok:
        return False, wlan_state
    wlan = wlan_state["wlan"]
    return await _ap_group_membership_state(
        client, settings, site_id, wlan, group_id, expected_device_macs
    )


async def _wlan_assignment_state(
    client: UniFiClient, site_id: str, wlan_id: str, group_id: str
) -> tuple[bool, dict[str, Any]]:
    """Read the WLAN record and check that it references the selected group."""
    try:
        wlans = _response_items(await client.get(f"/ea/sites/{site_id}/rest/wlanconf"))
    except Exception as exc:
        raise _step_failure("read-back WLAN", exc) from exc
    wlan = next((item for item in wlans if str(item.get("_id")) == wlan_id), None)
    group_ids = (wlan.get("ap_group_ids") or []) if wlan else []
    if not wlan or wlan.get("ap_group_mode") != "devices" or group_id not in group_ids:
        return False, {
            "step": "read-back WLAN",
            "observed": {
                "wlan_found": wlan is not None,
                "ap_group_mode": wlan.get("ap_group_mode") if wlan else None,
                "ap_group_ids": group_ids,
            },
            "wlan": wlan,
        }
    return True, {"wlan": wlan}


async def _ap_group_membership_state(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    wlan: dict[str, Any],
    group_id: str,
    expected_device_macs: list[str],
) -> tuple[bool, dict[str, Any]]:
    """Read the group and compare its selected members with the requested MACs."""
    try:
        groups = await _read_ap_groups(client, settings, site_id)
    except Exception as exc:
        raise _step_failure("read-back groups", exc) from exc
    group = next(
        (item for item in groups if str(item.get("_id") or item.get("id")) == group_id),
        None,
    )
    stored_macs = sorted(str(value).casefold() for value in (group or {}).get("device_macs", []))
    matches = (
        bool(group)
        and _is_mutable_wlan_ap_group(group or {})
        and stored_macs == sorted(mac.casefold() for mac in expected_device_macs)
    )
    return matches, {
        "step": "read-back groups",
        "observed": {
            "group_found": group is not None,
            "for_wlanconf": group.get("for_wlanconf") if group else None,
            "device_macs": (group or {}).get("device_macs", []),
        },
        "wlan": wlan,
    }


def _validate_ap_target_name(
    wlans: list[dict[str, Any]], name: str, current_wlan_id: str | None = None
) -> None:
    """Reject duplicate names before resolving or writing AP groups."""
    duplicate = any(
        wlan.get("name") == name
        and (current_wlan_id is None or str(wlan.get("_id")) != current_wlan_id)
        for wlan in wlans
    )
    if not duplicate:
        return
    if current_wlan_id is None:
        raise ValidationError(f"A WLAN with the same name '{name}' already exists on this site")
    raise ValidationError(f"Another WLAN with the same name '{name}' already exists")


async def _prepare_scoped_ap_group(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    operation: str,
    wlan_name: str,
    selectors: list[str],
    wlans: list[dict[str, Any]],
    current_wlan: dict[str, Any] | None = None,
) -> tuple[str, str, list[str], dict[str, Any] | None]:
    """Resolve AP selectors and choose an existing group without writing."""
    try:
        macs = await _resolve_ap_macs(client, site_id, selectors)
    except Exception as exc:
        raise ValidationError(
            f"{operation} resolve APs failed; {_controller_error_summary(exc)}"
        ) from exc
    try:
        return await _prepare_ap_group(
            client,
            settings,
            site_id,
            wlan_name,
            selectors,
            wlans,
            current_wlan,
            resolved_device_macs=macs,
        )
    except Exception as exc:
        raise ValidationError(
            f"{operation} AP group lookup failed; {_controller_error_summary(exc)}"
        ) from exc


async def _write_scoped_ap_group(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    operation: str,
    group_name: str,
    device_macs: list[str],
    existing_group_id: str,
    existing_group: dict[str, Any] | None,
) -> tuple[str, bool, dict[str, Any] | None]:
    """Write the selected AP group and preserve operation-specific diagnostics."""
    try:
        group_id = await _write_ap_group(
            client, settings, site_id, group_name, device_macs, existing_group_id or None
        )
    except Exception as exc:
        if not existing_group_id and "no group identifier" in str(exc):
            rollback_ok = await _rollback_unidentified_ap_group(
                client, settings, site_id, group_name, device_macs
            )
            if operation == "create_wlan":
                rollback_text = (
                    f"rollback succeeded: group '{group_name}'"
                    if rollback_ok
                    else f"rollback incomplete: manual cleanup of group '{group_name}'"
                )
                message = "create_wlan AP group create failed; "
            else:
                rollback_text = (
                    f"rollback succeeded: group '{group_name}'"
                    if rollback_ok
                    else f"rollback incomplete: manual cleanup of group '{group_name}'"
                )
                message = "update_wlan AP group create failed; "
            raise ValidationError(
                f"{message}{_controller_error_summary(exc)}; {rollback_text}"
            ) from exc
        if operation == "create_wlan":
            message = "create_wlan AP group write failed; "
        else:
            message = "update_wlan AP group update/create failed; "
        raise ValidationError(f"{message}{_controller_error_summary(exc)}") from exc
    return group_id, not bool(existing_group_id), existing_group


async def _rollback_scoped_wlan_failure(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    operation: str,
    failure: _WlanStepFailure,
    group_id: str,
    group_created: bool,
    previous_group: dict[str, Any] | None,
    wlan_id: str | None,
    wlan_write_succeeded: bool,
    restore_wlan: Callable[[], Awaitable[None]],
) -> None:
    """Restore the WLAN before its group, preserving the established errors."""
    rollback_errors: list[str] = []
    wlan_rollback_ok = await _restore_wlan_record(
        restore_wlan, wlan_id, wlan_write_succeeded, rollback_errors
    )
    group_rollback_ok = await _restore_group_if_wlan_restored(
        client,
        settings,
        site_id,
        group_id,
        group_created,
        previous_group,
        wlan_rollback_ok,
        rollback_errors,
    )
    _append_group_rollback_detail(operation, group_rollback_ok, rollback_errors)
    failure_text = f"{operation} {failure.step} failed; {_controller_error_summary(failure)}"
    if not wlan_rollback_ok or not group_rollback_ok:
        write_state = (
            "write was applied; state not rolled back; "
            if operation == "update_wlan" and wlan_write_succeeded
            else ""
        )
        label = "unknown" if wlan_id is None else wlan_id
        raise ValidationError(
            f"{failure_text}; {write_state}rollback incomplete: manual cleanup of WLAN "
            f"{label} / group {group_id}; {' | '.join(rollback_errors)}"
        )
    raise ValidationError(f"{failure_text}; WLAN and AP group rollback succeeded")


async def _restore_wlan_record(
    restore_wlan: Callable[[], Awaitable[None]],
    wlan_id: str | None,
    write_succeeded: bool,
    errors: list[str],
) -> bool:
    """Run the WLAN rollback step and collect its existing diagnostic."""
    if not write_succeeded:
        return True
    if wlan_id is None:
        errors.append(
            "rollback WLAN failed; status=unknown; controller_error=created WLAN ID unavailable"
        )
        return False
    try:
        await restore_wlan()
    except Exception as exc:
        errors.append(f"rollback WLAN failed; {_controller_error_summary(exc)}")
        return False
    return True


async def _restore_group_if_wlan_restored(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    group_id: str,
    group_created: bool,
    previous_group: dict[str, Any] | None,
    wlan_restored: bool,
    errors: list[str],
) -> bool:
    """Restore/remove the AP group only after its WLAN reference was restored."""
    if not wlan_restored:
        return False
    return await _rollback_ap_group(
        client, settings, site_id, group_id, group_created, previous_group, errors
    )


def _append_group_rollback_detail(operation: str, group_restored: bool, errors: list[str]) -> None:
    """Add the established fallback detail for an unexplained group rollback failure."""
    if operation == "update_wlan" and not group_restored and not errors:
        errors.append(
            "rollback AP group failed; status=unknown; "
            "controller_error=group is missing, protected, or restore was rejected"
        )


async def _create_wlan_record(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    wlan_data: dict[str, Any],
    ap_names_or_macs: list[str] | None,
    group_id: str,
    device_macs: list[str],
    group_created: bool,
    previous_group: dict[str, Any] | None,
) -> dict[str, Any]:
    """POST a WLAN and verify or roll back its optional AP-group assignment."""
    created_wlan_id: str | None = None
    write_succeeded = False
    try:
        try:
            response = await client.post(f"/ea/sites/{site_id}/rest/wlanconf", json_data=wlan_data)
        except Exception as exc:
            if ap_names_or_macs is None:
                raise
            raise _step_failure("WLAN POST", exc) from exc
        write_succeeded = True
        created_wlan = first_response_item(response)
        if ap_names_or_macs is not None:
            wlan_id = created_wlan.get("_id")
            created_wlan_id = str(wlan_id) if wlan_id else None
            if not wlan_id:
                raise _step_failure(
                    "read-back WLAN",
                    ValidationError("created WLAN response returned no identifier"),
                )
            created_wlan = await _verify_wlan_ap_group(
                client, settings, site_id, str(wlan_id), group_id, device_macs
            )
    except Exception as exc:
        if ap_names_or_macs is not None and group_id:
            failure = exc if isinstance(exc, _WlanStepFailure) else _step_failure("WLAN POST", exc)

            async def restore_wlan() -> None:
                """Delete the newly created WLAN during rollback."""
                await client.delete(f"/ea/sites/{site_id}/rest/wlanconf/{created_wlan_id}")

            await _rollback_scoped_wlan_failure(
                client,
                settings,
                site_id,
                "create_wlan",
                failure,
                group_id,
                group_created,
                previous_group,
                created_wlan_id,
                write_succeeded,
                restore_wlan,
            )
        raise
    return created_wlan


async def _update_wlan_record(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    wlan_id: str,
    current_wlan: dict[str, Any],
    update_data: dict[str, Any],
    ap_names_or_macs: list[str] | None,
    group_id: str,
    device_macs: list[str],
    group_created: bool,
    previous_group: dict[str, Any] | None,
) -> dict[str, Any]:
    """PUT a WLAN and verify or roll back its optional AP-group assignment."""
    write_succeeded = False
    try:
        try:
            response = await client.put(
                f"/ea/sites/{site_id}/rest/wlanconf/{wlan_id}", json_data=update_data
            )
        except Exception as exc:
            if ap_names_or_macs is None:
                raise
            raise _step_failure("WLAN PUT", exc) from exc
        write_succeeded = True
        updated_wlan = first_response_item(response)
        if ap_names_or_macs is not None:
            updated_wlan = await _verify_wlan_ap_group(
                client, settings, site_id, wlan_id, group_id, device_macs
            )
    except Exception as caught:
        if ap_names_or_macs is None:
            raise
        if ap_names_or_macs is not None and group_id:
            failure = (
                caught
                if isinstance(caught, _WlanStepFailure)
                else _step_failure("WLAN PUT", caught)
            )

            async def restore_wlan() -> None:
                """Restore the original WLAN record during rollback."""
                await client.put(
                    f"/ea/sites/{site_id}/rest/wlanconf/{wlan_id}", json_data=current_wlan
                )

            await _rollback_scoped_wlan_failure(
                client,
                settings,
                site_id,
                "update_wlan",
                failure,
                group_id,
                group_created,
                previous_group,
                wlan_id,
                write_succeeded,
                restore_wlan,
            )
        raise ValidationError(
            f"update_wlan WLAN PUT failed; {_controller_error_summary(caught)}"
        ) from caught
    return updated_wlan


def _validate_ap_selector_forms(
    ap_names_or_macs: list[str] | None,
    ap_group_ids: list[str] | None,
    ap_group_mode: str | None,
) -> None:
    """Reject mixing friendly AP selectors with explicit group parameters."""
    if ap_names_or_macs is not None and (ap_group_ids is not None or ap_group_mode is not None):
        raise ValidationError("Use ap_names_or_macs or AP group IDs/mode, not both")


def _validate_roaming_rssi_ranges(
    roaming_assistant_rssi: int | None, roaming_assistant_6e_rssi: int | None
) -> None:
    """Validate the supported 5 GHz and 6 GHz roaming thresholds."""
    for field, value in (
        ("roaming_assistant_rssi", roaming_assistant_rssi),
        ("roaming_assistant_6e_rssi", roaming_assistant_6e_rssi),
    ):
        if value is not None and not -90 <= value <= -60:
            raise ValidationError(f"{field} must be between -90 and -60 dBm, got {value}")


def _validate_create_wlan_options(
    security: str,
    password: str | None,
    wpa_mode: str,
    wpa_enc: str,
    wlan_bands: list[str] | None,
    pmf_mode: str | None,
) -> None:
    """Validate create-time security and band options in their established order."""
    valid_security = ["open", "wpapsk", "wpaeap"]
    if security not in valid_security:
        raise ValidationError(
            f"Invalid security type '{security}'. Must be one of: {valid_security}"
        )
    if security == "wpapsk" and not password:
        raise ValidationError("Password required for WPA/WPA2/WPA3 security")
    valid_wpa_modes = ["wpa", "wpa2", "wpa3"]
    if wpa_mode not in valid_wpa_modes:
        raise ValidationError(f"Invalid WPA mode '{wpa_mode}'. Must be one of: {valid_wpa_modes}")
    valid_wpa_enc = ["tkip", "ccmp", "ccmp-tkip"]
    if wpa_enc not in valid_wpa_enc:
        raise ValidationError(
            f"Invalid WPA encryption '{wpa_enc}'. Must be one of: {valid_wpa_enc}"
        )
    _validate_wlan_bands(wlan_bands)
    valid_pmf_modes = ["required", "optional", "disabled"]
    if pmf_mode is not None and pmf_mode not in valid_pmf_modes:
        raise ValidationError(f"Invalid pmf_mode '{pmf_mode}'. Must be one of: {valid_pmf_modes}")


def _validate_wlan_bands(wlan_bands: list[str] | None) -> None:
    """Validate the supported wireless band names."""
    if wlan_bands is None:
        return
    valid_bands = {"2g", "5g", "6g"}
    invalid = set(wlan_bands) - valid_bands
    if invalid:
        raise ValidationError(f"Invalid WLAN band(s): {invalid}. Must be from: {valid_bands}")
    if not wlan_bands:
        raise ValidationError("wlan_bands must contain at least one band")


def _effective_wpa_settings(
    wpa_mode: str,
    wlan_bands: list[str] | None,
    wpa3_support: bool | None,
    wpa3_transition: bool | None,
    pmf_mode: str | None,
) -> tuple[str, bool | None, bool | None, str | None]:
    """Apply existing WPA3 and 6 GHz defaults while preserving explicit values."""
    effective_mode = wpa_mode
    support = wpa3_support
    transition = wpa3_transition
    pmf = pmf_mode
    if wpa_mode == "wpa3":
        effective_mode = "wpa2"
        if support is None:
            support = True
        if transition is None:
            transition = False
        if pmf is None:
            pmf = "required"
    if wlan_bands and "6g" in wlan_bands:
        if support is None:
            support = True
        if transition is None:
            transition = False
        if pmf is None:
            pmf = "required"
    return effective_mode, support, transition, pmf


def _build_create_wlan_data(
    name: str,
    security: str,
    password: str | None,
    enabled: bool,
    is_guest: bool,
    hide_ssid: bool,
    client_isolation: bool,
    wpa_mode: str,
    wpa_enc: str,
    wpa3_support: bool | None,
    wpa3_transition: bool | None,
    pmf_mode: str | None,
    vlan_id: int | None,
    networkconf_id: str | None,
    ap_group_ids: list[str] | None,
    ap_group_mode: str | None,
    wlan_bands: list[str] | None,
    optimize_iot_wifi_connectivity: bool | None,
    minrate_ng_enabled: bool | None,
    minrate_ng_data_rate_kbps: int | None,
) -> dict[str, Any]:
    """Build the existing controller payload for a new WLAN."""
    data: dict[str, Any] = {
        "name": name,
        "security": security,
        "enabled": enabled,
        "is_guest": is_guest,
        "hide_ssid": hide_ssid,
        "l2_isolation": client_isolation,
    }
    if security == "wpapsk":
        data["x_passphrase"] = password
        data["wpa_mode"] = wpa_mode
        data["wpa_enc"] = wpa_enc
        if wpa3_support is not None:
            data["wpa3_support"] = wpa3_support
        if wpa3_transition is not None:
            data["wpa3_transition"] = wpa3_transition
        if pmf_mode is not None:
            data["pmf_mode"] = pmf_mode
    if vlan_id is not None:
        if not 1 <= vlan_id <= 4094:
            raise ValidationError(f"Invalid VLAN ID {vlan_id}. Must be between 1 and 4094")
        data["vlan"] = vlan_id
        data["vlan_enabled"] = True
    _apply_non_none_fields(
        data,
        {
            "networkconf_id": networkconf_id,
            "ap_group_ids": ap_group_ids,
            "ap_group_mode": ap_group_mode,
            "wlan_bands": wlan_bands,
            "optimize_iot_wifi_connectivity": optimize_iot_wifi_connectivity,
        },
    )
    if optimize_iot_wifi_connectivity:
        data["b_supported"] = True
        data["no2ghz_oui"] = False
    _apply_non_none_fields(
        data,
        {
            "minrate_ng_enabled": minrate_ng_enabled,
            "minrate_ng_data_rate_kbps": minrate_ng_data_rate_kbps,
        },
    )
    return data


def _apply_non_none_fields(data: dict[str, Any], fields: dict[str, Any]) -> None:
    """Append optional controller fields in their existing request order."""
    for key, value in fields.items():
        if value is not None:
            data[key] = value


def _validate_update_wlan_options(
    security: str | None,
    wpa_mode: str | None,
    wpa_enc: str | None,
    vlan_id: int | None,
    wlan_bands: list[str] | None,
) -> None:
    """Validate optional update fields in their existing error order."""
    if security is not None and security not in ["open", "wpapsk", "wpaeap"]:
        raise ValidationError(
            f"Invalid security type '{security}'. Must be one of: ['open', 'wpapsk', 'wpaeap']"
        )
    if wpa_mode is not None and wpa_mode not in ["wpa", "wpa2", "wpa3"]:
        raise ValidationError(
            f"Invalid WPA mode '{wpa_mode}'. Must be one of: ['wpa', 'wpa2', 'wpa3']"
        )
    if wpa_enc is not None and wpa_enc not in ["tkip", "ccmp", "ccmp-tkip"]:
        raise ValidationError(
            f"Invalid WPA encryption '{wpa_enc}'. Must be one of: ['tkip', 'ccmp', 'ccmp-tkip']"
        )
    if vlan_id is not None and not 1 <= vlan_id <= 4094:
        raise ValidationError(f"Invalid VLAN ID {vlan_id}. Must be between 1 and 4094")
    _validate_wlan_bands(wlan_bands)


def _build_wlan_update_data(
    existing_wlan: dict[str, Any],
    changes: dict[str, Any],
    ap_group_id: str,
) -> dict[str, Any]:
    """Merge caller changes into the existing WLAN using controller field names."""
    data = existing_wlan.copy()
    initial_fields = {
        "name": "name",
        "security": "security",
        "password": "x_passphrase",  # pragma: allowlist secret
        "enabled": "enabled",
        "is_guest": "is_guest",
        "wpa_mode": "wpa_mode",
        "wpa_enc": "wpa_enc",
    }
    _apply_non_none_fields(
        data, {target: changes[field] for field, target in initial_fields.items()}
    )
    if changes["vlan_id"] is not None:
        data["vlan"] = changes["vlan_id"]
        data["vlan_enabled"] = True
    network_fields = {
        "networkconf_id": "networkconf_id",
        "ap_group_ids": "ap_group_ids",
        "ap_group_mode": "ap_group_mode",
        "wlan_bands": "wlan_bands",
    }
    _apply_non_none_fields(
        data,
        {target: changes[field] for field, target in network_fields.items()},
    )
    if changes["optimize_iot_wifi_connectivity"] is not None:
        data["optimize_iot_wifi_connectivity"] = changes["optimize_iot_wifi_connectivity"]
        if changes["optimize_iot_wifi_connectivity"]:
            data["b_supported"] = True
            data["no2ghz_oui"] = False
    if changes["ap_names_or_macs"] is not None:
        data["ap_group_mode"] = "devices"
        data["ap_group_ids"] = [ap_group_id]
    _apply_non_none_fields(
        data,
        {
            "minrate_ng_enabled": changes["minrate_ng_enabled"],
            "minrate_ng_data_rate_kbps": changes["minrate_ng_data_rate_kbps"],
            "hide_ssid": changes["hide_ssid"],
            "l2_isolation": changes["client_isolation"],
        },
    )
    roaming_fields = {
        "roaming_assistant_enabled": "roaming_assistant_na_enabled",
        "roaming_assistant_rssi": "roaming_assistant_na_rssi",
        "roaming_assistant_6e_enabled": "roaming_assistant_6e_enabled",
        "roaming_assistant_6e_rssi": "roaming_assistant_6e_rssi",
        "fast_roaming_enabled": "fast_roaming_enabled",
        "bss_transition": "bss_transition",
    }
    _apply_non_none_fields(
        data, {target: changes[field] for field, target in roaming_fields.items()}
    )
    return data


async def _rollback_ap_group(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    group_id: str,
    group_created: bool,
    previous_group: dict[str, Any] | None,
    error_details: list[str] | None = None,
) -> bool:
    """Best-effort removal or restoration of a group after a WLAN write fails."""
    try:

        async def read_group() -> tuple[bool, dict[str, Any] | None]:
            """Read the group by ID and report whether it is visible."""
            groups = await _read_ap_groups(client, settings, site_id)
            group = next(
                (item for item in groups if str(item.get("_id") or item.get("id")) == group_id),
                None,
            )
            return group is not None, group

        group_found, group = await poll_until(read_group)
        if not group_found:
            if error_details is not None:
                error_details.append(
                    f"AP group {group_id!r} was not visible after polling; check it manually"
                )
            return False
        if group is None:
            return False
        if not _is_mutable_wlan_ap_group(group):
            return False
        if group_created:
            await _delete_ap_group_after_rollback(client, settings, site_id, group_id)
        elif previous_group is not None:
            restored = await _restore_ap_group_after_rollback(
                client,
                settings,
                site_id,
                group_id,
                previous_group,
            )
            if not restored:
                return False
        return True
    except Exception as exc:
        if error_details is not None:
            error_details.append(_controller_error_summary(exc))
        return False


async def _delete_ap_group_after_rollback(
    client: UniFiClient, settings: Settings, site_id: str, group_id: str
) -> None:
    """Delete a newly created AP group and make a short best-effort absence check."""
    site_uuid_to_name = getattr(client, "_site_uuid_to_name", None)
    site_name = (
        site_uuid_to_name.get(site_id, site_id) if isinstance(site_uuid_to_name, dict) else site_id
    )
    try:
        await client.delete(f"{settings.get_v2_api_path(site_name)}/apgroups/{group_id}")
    except ResourceNotFoundError:
        # Deleted groups can remain visible in v2 list responses for about a minute.
        return

    async def group_is_absent() -> tuple[bool, bool]:
        """Check whether the deleted group is absent from the current list."""
        groups = await _read_ap_groups(client, settings, site_id)
        absent = not any(str(item.get("_id") or item.get("id")) == group_id for item in groups)
        return absent, absent

    # HTTP 204 confirms DELETE; list visibility can lag well beyond this check.
    await poll_until(group_is_absent, attempts=2)


async def _restore_ap_group_after_rollback(
    client: UniFiClient,
    settings: Settings,
    site_id: str,
    group_id: str,
    previous_group: dict[str, Any],
) -> bool:
    """Restore prior AP members and poll for the expected membership."""
    previous_macs = [str(value) for value in (previous_group.get("device_macs") or [])]
    await _write_ap_group(
        client,
        settings,
        site_id,
        str(previous_group.get("name") or ""),
        previous_macs,
        group_id,
    )
    expected_macs = sorted(value.casefold() for value in previous_macs)

    async def group_members_restored() -> tuple[bool, bool]:
        """Check whether the prior, case-insensitive AP member set is restored."""
        groups = await _read_ap_groups(client, settings, site_id)
        restored = next(
            (item for item in groups if str(item.get("_id") or item.get("id")) == group_id),
            None,
        )
        actual_macs = sorted(
            str(value).casefold() for value in (restored or {}).get("device_macs", [])
        )
        matches = (
            restored is not None
            and _is_mutable_wlan_ap_group(restored)
            and actual_macs == expected_macs
        )
        return matches, matches

    restored, _ = await poll_until(group_members_restored)
    return restored


@read_tool
async def list_ap_groups(site_id: str, settings: Settings) -> list[dict[str, Any]]:
    """List AP groups for a site.

    The v2 `/apgroups` endpoint is confirmed by live read-only verification; its
    collection response is a plain JSON list.

    Args:
        site_id: Site identifier
        settings: Application settings

    Returns:
        AP group records
    """
    site_id = validate_site_id(site_id)
    async with UniFiClient(settings) as client:
        await client.authenticate()
        return await _read_ap_groups(client, settings, site_id)


@write_tool
async def create_wlan(
    site_id: str,
    name: str,
    security: str,
    settings: Settings,
    password: str | None = None,
    enabled: bool = True,
    is_guest: bool = False,
    wpa_mode: str = "wpa2",
    wpa_enc: str = "ccmp",
    vlan_id: int | None = None,
    networkconf_id: str | None = None,
    ap_group_ids: list[str] | None = None,
    ap_group_mode: str | None = None,
    ap_names_or_macs: list[str] | None = None,
    wlan_bands: list[str] | None = None,
    wpa3_support: bool | None = None,
    wpa3_transition: bool | None = None,
    pmf_mode: str | None = None,
    optimize_iot_wifi_connectivity: bool | None = None,
    minrate_ng_enabled: bool | None = None,
    minrate_ng_data_rate_kbps: int | None = None,
    hide_ssid: bool = False,
    client_isolation: bool = False,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Create a new wireless network (SSID).

    Args:
        site_id: Site identifier
        name: SSID name
        security: Security type (open, wpapsk, wpaeap)
        settings: Application settings
        password: WiFi password (required for wpapsk)
        enabled: Enable the WLAN immediately
        is_guest: Mark as guest network
        wpa_mode: WPA mode (wpa, wpa2, wpa3). Note: "wpa3" is translated to
            wpa_mode="wpa2" + wpa3_support=True — UniFi controllers do not
            accept wpa_mode="wpa3" directly.
        wpa_enc: WPA encryption (tkip, ccmp, ccmp-tkip)
        vlan_id: VLAN ID for network isolation
        networkconf_id: Network configuration ID to associate this SSID with
        ap_group_ids: List of AP group IDs to broadcast this SSID on
        ap_group_mode: AP group mode (groups, all). Required when using ap_group_ids.
        ap_names_or_macs: Exact AP names or MAC addresses to target. POST/PUT
            bodies and DELETE 204 behavior are confirmed live.
        wlan_bands: WiFi bands as list (e.g. ["2g"], ["5g"], ["6g"], ["2g", "5g"]).
            When "6g" is included, wpa3_support/wpa3_transition/pmf_mode are
            auto-inferred to meet the 802.11ax 6 GHz mandate unless explicitly set.
        wpa3_support: Enable WPA3 support. Auto-set True when wpa_mode="wpa3"
            or wlan_bands contains "6g".
        wpa3_transition: Enable WPA2/WPA3 transition (mixed) mode. Auto-set False
            for 6 GHz (transition mode is not permitted on 6 GHz).
        pmf_mode: Protected Management Frames mode ("required", "optional",
            "disabled"). Auto-set to "required" for 6 GHz (802.11ax mandate).
        optimize_iot_wifi_connectivity: Enable IoT WiFi optimizations
        minrate_ng_enabled: Enable minimum data rate for 2.4GHz
        minrate_ng_data_rate_kbps: Minimum 2.4GHz data rate in kbps (e.g. 1000)
        hide_ssid: Hide SSID from broadcast
        client_isolation: Enable client device isolation (prevents wireless clients
            from communicating with each other on this SSID)
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, validate but don't create the WLAN

    Returns:
        Created WLAN dictionary or dry-run result

    Raises:
        ConfirmationRequiredError: If confirm is not True
        ValidationError: If validation fails
    """
    site_id = validate_site_id(site_id)
    validate_confirmation(confirm, "wifi operation", dry_run)
    logger = get_logger(__name__, settings.log_level)

    _validate_ap_selector_forms(ap_names_or_macs, ap_group_ids, ap_group_mode)
    _validate_create_wlan_options(security, password, wpa_mode, wpa_enc, wlan_bands, pmf_mode)
    effective_wpa_mode, effective_wpa3_support, effective_wpa3_transition, effective_pmf_mode = (
        _effective_wpa_settings(
            wpa_mode,
            wlan_bands,
            wpa3_support,
            wpa3_transition,
            pmf_mode,
        )
    )
    wlan_data = _build_create_wlan_data(
        name,
        security,
        password,
        enabled,
        is_guest,
        hide_ssid,
        client_isolation,
        effective_wpa_mode,
        wpa_enc,
        effective_wpa3_support,
        effective_wpa3_transition,
        effective_pmf_mode,
        vlan_id,
        networkconf_id,
        ap_group_ids,
        ap_group_mode,
        wlan_bands,
        optimize_iot_wifi_connectivity,
        minrate_ng_enabled,
        minrate_ng_data_rate_kbps,
    )

    # Log parameters for audit (mask password)
    parameters = {
        "site_id": site_id,
        "name": name,
        "security": security,
        "enabled": enabled,
        "is_guest": is_guest,
        "vlan_id": vlan_id,
        "networkconf_id": networkconf_id,
        "ap_group_ids": ap_group_ids,
        "ap_names_or_macs": ap_names_or_macs,
        "wlan_bands": wlan_bands,
        "hide_ssid": hide_ssid,
        "password": "***MASKED***" if password else None,
    }

    if dry_run and ap_names_or_macs is None:
        logger.info(
            sanitize_log_message(f"DRY RUN: Would create WLAN '{name}' in site '{site_id}'")
        )
        log_audit(
            operation="create_wlan",
            parameters=parameters,
            result="dry_run",
            site_id=site_id,
            dry_run=True,
        )
        # Don't include password in dry-run output
        safe_data = {k: v for k, v in wlan_data.items() if k != "x_passphrase"}
        return {"dry_run": True, "would_create": safe_data}

    try:
        async with UniFiClient(settings) as client:
            await client.authenticate()

            group_id = ""
            group_created = False
            previous_group = None
            device_macs: list[str] = []
            if ap_names_or_macs is not None:
                existing_wlans = _response_items(
                    await client.get(f"/ea/sites/{site_id}/rest/wlanconf")
                )
                _validate_ap_target_name(existing_wlans, name)
                group_name, existing_group_id, device_macs, existing_group = (
                    await _prepare_scoped_ap_group(
                        client,
                        settings,
                        site_id,
                        "create_wlan",
                        name,
                        ap_names_or_macs,
                        existing_wlans,
                    )
                )
                if dry_run:
                    planned_data = dict(wlan_data)
                    planned_data["ap_group_mode"] = "devices"
                    if existing_group_id:
                        planned_data["ap_group_ids"] = [existing_group_id]
                    safe_data = {k: v for k, v in planned_data.items() if k != "x_passphrase"}
                    return {
                        "dry_run": True,
                        "would_create": safe_data,
                        "ap_group": {
                            "name": group_name,
                            "group_id": existing_group_id or None,
                            "device_macs": device_macs,
                            "will_create": not bool(existing_group_id),
                        },
                    }
                group_id, group_created, previous_group = await _write_scoped_ap_group(
                    client,
                    settings,
                    site_id,
                    "create_wlan",
                    group_name,
                    device_macs,
                    existing_group_id,
                    existing_group,
                )
                wlan_data["ap_group_mode"] = "devices"
                wlan_data["ap_group_ids"] = [group_id]

            if dry_run:
                safe_data = {k: v for k, v in wlan_data.items() if k != "x_passphrase"}
                return {"dry_run": True, "would_create": safe_data}

            created_wlan = await _create_wlan_record(
                client,
                settings,
                site_id,
                wlan_data,
                ap_names_or_macs,
                group_id,
                device_macs,
                group_created,
                previous_group,
            )

            logger.info(sanitize_log_message(f"Created WLAN '{name}' in site '{site_id}'"))
            log_audit(
                operation="create_wlan",
                parameters=parameters,
                result="success",
                site_id=site_id,
            )

            return _redact_wlan(created_wlan)

    except Exception as e:
        logger.error(sanitize_log_message(f"Failed to create WLAN '{name}': {e}"))
        log_audit(
            operation="create_wlan",
            parameters=parameters,
            result="failed",
            site_id=site_id,
        )
        raise


@write_tool
async def update_wlan(
    site_id: str,
    wlan_id: str,
    settings: Settings,
    name: str | None = None,
    security: str | None = None,
    password: str | None = None,
    enabled: bool | None = None,
    is_guest: bool | None = None,
    wpa_mode: str | None = None,
    wpa_enc: str | None = None,
    vlan_id: int | None = None,
    networkconf_id: str | None = None,
    ap_group_ids: list[str] | None = None,
    ap_group_mode: str | None = None,
    ap_names_or_macs: list[str] | None = None,
    wlan_bands: list[str] | None = None,
    optimize_iot_wifi_connectivity: bool | None = None,
    minrate_ng_enabled: bool | None = None,
    minrate_ng_data_rate_kbps: int | None = None,
    hide_ssid: bool | None = None,
    client_isolation: bool | None = None,
    roaming_assistant_enabled: bool | None = None,
    roaming_assistant_rssi: int | None = None,
    roaming_assistant_6e_enabled: bool | None = None,
    roaming_assistant_6e_rssi: int | None = None,
    fast_roaming_enabled: bool | None = None,
    bss_transition: bool | None = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Update an existing wireless network.

    Args:
        site_id: Site identifier
        wlan_id: WLAN ID
        settings: Application settings
        name: New SSID name
        security: New security type (open, wpapsk, wpaeap)
        password: New WiFi password
        enabled: Enable/disable the WLAN
        is_guest: Mark as guest network
        wpa_mode: New WPA mode (wpa, wpa2, wpa3)
        wpa_enc: New WPA encryption (tkip, ccmp, ccmp-tkip)
        vlan_id: New VLAN ID
        networkconf_id: Network configuration ID to associate this SSID with
        ap_group_ids: List of AP group IDs to broadcast this SSID on
        ap_group_mode: AP group mode (groups, all)
        ap_names_or_macs: Exact AP names or MAC addresses to target. POST/PUT
            bodies and DELETE 204 behavior are confirmed live.
        wlan_bands: WiFi bands as list (e.g. ["2g"], ["5g"], ["2g", "5g"])
        optimize_iot_wifi_connectivity: Enable IoT WiFi optimizations
        minrate_ng_enabled: Enable minimum data rate for 2.4GHz (forces efficient
            clients off low rates that hog airtime)
        minrate_ng_data_rate_kbps: Minimum 2.4GHz data rate in kbps (e.g. 6000-12000)
        hide_ssid: Hide/show SSID from broadcast
        client_isolation: Enable/disable client device isolation
        roaming_assistant_enabled: Enable/disable the 5GHz roaming
            assistant, which nudges clients holding a weaker signal than
            the threshold toward a better AP (maps to
            ``roaming_assistant_na_enabled``)
        roaming_assistant_rssi: 5GHz roaming threshold in dBm, -90..-60
            (maps to ``roaming_assistant_na_rssi``)
        roaming_assistant_6e_enabled: Enable/disable the 6GHz roaming
            assistant (maps to ``roaming_assistant_6e_enabled``)
        roaming_assistant_6e_rssi: 6GHz roaming threshold in dBm, -90..-60
            (maps to ``roaming_assistant_6e_rssi``)
        fast_roaming_enabled: Enable/disable 802.11r Fast BSS Transition
            (maps to ``fast_roaming_enabled``)
        bss_transition: Enable/disable 802.11v BSS Transition Management,
            which lets APs steer clients to a better AP
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, validate but don't update the WLAN

    Returns:
        Updated WLAN dictionary or dry-run result

    Raises:
        ConfirmationRequiredError: If confirm is not True
        ResourceNotFoundError: If WLAN not found
    """
    site_id = validate_site_id(site_id)
    validate_confirmation(confirm, "wifi operation", dry_run)

    _validate_ap_selector_forms(ap_names_or_macs, ap_group_ids, ap_group_mode)
    _validate_roaming_rssi_ranges(roaming_assistant_rssi, roaming_assistant_6e_rssi)
    _validate_update_wlan_options(security, wpa_mode, wpa_enc, vlan_id, wlan_bands)
    logger = get_logger(__name__, settings.log_level)

    parameters = {
        "site_id": site_id,
        "wlan_id": wlan_id,
        "name": name,
        "security": security,
        "enabled": enabled,
        "is_guest": is_guest,
        "vlan_id": vlan_id,
        "networkconf_id": networkconf_id,
        "ap_group_ids": ap_group_ids,
        "ap_names_or_macs": ap_names_or_macs,
        "wlan_bands": wlan_bands,
        "minrate_ng_enabled": minrate_ng_enabled,
        "minrate_ng_data_rate_kbps": minrate_ng_data_rate_kbps,
        "hide_ssid": hide_ssid,
        "client_isolation": client_isolation,
        "roaming_assistant_enabled": roaming_assistant_enabled,
        "roaming_assistant_rssi": roaming_assistant_rssi,
        "roaming_assistant_6e_enabled": roaming_assistant_6e_enabled,
        "roaming_assistant_6e_rssi": roaming_assistant_6e_rssi,
        "fast_roaming_enabled": fast_roaming_enabled,
        "bss_transition": bss_transition,
        "password": "***MASKED***" if password else None,
    }

    if dry_run and ap_names_or_macs is None:
        return dry_run_update_result(
            logger,
            "update_wlan",
            parameters,
            site_id,
            f"DRY RUN: Would update WLAN '{wlan_id}' in site '{site_id}'",
        )

    try:
        async with UniFiClient(settings) as client:
            # Get existing WLAN (response may be auto-unwrapped list or wrapped dict)
            await client.authenticate()
            response = await client.get(f"/ea/sites/{site_id}/rest/wlanconf")
            if isinstance(response, list):
                wlans_data: list[dict[str, Any]] = response
            else:
                wlans_data = response.get("data", [])

            existing_wlan = None
            for wlan in wlans_data:
                if wlan.get("_id") == wlan_id:
                    existing_wlan = wlan
                    break

            if not existing_wlan:
                raise ResourceNotFoundError("wlan", wlan_id)

            ap_group_id = ""
            ap_group_created = False
            previous_group = None
            ap_device_macs: list[str] = []
            ap_group_plan: dict[str, Any] | None = None
            ap_group_note: str | None = None
            if ap_names_or_macs is not None:
                target_wlan_name = name or str(existing_wlan.get("name", ""))
                _validate_ap_target_name(wlans_data, target_wlan_name, wlan_id)
                group_name, existing_group_id, ap_device_macs, existing_group = (
                    await _prepare_scoped_ap_group(
                        client,
                        settings,
                        site_id,
                        "update_wlan",
                        target_wlan_name,
                        ap_names_or_macs,
                        wlans_data,
                        existing_wlan,
                    )
                )
                ap_group_plan = {
                    "name": group_name,
                    "group_id": existing_group_id or None,
                    "device_macs": ap_device_macs,
                    "will_create": not bool(existing_group_id),
                }
                if dry_run:
                    return {
                        "dry_run": True,
                        "would_update": parameters,
                        "ap_group": ap_group_plan,
                    }
                ap_group_id, ap_group_created, previous_group = await _write_scoped_ap_group(
                    client,
                    settings,
                    site_id,
                    "update_wlan",
                    group_name,
                    ap_device_macs,
                    existing_group_id,
                    existing_group,
                )

            update_data = _build_wlan_update_data(
                existing_wlan,
                {
                    "name": name,
                    "security": security,
                    "password": password,
                    "enabled": enabled,
                    "is_guest": is_guest,
                    "wpa_mode": wpa_mode,
                    "wpa_enc": wpa_enc,
                    "vlan_id": vlan_id,
                    "networkconf_id": networkconf_id,
                    "ap_group_ids": ap_group_ids,
                    "ap_group_mode": ap_group_mode,
                    "ap_names_or_macs": ap_names_or_macs,
                    "wlan_bands": wlan_bands,
                    "optimize_iot_wifi_connectivity": optimize_iot_wifi_connectivity,
                    "minrate_ng_enabled": minrate_ng_enabled,
                    "minrate_ng_data_rate_kbps": minrate_ng_data_rate_kbps,
                    "hide_ssid": hide_ssid,
                    "client_isolation": client_isolation,
                    "roaming_assistant_enabled": roaming_assistant_enabled,
                    "roaming_assistant_rssi": roaming_assistant_rssi,
                    "roaming_assistant_6e_enabled": roaming_assistant_6e_enabled,
                    "roaming_assistant_6e_rssi": roaming_assistant_6e_rssi,
                    "fast_roaming_enabled": fast_roaming_enabled,
                    "bss_transition": bss_transition,
                },
                ap_group_id,
            )

            updated_wlan = await _update_wlan_record(
                client,
                settings,
                site_id,
                wlan_id,
                existing_wlan,
                update_data,
                ap_names_or_macs,
                ap_group_id,
                ap_device_macs,
                ap_group_created,
                previous_group,
            )

            logger.info(sanitize_log_message(f"Updated WLAN '{wlan_id}' in site '{site_id}'"))
            log_audit(
                operation="update_wlan",
                parameters=parameters,
                result="success",
                site_id=site_id,
            )

            result = _redact_wlan(updated_wlan)
            if ap_names_or_macs is not None:
                result["ap_group_action"] = "created" if ap_group_created else "updated"
                if ap_group_created:
                    result["ap_group_note"] = ap_group_note or (
                        "Created a new group because the existing group was not an "
                        "unshared tool-created group"
                    )
            return result

    except Exception as e:
        logger.error(sanitize_log_message(f"Failed to update WLAN '{wlan_id}': {e}"))
        log_audit(
            operation="update_wlan",
            parameters=parameters,
            result="failed",
            site_id=site_id,
        )
        raise


@write_tool
async def delete_wlan(
    site_id: str,
    wlan_id: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Delete a wireless network.

    Args:
        site_id: Site identifier
        wlan_id: WLAN ID
        settings: Application settings
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, validate but don't delete the WLAN

    Returns:
        Deletion result dictionary

    Raises:
        ConfirmationRequiredError: If confirm is not True
        ResourceNotFoundError: If WLAN not found
    """
    site_id = validate_site_id(site_id)
    validate_confirmation(confirm, "wifi operation", dry_run)
    logger = get_logger(__name__, settings.log_level)

    parameters = {"site_id": site_id, "wlan_id": wlan_id}

    if dry_run:
        logger.info(
            sanitize_log_message(f"DRY RUN: Would delete WLAN '{wlan_id}' from site '{site_id}'")
        )
        log_audit(
            operation="delete_wlan",
            parameters=parameters,
            result="dry_run",
            site_id=site_id,
            dry_run=True,
        )
        return {"dry_run": True, "would_delete": wlan_id}

    try:
        async with UniFiClient(settings) as client:
            await client.authenticate()

            # Verify WLAN exists before deleting
            response = await client.get(f"/ea/sites/{site_id}/rest/wlanconf")
            if isinstance(response, list):
                wlans_data: list[dict[str, Any]] = response
            else:
                wlans_data = response.get("data", [])

            wlan_exists = any(wlan.get("_id") == wlan_id for wlan in wlans_data)
            if not wlan_exists:
                raise ResourceNotFoundError("wlan", wlan_id)

            response = await client.delete(f"/ea/sites/{site_id}/rest/wlanconf/{wlan_id}")

            logger.info(sanitize_log_message(f"Deleted WLAN '{wlan_id}' from site '{site_id}'"))
            log_audit(
                operation="delete_wlan",
                parameters=parameters,
                result="success",
                site_id=site_id,
            )

            return {"success": True, "deleted_wlan_id": wlan_id}

    except Exception as e:
        logger.error(sanitize_log_message(f"Failed to delete WLAN '{wlan_id}': {e}"))
        log_audit(
            operation="delete_wlan",
            parameters=parameters,
            result="failed",
            site_id=site_id,
        )
        raise


@read_tool
async def get_wlan_statistics(
    site_id: str,
    settings: Settings,
    wlan_id: str | None = None,
) -> dict[str, Any]:
    """Get WiFi usage statistics.

    Args:
        site_id: Site identifier
        settings: Application settings
        wlan_id: Optional WLAN ID to filter statistics

    Returns:
        WLAN statistics dictionary
    """
    site_id = validate_site_id(site_id)
    logger = get_logger(__name__, settings.log_level)

    async with UniFiClient(settings) as client:
        await client.authenticate()

        # Get WLANs
        wlans_response = await client.get(f"/ea/sites/{site_id}/rest/wlanconf")
        wlans_data = (
            wlans_response if isinstance(wlans_response, list) else wlans_response.get("data", [])
        )

        # Get active clients
        clients_response = await client.get(f"/ea/sites/{site_id}/sta")
        clients_data = (
            clients_response
            if isinstance(clients_response, list)
            else clients_response.get("data", [])
        )

        # Calculate statistics per WLAN
        wlan_stats = []
        for wlan in wlans_data:
            wlan_identifier = wlan.get("_id")
            wlan_name = wlan.get("name")

            # Skip if filtering by WLAN ID and this isn't it
            if wlan_id and wlan_identifier != wlan_id:
                continue

            # Count clients on this WLAN by SSID. The old predicate also
            # accepted any wireless client ("or is_wired is False"), which
            # attributed every wireless client — and their combined traffic —
            # to every WLAN, including disabled ones.
            clients_on_wlan = [c for c in clients_data if c.get("essid") == wlan_name]

            # Calculate total bandwidth
            total_tx = sum(c.get("tx_bytes", 0) for c in clients_on_wlan)
            total_rx = sum(c.get("rx_bytes", 0) for c in clients_on_wlan)

            wlan_stats.append(
                {
                    "wlan_id": wlan_identifier,
                    "name": wlan_name,
                    "enabled": wlan.get("enabled", False),
                    "security": wlan.get("security"),
                    "is_guest": wlan.get("is_guest", False),
                    "client_count": len(clients_on_wlan),
                    "total_tx_bytes": total_tx,
                    "total_rx_bytes": total_rx,
                    "total_bytes": total_tx + total_rx,
                }
            )

        logger.info(sanitize_log_message(f"Retrieved WLAN statistics for site '{site_id}'"))

        if wlan_id:
            return wlan_stats[0] if wlan_stats else {}
        else:
            return {"site_id": site_id, "wlans": wlan_stats}
