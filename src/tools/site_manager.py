"""Site Manager API tools for multi-site management."""

from functools import wraps
from typing import Any, cast

from pydantic import BaseModel, ValidationError

from ..api.site_manager_client import SiteManagerClient
from ..config import Settings
from ..models.site_manager import (
    CrossSitePerformanceComparison,
    CrossSiteSearchResult,
    CrossSiteStatistics,
    InternetHealthMetrics,
    ISPMetrics,
    SDWANConfig,
    SDWANConfigStatus,
    SiteHealthSummary,
    SiteInventory,
    SitePerformanceMetrics,
    VantagePoint,
    VersionControl,
)
from ..utils import get_logger, sanitize_log_message
from ..utils.exceptions import APIError, NetworkError, ResourceNotFoundError
from ..utils.tool_kind import read_tool
from ..utils.validators import validate_path_segment

logger = get_logger(__name__)


def require_site_manager(func: Any) -> Any:
    """Decorator to ensure Site Manager API is enabled before calling function.

    Args:
        func: The async function to wrap

    Returns:
        Wrapped function that checks settings.site_manager_enabled

    Raises:
        ValueError: If Site Manager API is not enabled
    """

    @wraps(func)
    async def wrapper(settings: Settings, *args: Any, **kwargs: Any) -> Any:
        if not settings.site_manager_enabled:
            raise ValueError("Site Manager API is not enabled. Set UNIFI_SITE_MANAGER_ENABLED=true")
        return await func(settings, *args, **kwargs)

    return wrapper


@read_tool
@require_site_manager
async def list_all_sites_aggregated(settings: Settings) -> list[dict[str, Any]]:
    """List all sites with aggregated stats from Site Manager API.

    Reads the Site Manager cloud API. For the sites of the selected controller use
    `list_sites` instead.

    Args:
        settings: Application settings

    Returns:
        List of sites with aggregated statistics
    """
    async with SiteManagerClient(settings) as client:
        logger.info("Retrieving aggregated site list from Site Manager API")

        response = await client.list_sites()
        sites_data = (
            response
            if isinstance(response, list)
            else response.get("data", response.get("sites", []))
        ) or []

        # Enhance with aggregated stats if available
        sites: list[dict[str, Any]] = []
        for site in sites_data:
            sites.append(site)

        return sites


@read_tool
@require_site_manager
async def get_internet_health(
    settings: Settings, site_id: str | None = None
) -> dict[str, Any] | list[dict[str, Any]]:
    """Get internet health metrics across sites.

    For device availability use `get_site_health_summary` instead.

    Args:
        settings: Application settings
        site_id: Optional site identifier. If None, returns one entry per site.

    Returns:
        Latest reported ISP metric for each matching site. No speed test is run.
    """
    async with SiteManagerClient(settings) as client:
        logger.info(sanitize_log_message(f"Retrieving internet health metrics (site_id={site_id})"))

        response = await client.get_internet_health(site_id)
        data = response.get("data", response) if isinstance(response, dict) else response
        if isinstance(data, list):
            return [InternetHealthMetrics(**metric).model_dump() for metric in data]
        return InternetHealthMetrics(**data).model_dump()


@read_tool
@require_site_manager
async def get_site_health_summary(
    settings: Settings, site_id: str | None = None
) -> dict[str, Any] | list[dict[str, Any]]:
    """Get device availability and reported site statistics.

    For WAN latency and bandwidth use `get_internet_health` instead. To check controllers in
    a fleet, when a fleet database is configured, use `fleet_health` instead.

    Status reflects online device counts only. Reported internet issue entries
    do not establish that an issue is active now.

    Args:
        settings: Application settings
        site_id: Optional site identifier. If None, returns summary for all sites.

    Returns:
        Device availability, WAN uptime, and separately reported issue entries
    """
    async with SiteManagerClient(settings) as client:
        logger.info(sanitize_log_message(f"Retrieving site health summary (site_id={site_id})"))

        response = await client.get_site_health(site_id)
        if site_id:
            if not isinstance(response, dict):
                raise APIError("Unexpected Site Manager site summary response")
            return SiteHealthSummary(**response).model_dump()
        summaries = response.get("sites", []) if isinstance(response, dict) else response
        return [SiteHealthSummary(**summary).model_dump() for summary in summaries]


