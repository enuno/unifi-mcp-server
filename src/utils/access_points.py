"""Shared access point inventory and selector resolution helpers."""

from typing import Any

from ..utils.exceptions import ResourceNotFoundError, ValidationError

_DEVICE_STATE_NAMES = {
    0: "disconnected",
    1: "connected",
    2: "pending",
    4: "upgrading",
    5: "provisioning",
    6: "heartbeat missed",
    7: "adopting",
}


async def _default_ap_group_macs(client: Any, site_id: str) -> set[str]:
    """Best-effort read of gateway radios listed in the default All APs group."""
    site_name = client._site_uuid_to_name.get(site_id, site_id)
    path = client.settings.get_v2_api_path(site_name)
    try:
        response = await client.get(f"{path}/apgroups")
    except Exception:
        return set()
    groups = response_items(response)
    default_group = next(
        (group for group in groups if group.get("attr_hidden_id") == "default"), None
    )
    if default_group is None:
        return set()
    return {
        str(mac).casefold()
        for mac in (default_group.get("device_macs") or [])
        if isinstance(mac, str)
    }


def response_items(response: Any) -> list[dict[str, Any]]:
    """Normalize common legacy collection response shapes."""
    data = response if isinstance(response, list) else response.get("data", [])
    if isinstance(data, dict):
        return [data]
    return [item for item in data if isinstance(item, dict)]


def _ap_capable_devices(
    inventory: list[dict[str, Any]], default_group_macs: set[str]
) -> list[dict[str, Any]]:
    """Keep UAP devices and gateway radios present in the default AP group."""
    return [
        device
        for device in inventory
        if str(device.get("type", "")).lower() == "uap"
        or str(device.get("mac", "")).casefold() in default_group_macs
    ]


def _resolve_ap_selector(identifier: str, aps: list[dict[str, Any]]) -> str:
    """Resolve one exact AP name or case-insensitive MAC to a lowercase MAC."""
    by_mac = [
        device for device in aps if str(device.get("mac", "")).casefold() == identifier.casefold()
    ]
    matches = by_mac or [device for device in aps if device.get("name") == identifier]
    if not matches:
        raise ResourceNotFoundError("access point", identifier)
    if len(matches) > 1:
        raise ValidationError(f"Access point name '{identifier}' is ambiguous")
    mac = matches[0].get("mac")
    if not mac:
        raise ValidationError(f"Access point '{identifier}' has no MAC address")
    return str(mac).lower()


async def resolve_ap_macs(
    client: Any,
    site_id: str,
    ap_names_or_macs: list[str],
    *,
    devices: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Resolve exact AP names or case-insensitive MACs to normalized MACs.

    ``devices`` may be supplied by callers that already read ``stat/device``;
    omitting it preserves the historical one-call lookup behavior. UAPs and
    devices listed in the default All APs group are considered AP-capable.
    """
    if not ap_names_or_macs:
        raise ValidationError("ap_names_or_macs must contain at least one access point")
    inventory = devices
    if inventory is None:
        inventory = response_items(await client.get(f"/ea/sites/{site_id}/stat/device"))
    has_non_uap_devices = any(str(device.get("type", "")).lower() != "uap" for device in inventory)
    default_group_macs = (
        await _default_ap_group_macs(client, site_id) if has_non_uap_devices else set()
    )
    aps = _ap_capable_devices(inventory, default_group_macs)
    resolved: list[str] = []
    for identifier in ap_names_or_macs:
        normalized_mac = _resolve_ap_selector(identifier, aps)
        if normalized_mac not in resolved:
            resolved.append(normalized_mac)
    return resolved


def ap_connection_state(device: dict[str, Any]) -> str:
    """Map legacy ``stat/device`` state to a distinct connection state label.

    Numeric values follow aiounifi ``DeviceState`` names. The labels used for
    numeric states are assumed from that enum; the raw state was not captured
    during the reported gateway provisioning issue.
    """
    raw_state = device.get("state")
    if isinstance(raw_state, int) and not isinstance(raw_state, bool):
        return _DEVICE_STATE_NAMES.get(raw_state, "offline")
    state_text = str(raw_state).casefold().replace("_", " ").replace("-", " ")
    if state_text.isdecimal():
        return _DEVICE_STATE_NAMES.get(int(state_text), "offline")
    if state_text in {"online", "connected"}:
        return "connected"
    if state_text in _DEVICE_STATE_NAMES.values():
        return state_text
    return "offline"
