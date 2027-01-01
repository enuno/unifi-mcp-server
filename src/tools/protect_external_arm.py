"""MCP tools for UniFi Protect external arm profiles (Protect 7.4.96, 7.4.110 PINs).

These are the external Alarm Manager profiles at
``/v1/external/arm-profiles``. They are a different surface from the local
arm-profile family in ``protect_alarm.py``. Read
``nvr.featureFlags.useExternalAlarmManager`` first to know which family
applies.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import ValidationError as PydanticValidationError
from pydantic import WithJsonSchema

from ..api import ProtectClient
from ..config import Settings
from ..models import ProtectExternalArmProfile, ProtectExternalArmProfilePins
from ..utils import (
    ValidationError,
    get_logger,
    sanitize_log_message,
    validate_limit_offset,
    validate_path_segment,
)
from ..utils.sanitize import sanitize_credentials
from ..utils.tool_kind import read_tool, write_tool
from ..utils.validators import coerce_bool, validate_confirmation

# ``pin_codes`` (Protect 7.4.110) is listed explicitly: casefolding does not
# remove the underscore, so "pincodes" alone would let it through.
_PIN_KEYS = frozenset({"pin", "pin_code", "pin_codes", "pincode", "pincodes"})
_MAX_DELAY_SECONDS = 3600


def _validate_profile_id(arm_profile_id: str) -> str:
    """Validate an external arm profile ID before it is interpolated into a path.

    The pinned Protect 7.4.96 specification constrains the ``{id}`` path
    parameter to ``^[0-9A-Za-z-]+$`` with a 64-character maximum. This applies
    the repository's standard path-segment validator, the same one the sibling
    Protect tools use for their own path parameters. It rejects ``/``, ``..``
    and query characters, so a caller-supplied ID cannot retarget the request
    at another route.

    Args:
        arm_profile_id: External arm profile identifier supplied by the caller

    Returns:
        The stripped, validated identifier

    Raises:
        ValidationError: If the identifier is empty or is not a plain path segment
    """
    return validate_path_segment(arm_profile_id, "arm_profile_id")


def _validate_delay(delay: int, label: str) -> int:
    if not 0 <= delay <= _MAX_DELAY_SECONDS:
        raise ValidationError(f"{label} must be between 0 and {_MAX_DELAY_SECONDS} seconds")
    return delay


def _strip_pin_fields(value: Any) -> Any:
    """Drop PIN-bearing keys from nested mappings so they never leave the tool."""
    if isinstance(value, dict):
        return {
            key: _strip_pin_fields(item)
            for key, item in value.items()
            if key.casefold() not in _PIN_KEYS
        }
    if isinstance(value, list):
        return [_strip_pin_fields(item) for item in value]
    return value


#: Published argument schemas, copied from the pinned Protect 7.4.110
#: ``externalArmProfileRequest``/``externalArmProfilePatch``, so MCP clients
#: and the agent card see the real contract (``additionalProperties: false``,
#: four-digit codes, at most 50 entries). The runtime type is deliberately
#: ``Any``: validation happens in :func:`_pin_fields`, which never echoes the
#: submitted value. Typed parameters would be rejected earlier, by pydantic
#: in the MCP layer, with ``input_value=<the PIN>`` in the error text.
_PIN_CODES_JSON_SCHEMA: dict[str, Any] = {
    "anyOf": [
        {
            "type": "array",
            "maxItems": 50,
            "items": {
                "type": "object",
                "required": ["title", "code"],
                "properties": {
                    "title": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 100,
                        "pattern": "\\S",
                        "description": "Unique within the profile, ignoring case.",
                    },
                    "code": {
                        "type": "string",
                        "minLength": 4,
                        "maxLength": 4,
                        "pattern": "^\\d{4}$",
                        "description": "Unique within the profile.",
                    },
                },
                "additionalProperties": False,
            },
        },
        {"type": "null"},
    ]
}
_PIN_CODE_JSON_SCHEMA: dict[str, Any] = {
    "anyOf": [
        {"type": "string", "minLength": 4, "maxLength": 6, "pattern": "^\\d{4,6}$"},
        {"type": "null"},
    ]
}
PinCodesArg = Annotated[Any, WithJsonSchema(_PIN_CODES_JSON_SCHEMA)]
PinCodeArg = Annotated[Any, WithJsonSchema(_PIN_CODE_JSON_SCHEMA)]


def _pin_fields(pin_codes: Any, pin_code: Any) -> dict[str, Any]:
    """Validate the PIN arguments against the Protect 7.4.110 request schema.

    Returns the request fragment to merge into the payload: ``pin_codes`` as
    ``[{"title", "code"}, ...]`` (at most 50, unique titles ignoring case,
    unique four-digit codes) or the deprecated ``pin_code`` (4-6 digits).
    The specification forbids sending both, so that is refused here rather
    than left for the console to reject.
    """
    try:
        pins = ProtectExternalArmProfilePins.model_validate(
            {"pin_codes": pin_codes, "pin_code": pin_code}
        )
    except PydanticValidationError as exc:
        # Report the failing location and rule, never the submitted value:
        # pydantic's default message echoes the input, which is a PIN.
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'pins'}: {error['msg']}"
            for error in exc.errors(include_input=False)
        )
        raise ValidationError(f"Invalid PIN arguments: {problems}") from None
    fragment: dict[str, Any] = {}
    if pins.pin_codes is not None:
        fragment["pin_codes"] = [entry.model_dump() for entry in pins.pin_codes]
    if pins.pin_code is not None:
        fragment["pin_code"] = pins.pin_code
    return fragment


def _preview_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """A dry-run preview of ``payload`` with every PIN value redacted."""
    return sanitize_credentials(payload)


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


def _serialize_profile(item: dict[str, Any]) -> dict[str, Any]:
    cleaned = _strip_pin_fields(item)
    if not isinstance(cleaned, dict):
        return {}
    return ProtectExternalArmProfile.model_validate(cleaned).model_dump(by_alias=True)


@read_tool
async def list_protect_external_arm_profiles(
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List UniFi Protect external Alarm Manager arm profiles.

    For the profiles stored on the local console use `list_protect_arm_profiles` instead.

    Use when ``nvr.featureFlags.useExternalAlarmManager`` is true. These
    profiles are not the local ``arm-profiles`` family.

    The Protect 7.4.96 specification defines this route with no query
    parameters and a bare-array response, so the console applies no
    server-side window. ``limit`` and ``offset`` are therefore applied to the
    returned collection locally, and ``totalCount`` reports the size of the
    whole collection while ``count`` reports the size of this page.

    Args:
        settings: Application settings
        limit: Maximum number of profiles to return
        offset: Number of profiles to skip
    """
    logger = get_logger(__name__, settings.log_level)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with ProtectClient(settings) as client:
        await client.authenticate()
        # The pinned Protect 7.4.96 specification declares no query parameters
        # for this route and defines its 200 response as a bare array, so the
        # console applies no server-side window and `limit`/`offset` sent as
        # query parameters are never honoured. Request the whole collection and
        # page it here. Forwarding the parameters as well would page twice and
        # silently drop rows whenever a console does honour them.
        response = await client.get(
            settings.get_protect_integration_path("external/arm-profiles"),
        )

    data = _extract_collection(response)
    profiles = [_serialize_profile(item) for item in data]
    total_count = len(profiles)
    page = profiles[final_offset : final_offset + final_limit]
    logger.info(
        sanitize_log_message(f"Listed {len(page)} of {total_count} Protect external arm profiles")
    )
    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": len(page),
        "totalCount": total_count,
        "data": page,
    }