@read_tool
@require_site_manager
async def get_cross_site_statistics(settings: Settings) -> dict[str, Any]:
    """Get aggregate statistics across multiple sites.

    Adds up totals. To rank the sites against each other use `compare_site_performance`
    instead.

    Args:
        settings: Application settings

    Returns:
        Cross-site statistics
    """
    async with SiteManagerClient(settings) as client:
        logger.info("Retrieving cross-site statistics")

        health_response = await client.get_site_health()
        health_data = (
            health_response
            if isinstance(health_response, list)
            else health_response.get("data", health_response)
        )

        # Aggregate statistics
        total_sites = len(health_data) if isinstance(health_data, list) else 0
        sites_healthy = 0
        sites_degraded = 0
        sites_down = 0
        sites_unknown = 0
        totals_complete = True
        total_devices = 0
        devices_online = 0
        total_clients = 0
        site_summaries: list[SiteHealthSummary] = []
        if isinstance(health_data, list):
            for health in health_data:
                status = health.get("status", "unknown")
                if status == "healthy":
                    sites_healthy += 1
                elif status == "degraded":
                    sites_degraded += 1
                elif status == "down":
                    sites_down += 1
                else:
                    sites_unknown += 1

                site_summaries.append(SiteHealthSummary(**health))
                if any(
                    health.get(key) is None
                    for key in ("devices_total", "devices_online", "clients_active")
                ):
                    totals_complete = False
                total_devices += health.get("devices_total") or 0
                devices_online += health.get("devices_online") or 0
                total_clients += health.get("clients_active") or 0

        return CrossSiteStatistics(
            total_sites=total_sites,
            sites_healthy=sites_healthy,
            sites_degraded=sites_degraded,
            sites_down=sites_down,
            sites_unknown=sites_unknown,
            totals_complete=totals_complete,
            total_devices=total_devices,
            devices_online=devices_online,
            total_clients=total_clients,
            site_summaries=site_summaries,
        ).model_dump()


@read_tool
@require_site_manager
async def list_vantage_points(settings: Settings) -> list[dict[str, Any]]:
    """List all Vantage Points.

    Args:
        settings: Application settings

    Returns:
        List of Vantage Points
    """
    async with SiteManagerClient(settings) as client:
        logger.info("Retrieving Vantage Points")

        try:
            response = await client.list_vantage_points()
            # Client now auto-unwraps the "data" field, so response is the actual data
            data = response.get("vantage_points", []) if isinstance(response, dict) else response

            return [VantagePoint(**vp).model_dump() for vp in data]
        except ResourceNotFoundError:
            logger.warning("vantage-points endpoint not available on this Site Manager API")
            return []


def _build_site_inventory(site: dict[str, Any], host_names: dict[str, Any]) -> "SiteInventory":
    """Build a SiteInventory from one raw site record and a host-id -> name map."""
    _counts = (site.get("statistics") or {}).get("counts") or {}
    _meta = site.get("meta") or {}
    return SiteInventory(
        site_id=site.get("siteId", ""),
        site_name=_meta.get("name", ""),
        console_name=host_names.get(site.get("hostId") or ""),
        device_count=_counts.get("totalDevice", 0),
        device_types={
            name: value
            for name, value in (
                ("gateway", _counts.get("gatewayDevice")),
                ("wired", _counts.get("wiredDevice")),
                ("wifi", _counts.get("wifiDevice")),
            )
            if type(value) is int and value >= 0
        },
        client_count=_counts.get("wifiClient", 0) + _counts.get("wiredClient", 0),
        network_count=_counts.get("lanConfiguration", 0),
        ssid_count=_counts.get("wifiConfiguration", 0),
        uplink_count=_counts.get("wanConfiguration", 0),
    )


def _console_name(host: dict[str, Any]) -> str | None:
    """Return the console's display name, falling back to its hostname."""
    state = host.get("reportedState") or {}
    return state.get("name") or state.get("hostname") or None


