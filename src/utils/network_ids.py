"""Shared network identifier mapping for APIs with internal and external IDs."""

from typing import Any

from ..api.client import UniFiClient


async def load_network_id_map(client: UniFiClient, site_id: str) -> dict[str, str]:
    """Load networkconf and map both ID forms to the internal v2 ID."""
    response = await client.get(f"/ea/sites/{site_id}/rest/networkconf")
    items: Any = response if isinstance(response, list) else response.get("data", [])
    return network_id_map_from_records(items)


def network_id_map_from_records(items: Any) -> dict[str, str]:
    """Map `_id` and `external_id` values in networkconf records to `_id`."""
    if isinstance(items, dict):
        items = [items]
    mapping: dict[str, str] = {}
    for network in items:
        if not isinstance(network, dict):
            continue
        internal_id = network.get("_id")
        if not internal_id:
            continue
        internal_id = str(internal_id)
        mapping[internal_id] = internal_id
        if external_id := network.get("external_id"):
            mapping[str(external_id)] = internal_id
    return mapping