@read_tool
async def get_protect_external_arm_profile(
    arm_profile_id: str, settings: Settings
) -> dict[str, Any]:
    """Get a single UniFi Protect external arm profile.

    Args:
        arm_profile_id: External arm profile identifier
        settings: Application settings
    """
    logger = get_logger(__name__, settings.log_level)
    arm_profile_id = _validate_profile_id(arm_profile_id)

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.get(
            settings.get_protect_integration_path(f"external/arm-profiles/{arm_profile_id}")
        )

    profile = _serialize_profile(_extract_item(response))
    logger.info(sanitize_log_message(f"Retrieved Protect external arm profile {arm_profile_id}"))
    return profile


@write_tool
async def create_protect_external_arm_profile(
    settings: Settings,
    title: str,
    activation_delay: int | None = None,
    deactivation_delay: int | None = None,
    schedule: dict[str, Any] | None = None,
    pin_codes: PinCodesArg = None,
    pin_code: PinCodeArg = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Create an external Alarm Manager arm profile.

    PIN values are write-only: they are sent to the console, redacted from
    the dry-run preview and the audit record, and never returned. Read
    ``has_pin`` on the result to confirm a PIN was set.

    Args:
        settings: Application settings
        title: Profile title
        activation_delay: Arm delay in seconds (0-3600)
        deactivation_delay: Disarm delay in seconds (0-3600)
        schedule: Optional weekly schedule object from the Protect spec
        pin_codes: Protect 7.4.110 PINs, a list of up to 50
            ``{"title": ..., "code": "1234"}`` entries; any one arms and
            disarms the profile. Titles are unique ignoring case, codes are
            unique four-digit strings. Cannot be combined with ``pin_code``.
        pin_code: Deprecated single PIN of 4-6 digits (stored by the console
            as one PIN titled "PIN 1"). Prefer ``pin_codes``.
        confirm: Must be true to apply the change (required unless dry_run)
        dry_run: Preview the change without applying it
    """
    validate_confirmation(confirm, "create Protect external arm profile", dry_run)
    logger = get_logger(__name__, settings.log_level)
    title = title.strip()
    if not title:
        raise ValidationError("title is required")

    payload: dict[str, Any] = {"title": title}
    if activation_delay is not None:
        payload["activation_delay"] = _validate_delay(activation_delay, "activation_delay")
    if deactivation_delay is not None:
        payload["deactivation_delay"] = _validate_delay(deactivation_delay, "deactivation_delay")
    if schedule is not None:
        payload["schedule"] = schedule
    payload.update(_pin_fields(pin_codes, pin_code))

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "create_protect_external_arm_profile",
            "payload": _preview_payload(payload),
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.post(
            settings.get_protect_integration_path("external/arm-profiles"),
            json_data=payload,
        )

    profile = _serialize_profile(_extract_item(response))
    logger.info(sanitize_log_message("Created Protect external arm profile"))
    return profile


@write_tool
async def update_protect_external_arm_profile(
    arm_profile_id: str,
    settings: Settings,
    title: str | None = None,
    activation_delay: int | None = None,
    deactivation_delay: int | None = None,
    schedule: dict[str, Any] | None = None,
    pin_codes: PinCodesArg = None,
    pin_code: PinCodeArg = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Update an external Alarm Manager arm profile.

    Omitted fields are left unchanged, including the profile's PINs. PIN
    values are write-only: redacted from the dry-run preview and the audit
    record, and never returned.

    Args:
        arm_profile_id: External arm profile identifier
        settings: Application settings
        title: New title (cannot be cleared)
        activation_delay: Arm delay in seconds (0-3600)
        deactivation_delay: Disarm delay in seconds (0-3600)
        schedule: Replacement weekly schedule
        pin_codes: Protect 7.4.110 replacement PIN list: replaces every PIN
            of the profile, in order. Pass an empty list to clear all PINs.
            Same entry rules as on create. Cannot be combined with
            ``pin_code``.
        pin_code: Deprecated single PIN of 4-6 digits. The console refuses it
            as a conflict on a profile that holds more than one PIN. To clear
            PINs use ``pin_codes=[]``, which the spec accepts for every
            profile: a tool argument cannot tell an explicit null from an
            omitted one, so ``pin_code=None`` always means "keep".
        confirm: Must be true to apply the change (required unless dry_run)
        dry_run: Preview the change without applying it
    """
    validate_confirmation(confirm, "update Protect external arm profile", dry_run)
    logger = get_logger(__name__, settings.log_level)
    arm_profile_id = _validate_profile_id(arm_profile_id)

    payload: dict[str, Any] = {}
    if title is not None:
        title = title.strip()
        if not title:
            raise ValidationError("title cannot be empty")
        payload["title"] = title
    if activation_delay is not None:
        payload["activation_delay"] = _validate_delay(activation_delay, "activation_delay")
    if deactivation_delay is not None:
        payload["deactivation_delay"] = _validate_delay(deactivation_delay, "deactivation_delay")
    if schedule is not None:
        payload["schedule"] = schedule
    payload.update(_pin_fields(pin_codes, pin_code))

    if not payload:
        raise ValidationError(
            "No updates provided: pass at least one of title, activation_delay, "
            "deactivation_delay, schedule, pin_codes, pin_code"
        )

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "update_protect_external_arm_profile",
            "arm_profile_id": arm_profile_id,
            "payload": _preview_payload(payload),
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.patch(
            settings.get_protect_integration_path(f"external/arm-profiles/{arm_profile_id}"),
            json_data=payload,
        )

    profile = _serialize_profile(_extract_item(response))
    logger.info(sanitize_log_message(f"Updated Protect external arm profile {arm_profile_id}"))
    return profile


@write_tool
async def delete_protect_external_arm_profile(
    arm_profile_id: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Delete an external Alarm Manager arm profile.

    Args:
        arm_profile_id: External arm profile identifier
        settings: Application settings
        confirm: Must be true to apply the change (required unless dry_run)
        dry_run: Preview the change without applying it
    """
    validate_confirmation(confirm, "delete Protect external arm profile", dry_run)
    logger = get_logger(__name__, settings.log_level)
    arm_profile_id = _validate_profile_id(arm_profile_id)

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "delete_protect_external_arm_profile",
            "arm_profile_id": arm_profile_id,
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        await client.delete(
            settings.get_protect_integration_path(f"external/arm-profiles/{arm_profile_id}")
        )

    logger.info(sanitize_log_message(f"Deleted Protect external arm profile {arm_profile_id}"))
    return {"success": True, "arm_profile_id": arm_profile_id}


@write_tool
async def arm_protect_external_arm_profile(
    arm_profile_id: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Arm an external Alarm Manager profile.

    To disarm use `disarm_protect_external_arm_profile` instead. For the alarm on the local
    Protect console use `enable_protect_alarm` instead.

    This changes the live security posture of the space. Confirm the
    target profile first. Mock-tested only; not live-verified.

    Args:
        arm_profile_id: External arm profile identifier
        settings: Application settings
        confirm: Must be true to apply the change (required unless dry_run)
        dry_run: Preview the change without applying it
    """
    validate_confirmation(confirm, "arm Protect external arm profile", dry_run)
    logger = get_logger(__name__, settings.log_level)
    arm_profile_id = _validate_profile_id(arm_profile_id)

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "arm_protect_external_arm_profile",
            "arm_profile_id": arm_profile_id,
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.post(
            settings.get_protect_integration_path(
                f"external/arm-profiles/{arm_profile_id}/actions/arm"
            )
        )

    logger.info(sanitize_log_message(f"Armed Protect external arm profile {arm_profile_id}"))
    return {
        "success": True,
        "arm_profile_id": arm_profile_id,
        "response": _serialize_profile(_extract_item(response)) if response else {},
    }


@write_tool
async def disarm_protect_external_arm_profile(
    arm_profile_id: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Disarm an external Alarm Manager profile.

    To arm use `arm_protect_external_arm_profile` instead. For the alarm on the local
    Protect console use `disable_protect_alarm` instead.

    This changes the live security posture of the space. Mock-tested only;
    not live-verified.

    Args:
        arm_profile_id: External arm profile identifier
        settings: Application settings
        confirm: Must be true to apply the change (required unless dry_run)
        dry_run: Preview the change without applying it
    """
    validate_confirmation(confirm, "disarm Protect external arm profile", dry_run)
    logger = get_logger(__name__, settings.log_level)
    arm_profile_id = _validate_profile_id(arm_profile_id)

    if coerce_bool(dry_run):
        return {
            "dry_run": True,
            "operation": "disarm_protect_external_arm_profile",
            "arm_profile_id": arm_profile_id,
        }

    async with ProtectClient(settings) as client:
        await client.authenticate()
        response = await client.post(
            settings.get_protect_integration_path(
                f"external/arm-profiles/{arm_profile_id}/actions/disarm"
            )
        )

    logger.info(sanitize_log_message(f"Disarmed Protect external arm profile {arm_profile_id}"))
    return {
        "success": True,
        "arm_profile_id": arm_profile_id,
        "response": _serialize_profile(_extract_item(response)) if response else {},
    }