@read_tool
@require_site_manager
async def get_site_inventory(
    settings: Settings, site_id: str | None = None
) -> dict[str, Any] | list[dict[str, Any]]:
    """Get comprehensive inventory for a site or all sites.

    Provides a breakdown of resources including devices, clients, networks,
    SSIDs and WAN uplinks.

    Args:
        settings: Application settings
        site_id: Optional site identifier. If None, returns inventory for all sites.

    Returns:
        A single site inventory object when ``site_id`` is given, or a list of
        inventory objects (one per site) when ``site_id`` is None.

    Raises:
        ResourceNotFoundError: if ``site_id`` is given but no such site exists.
    """
    async with SiteManagerClient(settings) as client:
        logger.info(sanitize_log_message("Retrieving site inventory"))

        sites_response = await client.list_sites()
        sites_data = (
            sites_response
            if isinstance(sites_response, list)
            else sites_response.get("data", sites_response.get("sites", []))
        ) or []
        try:
            hosts_response = await client.list_hosts()
        except (APIError, NetworkError):
            logger.warning("Console names unavailable; returning inventory without them")
            hosts_response = []

        hosts_data = (
            hosts_response
            if isinstance(hosts_response, list)
            else hosts_response.get("data", hosts_response.get("hosts", []))
        ) or []
        host_names = {
            h["id"]: _console_name(h) for h in hosts_data if isinstance(h, dict) and h.get("id")
        }

        if site_id:
            # Inventory for one site: filter the site list by siteId.
            site = next((s for s in sites_data if s.get("siteId") == site_id), None)
            if site is None:
                raise ResourceNotFoundError("site", site_id)
            return _build_site_inventory(site, host_names).model_dump()

        # Inventory for every site.
        return [_build_site_inventory(site, host_names).model_dump() for site in sites_data]


@read_tool
@require_site_manager
async def compare_site_performance(settings: Settings) -> dict[str, Any]:
    """Compare performance metrics across all sites.

    Ranks sites by performance. For combined totals use `get_cross_site_statistics` instead.
    To compare which sites exist on each controller, when a fleet database is configured,
    use `fleet_compare_sites` instead.

    Combines reported WAN uptime and ISP metrics with device availability.
    Issue entries are reported separately and may not be active now.

    Args:
        settings: Application settings

    Returns:
        Performance comparison with rankings and metrics
    """
    async with SiteManagerClient(settings) as client:
        logger.info("Comparing performance across sites")

        health_response = await client.get_site_health()
        health_data = (
            health_response
            if isinstance(health_response, list)
            else health_response.get("data", health_response)
        )

        # Get internet health data for bandwidth/latency
        try:
            internet_response = await client.get_internet_health()
            internet_data = (
                internet_response
                if isinstance(internet_response, list)
                else internet_response.get("data", internet_response)
            )
        except ResourceNotFoundError:
            logger.warning("ISP metrics endpoint unavailable; comparing site statistics only")
            internet_data = []

        site_metrics: list[SitePerformanceMetrics] = []

        # Process health data
        if isinstance(health_data, list):
            for health in health_data:
                site_id = health.get("site_id", "")

                # Calculate device online percentage
                devices_total = health.get("devices_total")
                devices_online = health.get("devices_online")
                device_online_pct = (
                    devices_online / devices_total * 100
                    if devices_total is not None
                    and devices_total > 0
                    and devices_online is not None
                    else None
                )

                # Find matching internet health data
                internet_health = None
                if isinstance(internet_data, list):
                    internet_health = next(
                        (i for i in internet_data if i.get("site_id") == site_id), None
                    )
                elif isinstance(internet_data, dict) and internet_data.get("site_id") == site_id:
                    internet_health = internet_data

                metrics = SitePerformanceMetrics(
                    site_id=site_id,
                    site_name=health.get("site_name", site_id),
                    avg_latency_ms=internet_health.get("latency_ms") if internet_health else None,
                    avg_bandwidth_up_mbps=(
                        internet_health.get("bandwidth_up_mbps") if internet_health else None
                    ),
                    avg_bandwidth_down_mbps=(
                        internet_health.get("bandwidth_down_mbps") if internet_health else None
                    ),
                    uptime_percentage=health.get("uptime_percentage"),
                    device_online_percentage=device_online_pct,
                    client_count=health.get("clients_active"),
                    health_status=health.get("status", "unknown"),
                    health_status_source=health.get("status_source"),
                    health_status_reason=health.get("status_reason"),
                    reported_internet_issue_count=health.get("reported_internet_issue_count"),
                    reported_internet_issue_types=health.get("reported_internet_issue_types"),
                )
                site_metrics.append(metrics)

        # Calculate best and worst performers
        # Best = highest uptime and device online percentage
        best_site = None
        worst_site = None

        ranked_sites = [site for site in site_metrics if site.uptime_percentage is not None]
        if ranked_sites:
            # Sort by reported uptime, then known device availability.
            sorted_sites = sorted(
                ranked_sites,
                key=lambda s: (s.uptime_percentage or 0, s.device_online_percentage or 0),
                reverse=True,
            )
            best_site = sorted_sites[0] if sorted_sites else None
            worst_site = sorted_sites[-1] if sorted_sites else None

        # Calculate average uptime
        uptimes = [m.uptime_percentage for m in site_metrics if m.uptime_percentage is not None]
        avg_uptime = sum(uptimes) / len(uptimes) if uptimes else None

        # Calculate average latency (excluding None values)
        latencies = [m.avg_latency_ms for m in site_metrics if m.avg_latency_ms is not None]
        avg_latency = sum(latencies) / len(latencies) if latencies else None

        comparison = CrossSitePerformanceComparison(
            total_sites=len(site_metrics),
            best_performing_site=best_site,
            worst_performing_site=worst_site,
            average_uptime=avg_uptime,
            average_latency_ms=avg_latency,
            site_metrics=site_metrics,
        )

        return comparison.model_dump()


