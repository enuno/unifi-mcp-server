"""Site management MCP tools."""

from typing import Any

from ..api import UniFiClient
from ..config import Settings
from ..models import Site
from ..utils import (
    ResourceNotFoundError,
    get_logger,
    sanitize_log_message,
    validate_limit_offset,
    validate_site_id,
)
from ..utils.tool_kind import read_tool


@read_tool
async def get_site_details(site_id: str, settings: Settings) -> dict[str, Any]:
    """Get detailed site information.

    Args:
        site_id: Site identifier
        settings: Application settings

    Returns:
        Site details dictionary

    Raises:
        ResourceNotFoundError: If site not found
    """
    site_id = validate_site_id(site_id)
    logger = get_logger(__name__, settings.log_level)

    async with UniFiClient(settings) as client:
        await client.authenticate()

        response = await client.get("/ea/sites")

        # Handle both local and cloud API response formats
        if isinstance(response, list):
            sites_data = response
        else:
            sites_data = response.get("data", [])

        for site_data in sites_data:
            if (
                site_data.get("id") == site_id
                or site_data.get("_id") == site_id
                or site_data.get("siteId") == site_id
                or site_data.get("name") == site_id
                or site_data.get("meta", {}).get("name") == site_id
                or site_data.get("internalReference") == site_id
            ):
                site = Site(**site_data)
                logger.info(sanitize_log_message(f"Retrieved site details for {site_id}"))
                return site.model_dump()

        raise ResourceNotFoundError("site", site_id)


@read_tool
async def list_sites(
    settings: Settings, limit: int | None = None, offset: int | None = None
) -> list[dict[str, Any]]:
    """List all accessible sites.

    Lists the sites of one controller. For Site Manager statistics use
    `list_all_sites_aggregated` instead. For every controller in a fleet, when a fleet
    database is configured, use `fleet_sites`
    instead.

    Args:
        settings: Application settings
        limit: Maximum number of sites to return
        offset: Number of sites to skip

    Returns:
        List of site dictionaries
    """
    limit, offset = validate_limit_offset(limit, offset)
    logger = get_logger(__name__, settings.log_level)

    try:
        async with UniFiClient(settings) as client:
            await client.authenticate()

            # Use correct endpoint based on API type
            if settings.api_type.value == "local":
                endpoint = settings.get_integration_path("sites")
            else:
                endpoint = "/ea/sites"

            logger.debug(sanitize_log_message(f"Fetching sites from endpoint: {endpoint}"))
            response = await client.get(endpoint)
            logger.debug(
                sanitize_log_message(
                    f"Raw response received ({len(response) if isinstance(response, list) else len(response.get('data', []))} items)"
                )
            )

            # Handle both local and cloud API response formats
            if isinstance(response, list):
                sites_data = response
            else:
                sites_data = response.get("data", [])

            logger.debug(sanitize_log_message(f"Extracted {len(sites_data)} sites from response"))

            # Apply pagination
            paginated = sites_data[offset : offset + limit]
            logger.debug(sanitize_log_message(f"Paginated to {len(paginated)} sites"))

            # Parse into Site models
            sites = []
            for idx, s in enumerate(paginated):
                try:
                    logger.debug(sanitize_log_message(f"Parsing site {idx}"))
                    site_obj = Site(**s)
                    sites.append(site_obj.model_dump())
                except Exception as e:
                    logger.error(
                        sanitize_log_message(f"Failed to parse site {idx}: {e}"), exc_info=True
                    )
                    raise

            logger.info(
                sanitize_log_message(
                    f"Retrieved {len(sites)} sites (offset={offset}, limit={limit})"
                )
            )
            return sites
    except Exception as e:
        logger.error(sanitize_log_message(f"Error listing sites: {e}"), exc_info=True)
        raise


@read_tool
async def get_site_statistics(site_id: str, settings: Settings) -> dict[str, Any]:
    """Retrieve site-wide statistics.

    Args:
        site_id: Site identifier
        settings: Application settings

    Returns:
        Site statistics dictionary
    """
    site_id = validate_site_id(site_id)
    logger = get_logger(__name__, settings.log_level)

    async with UniFiClient(settings) as client:
        await client.authenticate()

        # Gather statistics from multiple endpoints
        devices_response = await client.get(f"/ea/sites/{site_id}/devices")
        clients_response = await client.get(f"/ea/sites/{site_id}/sta")
        networks_response = await client.get(f"/ea/sites/{site_id}/rest/networkconf")

        devices_data = (
            devices_response
            if isinstance(devices_response, list)
            else devices_response.get("data", [])
        )
        clients_data = (
            clients_response
            if isinstance(clients_response, list)
            else clients_response.get("data", [])
        )
        networks_data = (
            networks_response
            if isinstance(networks_response, list)
            else networks_response.get("data", [])
        )

        # Count device types
        ap_count = sum(1 for d in devices_data if d.get("type") == "uap")
        switch_count = sum(1 for d in devices_data if d.get("type") == "usw")
        gateway_count = sum(1 for d in devices_data if d.get("type") in ["ugw", "udm", "uxg"])

        # Count online/offline devices
        online_devices = sum(1 for d in devices_data if d.get("state") == 1)
        offline_devices = len(devices_data) - online_devices

        # Count wired vs wireless clients
        wired_clients = sum(1 for c in clients_data if c.get("is_wired") is True)
        wireless_clients = len(clients_data) - wired_clients

        # Calculate total bandwidth
        total_tx = sum(c.get("tx_bytes", 0) for c in clients_data)
        total_rx = sum(c.get("rx_bytes", 0) for c in clients_data)

        statistics = {
            "site_id": site_id,
            "devices": {
                "total": len(devices_data),
                "online": online_devices,
                "offline": offline_devices,
                "access_points": ap_count,
                "switches": switch_count,
                "gateways": gateway_count,
            },
            "clients": {
                "total": len(clients_data),
                "wired": wired_clients,
                "wireless": wireless_clients,
            },
            "networks": {
                "total": len(networks_data),
            },
            "bandwidth": {
                "total_tx_bytes": total_tx,
                "total_rx_bytes": total_rx,
                "total_bytes": total_tx + total_rx,
            },
        }

        logger.info(sanitize_log_message(f"Retrieved statistics for site '{site_id}'"))
        return statistics
