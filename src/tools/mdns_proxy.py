"""Read gateway-wide mDNS proxy settings."""

from typing import Any

from ..api import UniFiClient
from ..config import Settings
from ..utils import ValidationError, validate_site_id
from ..utils.network_ids import network_id_map_from_records
from ..utils.tool_kind import read_tool


def _mdns_settings_endpoint(settings: Settings, site_name: str) -> str:
    """Build the confirmed legacy mDNS settings read endpoint."""
    return settings.get_site_api_path(site_name, "rest/setting/mdns")


def _networkconf_endpoint(site_id: str) -> str:
    """Build the legacy networkconf collection read endpoint."""
    return f"/ea/sites/{site_id}/rest/networkconf"


def _extract_collection(response: Any, label: str) -> list[dict[str, Any]]:
    """Normalize a legacy collection response to a list of records."""
    if isinstance(response, dict) and "data" in response:
        data = response["data"]
    elif isinstance(response, dict) and response.get("_id"):
        data = [response]
    else:
        data = response
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise ValidationError(f"Unexpected {label} response shape")
    return [item for item in data if isinstance(item, dict)]


def _extract_mdns_setting(response: Any) -> dict[str, Any]:
    """Extract the mDNS record from the confirmed `{meta, data:[record]}` view."""
    records = _extract_collection(response, "mDNS settings")
    if not records:
        raise ValidationError("mDNS settings response did not contain a record")
    return dict(records[0])


def _network_summaries(networks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return per-network mDNS state without exposing unrelated network fields."""
    return [
        {
            "_id": str(network.get("_id", "")),
            "external_id": str(network["external_id"]) if network.get("external_id") else None,
            "name": str(network.get("name", "")),
            "mdns_enabled": (
                network.get("mdns_enabled")
                if isinstance(network.get("mdns_enabled"), bool)
                else None
            ),
        }
        for network in networks
        if network.get("_id")
    ]


def _public_mdns_state(
    setting: dict[str, Any],
    networks: list[dict[str, Any]],
    network_id_map: dict[str, str],
) -> dict[str, Any]:
    """Normalize the derived view, preserving unknown controller states."""
    summaries = _network_summaries(networks)
    eligible = [item for item in summaries if isinstance(item["mdns_enabled"], bool)]
    enabled_ids = [item["_id"] for item in eligible if item["mdns_enabled"] is True]
    known_flags = bool(eligible)
    wire_ids = setting.get("enabled_for_network_ids")
    wire_ids = wire_ids if isinstance(wire_ids, list) else []
    normalized_wire_ids = {network_id_map.get(str(item), str(item)) for item in wire_ids}
    wire_mode = str(setting.get("mode", "")).casefold()
    enabled_for = str(setting.get("enabled_for", "")).casefold()
    mode = _classify_mdns_mode(
        bool(known_flags),
        eligible,
        enabled_ids,
        normalized_wire_ids,
        wire_ids,
        wire_mode,
        enabled_for,
    )

    return {
        "mode": mode,
        "network_ids": enabled_ids if mode == "custom" else [],
        "settings": setting,
        "networks": summaries,
    }


def _classify_mdns_mode(
    known_flags: bool,
    eligible: list[dict[str, Any]],
    enabled_ids: list[str],
    normalized_wire_ids: set[str],
    wire_ids: list[Any],
    wire_mode: str,
    enabled_for: str,
) -> str:
    """Classify the known derived mDNS wire forms without rejecting unknown forms."""
    if _is_custom_mdns_state(known_flags, enabled_ids, normalized_wire_ids, wire_mode, enabled_for):
        return "custom"
    if _is_auto_mdns_state(known_flags, eligible, enabled_ids, wire_ids, wire_mode, enabled_for):
        return "auto"
    if _is_off_mdns_state(known_flags, enabled_ids, wire_ids, wire_mode, enabled_for):
        return "off"
    return "unknown"


def _is_custom_mdns_state(
    known_flags: bool,
    enabled_ids: list[str],
    normalized_wire_ids: set[str],
    wire_mode: str,
    enabled_for: str,
) -> bool:
    """Check the confirmed custom-scope view."""
    return bool(
        known_flags
        and enabled_ids
        and wire_mode == "all"
        and enabled_for == "some"
        and normalized_wire_ids == set(enabled_ids)
    )


def _is_auto_mdns_state(
    known_flags: bool,
    eligible: list[dict[str, Any]],
    enabled_ids: list[str],
    wire_ids: list[Any],
    wire_mode: str,
    enabled_for: str,
) -> bool:
    """Check the assumed all-enabled view."""
    return bool(
        known_flags
        and len(enabled_ids) == len(eligible)
        and wire_mode == "all"
        and enabled_for == "all"
        and not wire_ids
    )


def _is_off_mdns_state(
    known_flags: bool,
    enabled_ids: list[str],
    wire_ids: list[Any],
    wire_mode: str,
    enabled_for: str,
) -> bool:
    """Check the assumed all-disabled view."""
    return bool(
        known_flags
        and not enabled_ids
        and wire_mode == "all"
        and enabled_for == "none"
        and not wire_ids
    )


async def _read_networks(client: UniFiClient, site_id: str) -> list[dict[str, Any]]:
    """Read networkconf records that expose the stored mDNS flag."""
    return _extract_collection(await client.get(_networkconf_endpoint(site_id)), "networkconf")


@read_tool
async def get_mdns_proxy_settings(site_id: str, settings: Settings) -> dict[str, Any]:
    """Read the derived gateway-wide mDNS view and per-network flag state.

    This tool is read-only. The reachable controller APIs expose a derived
    `/rest/setting/mdns` view and per-network `mdns_enabled` flags, but writes
    tried against those endpoints were accepted and ignored. No supported mDNS
    write endpoint is known. The setting affects casting and service discovery
    across networks. Custom mapping is confirmed; auto/off names are inferred
    from the view and remain assumptions.

    Args:
        site_id: Site identifier
        settings: Application settings

    Returns:
        Derived mDNS setting, normalized mode, and per-network flag summaries
    """
    site_id = validate_site_id(site_id)
    async with UniFiClient(settings) as client:
        await client.authenticate()
        site_name = client._site_uuid_to_name.get(site_id, site_id)
        networks = await _read_networks(client, site_id)
        network_id_map = network_id_map_from_records(networks)
        setting = _extract_mdns_setting(
            await client.get(_mdns_settings_endpoint(settings, site_name))
        )
        state = _public_mdns_state(setting, networks, network_id_map)
    return {"site_id": site_id, **state}