@read_tool
@require_site_manager
async def search_across_sites(
    settings: Settings,
    query: str,
    search_type: str = "all",
) -> dict[str, Any]:
    """Search for resources across all sites.

    Search for devices, clients, or networks across all managed sites.
    Useful for locating resources in multi-site deployments.

    Args:
        settings: Application settings
        query: Search query (device name, MAC address, client name, network name)
        search_type: Type of search - "device", "client", "network", or "all"

    Returns:
        Search results with site context
    """
    valid_types = ["device", "client", "network", "all"]
    if search_type not in valid_types:
        raise ValueError(f"search_type must be one of {valid_types}, got '{search_type}'")

    async with SiteManagerClient(settings) as client:
        logger.info(
            sanitize_log_message(f"Searching across sites: query='{query}', type={search_type}")
        )

        # Get all sites first
        sites_response = await client.list_sites()
        sites_data = (
            sites_response
            if isinstance(sites_response, list)
            else sites_response.get("data", sites_response.get("sites", []))
        ) or []

        results: list[dict[str, Any]] = []
        query_lower = query.lower()

        # Search across each site
        for site in sites_data:
            site_id = site.get("site_id", "")
            site_name = site.get("name", site_id)

            # Search devices
            if search_type in ["device", "all"]:
                try:
                    # This would query the devices endpoint for each site
                    # For now, checking if site data includes device information
                    devices = site.get("devices", [])
                    for device in devices:
                        device_name = device.get("name", "").lower()
                        device_mac = device.get("mac", "").lower()
                        if query_lower in device_name or query_lower in device_mac:
                            results.append(
                                {
                                    "type": "device",
                                    "site_id": site_id,
                                    "site_name": site_name,
                                    "resource": device,
                                }
                            )
                except Exception as e:
                    logger.debug(
                        sanitize_log_message(f"Error searching devices in site {site_id}: {e}")
                    )

            # Search clients
            if search_type in ["client", "all"]:
                try:
                    clients = site.get("clients", [])
                    for client_obj in clients:
                        client_name = client_obj.get("name", "").lower()
                        client_mac = client_obj.get("mac", "").lower()
                        client_ip = client_obj.get("ip", "").lower()
                        if (
                            query_lower in client_name
                            or query_lower in client_mac
                            or query_lower in client_ip
                        ):
                            results.append(
                                {
                                    "type": "client",
                                    "site_id": site_id,
                                    "site_name": site_name,
                                    "resource": client_obj,
                                }
                            )
                except Exception as e:
                    logger.debug(
                        sanitize_log_message(f"Error searching clients in site {site_id}: {e}")
                    )

            # Search networks
            if search_type in ["network", "all"]:
                try:
                    networks = site.get("networks", [])
                    for network in networks:
                        network_name = network.get("name", "").lower()
                        if query_lower in network_name:
                            results.append(
                                {
                                    "type": "network",
                                    "site_id": site_id,
                                    "site_name": site_name,
                                    "resource": network,
                                }
                            )
                except Exception as e:
                    logger.debug(
                        sanitize_log_message(f"Error searching networks in site {site_id}: {e}")
                    )

        search_result = CrossSiteSearchResult(
            total_results=len(results),
            search_query=query,
            result_type=search_type,
            results=results,
        )

        return search_result.model_dump()


# ISP Metrics Tools (added 2026-02-16)
@read_tool
@require_site_manager
async def get_isp_metrics(settings: Settings, site_id: str) -> dict[str, Any]:
    """Get ISP metrics for a specific site.

    For a time range or several sites use `query_isp_metrics` instead.

    Args:
        settings: Application settings
        site_id: Site identifier

    Returns:
        ISP metrics data including bandwidth, latency, jitter, and packet loss
    """
    async with SiteManagerClient(settings) as client:
        logger.info(sanitize_log_message(f"Retrieving ISP metrics for site: {site_id}"))

        try:
            response = await client.get_isp_metrics(site_id)
            if isinstance(response, list):
                data = response[0] if response else {}
            else:
                _raw = response.get("data", response)
                data = _raw[0] if isinstance(_raw, list) else _raw

            return ISPMetrics(**data).model_dump()
        except ResourceNotFoundError:
            logger.warning("isp/metrics endpoint not available on this Site Manager API")
            return {"error": "isp/metrics endpoint not available", "site_id": site_id}


@read_tool
@require_site_manager
async def query_isp_metrics(
    settings: Settings,
    site_id: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
) -> list[dict[str, Any]]:
    """Query ISP metrics with optional filters.

    For the metrics of one site without a time range use `get_isp_metrics` instead.

    Args:
        settings: Application settings
        site_id: Optional site identifier (None for all sites)
        start_time: Optional start time in ISO format (e.g., "2026-02-01T00:00:00Z")
        end_time: Optional end time in ISO format

    Returns:
        List of ISP metrics matching the query
    """
    async with SiteManagerClient(settings) as client:
        logger.info(
            sanitize_log_message(
                f"Querying ISP metrics (site_id={site_id}, start={start_time}, end={end_time})"
            )
        )

        response = await client.query_isp_metrics(site_id, start_time, end_time)
        data = response if isinstance(response, list) else response.get("data", response)

        # Handle both single result and list of results
        if isinstance(data, list):
            return [ISPMetrics(**item).model_dump() for item in data]
        if isinstance(data, dict):
            return [ISPMetrics(**data).model_dump()]
        return []


# SD-WAN Configuration Tools (added 2026-02-16)
def _sdwan_object(data: Any, label: str, *, status: bool = False) -> dict[str, Any]:
    """Reject non-contract objects while preserving optional nested/unknown fields."""
    if not isinstance(data, dict) or not isinstance(data.get("id"), str):
        raise APIError(f"Unexpected SD-WAN {label} response")
    if status:
        if not (
            isinstance(data.get("generateStatus"), str)
            or isinstance(data.get("hubs"), list)
            or isinstance(data.get("spokes"), list)
        ):
            raise APIError(f"Unexpected SD-WAN {label} response")
    elif not (
        data["id"].strip()
        and isinstance(data.get("name"), str)
        and isinstance(data.get("type"), str)
    ):
        raise APIError(f"Unexpected SD-WAN {label} response")
    return data


def _sdwan_validate(model: type[BaseModel], data: dict[str, Any], label: str) -> dict[str, Any]:
    """Present upstream schema drift as a bounded API failure, not a successful result."""
    try:
        return model.model_validate(data).model_dump(exclude_unset=True)
    except ValidationError as exc:
        raise APIError(f"Unexpected SD-WAN {label} response") from exc


@read_tool
@require_site_manager
async def list_sdwan_configs(settings: Settings) -> list[dict[str, Any]]:
    """List all SD-WAN configurations.

    Args:
        settings: Application settings

    Returns:
        List of SD-WAN configurations
    """
    async with SiteManagerClient(settings) as client:
        logger.info("Retrieving SD-WAN configurations")
        response = await client.list_sdwan_configs()
        data = response if isinstance(response, list) else response.get("data")
        if not isinstance(data, list):
            raise APIError("Unexpected SD-WAN configuration list response")
        return [
            _sdwan_validate(
                SDWANConfig,
                _sdwan_object(item, "configuration list item"),
                "configuration list item",
            )
            for item in data
        ]


@read_tool
@require_site_manager
async def get_sdwan_config(settings: Settings, config_id: str) -> dict[str, Any]:
    """Get SD-WAN configuration by ID.

    Args:
        settings: Application settings
        config_id: Configuration identifier

    Returns:
        SD-WAN configuration details
    """
    config_id = validate_path_segment(config_id, "config_id")
    async with SiteManagerClient(settings) as client:
        logger.info(sanitize_log_message(f"Retrieving SD-WAN configuration: {config_id}"))
        response = await client.get_sdwan_config(config_id)
        data = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data, dict):
            raise APIError("Unexpected SD-WAN configuration detail response")
        return _sdwan_validate(
            SDWANConfig, _sdwan_object(data, "configuration detail"), "configuration detail"
        )


@read_tool
@require_site_manager
async def get_sdwan_config_status(settings: Settings, config_id: str) -> dict[str, Any]:
    """Get SD-WAN configuration deployment status.

    Args:
        settings: Application settings
        config_id: Configuration identifier

    Returns:
        SD-WAN configuration deployment status
    """
    config_id = validate_path_segment(config_id, "config_id")
    async with SiteManagerClient(settings) as client:
        logger.info(sanitize_log_message(f"Retrieving SD-WAN configuration status: {config_id}"))
        response = await client.get_sdwan_config_status(config_id)
        data = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data, dict):
            raise APIError("Unexpected SD-WAN configuration status response")
        return _sdwan_validate(
            SDWANConfigStatus,
            _sdwan_object(data, "configuration status", status=True),
            "configuration status",
        )


# Host Management Tools (added 2026-02-16)
@read_tool
@require_site_manager
async def list_hosts(
    settings: Settings, limit: int | None = None, offset: int | None = None
) -> list[dict[str, Any]]:
    """List all managed hosts/consoles.

    For one known console use `get_host` instead. For the controllers this server can be
    pointed at use `list_controllers` instead.

    Args:
        settings: Application settings
        limit: Optional maximum number of hosts to return
        offset: Optional number of hosts to skip (for pagination)

    Returns:
        List of managed hosts
    """
    async with SiteManagerClient(settings) as client:
        logger.info(sanitize_log_message(f"Retrieving hosts list (limit={limit}, offset={offset})"))

        response = await client.list_hosts(limit, offset)
        data = (
            response
            if isinstance(response, list)
            else response.get("data", response.get("hosts", []))
        )

        if isinstance(data, list):
            return data
        else:
            return []


@read_tool
@require_site_manager
async def get_host(settings: Settings, host_id: str) -> dict[str, Any]:
    """Get host details by ID.

    To find the ID use `list_hosts` instead.

    Args:
        settings: Application settings
        host_id: Host identifier

    Returns:
        Host details
    """
    async with SiteManagerClient(settings) as client:
        logger.info(sanitize_log_message(f"Retrieving host details: {host_id}"))

        response = await client.get_host(host_id)
        if isinstance(response, list):
            data = response[0] if response else {}
        else:
            _raw = response.get("data", response)
            data = _raw[0] if isinstance(_raw, list) else _raw

        return cast(dict[str, Any], data)


# Version Control Tool (added 2026-02-16)
@read_tool
@require_site_manager
async def get_version_control(settings: Settings) -> dict[str, Any]:
    """Get API version control information.

    Args:
        settings: Application settings

    Returns:
        Version control information including current, latest, and deprecated versions
    """
    async with SiteManagerClient(settings) as client:
        logger.info("Retrieving API version control information")

        try:
            response = await client.get_version_control()
            if isinstance(response, list):
                data = response[0] if response else {}
            else:
                _raw = response.get("data", response)
                data = _raw[0] if isinstance(_raw, list) else _raw

            return VersionControl(**data).model_dump()
        except ResourceNotFoundError:
            logger.warning("version endpoint not available on this Site Manager API")
            return {"error": "version endpoint not available"}
