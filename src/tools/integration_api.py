"""MCP tools for UniFi Network Integration API v1 endpoints.

These tools expose the official integration API (``/proxy/network/integration/v1/``)
which uses X-API-KEY authentication and returns UUID-based identifiers rather than
the legacy MongoDB ObjectIds used by the internal classic API.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError as PydanticValidationError

from ..api import UniFiClient
from ..config import APIType, Settings
from ..models import (
    DPICategory,
    IntegrationClient,
    IntegrationDevice,
    IntegrationDeviceTag,
    IntegrationDNSPolicy,
    IntegrationNetwork,
    IntegrationSite,
    IntegrationVPNServer,
    IntegrationWAN,
    IntegrationWifiBroadcast,
)
from ..models.network_ipv6 import NetworkIPv6Patch, merge_ipv6_configuration
from ..utils import (
    ValidationError,
    coerce_bool,
    get_logger,
    sanitize_log_message,
    validate_confirmation,
    validate_limit_offset,
    validate_path_segment,
    validate_site_id,
)
from ..utils.tool_kind import read_tool, write_tool

# ---------------------------------------------------------------------------
# Sites
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_sites(
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List sites via the integration API.

    For the site list most other tools expect, use `list_sites` instead.

    Returns UUID-based site identifiers suitable for use with other
    integration API tools in this module.

    Args:
        settings: Application settings
        limit: Maximum number of sites to return (1-1000)
        offset: Number of sites to skip

    Returns:
        Paginated list of integration API sites
    """
    logger = get_logger(__name__, settings.log_level)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        response = await client.get(
            settings.get_integration_path("sites"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    sites = [IntegrationSite.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(sanitize_log_message(f"Listed {len(sites)} integration API sites"))

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": sites,
    }


# ---------------------------------------------------------------------------
# Devices
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_devices(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List adopted devices via the integration API.

    Args:
        site_id: Site identifier (UUID or internal reference)
        settings: Application settings
        limit: Maximum number of devices to return (1-1000)
        offset: Number of devices to skip

    Returns:
        Paginated list of integration API devices
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/devices"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    devices = [IntegrationDevice.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(
        sanitize_log_message(f"Listed {len(devices)} integration API devices for site {site_id}")
    )

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": devices,
    }


@read_tool
async def get_integration_device(
    site_id: str,
    device_id: str,
    settings: Settings,
) -> dict[str, Any]:
    """Get a single adopted device via the integration API.

    Args:
        site_id: Site identifier
        device_id: Device UUID
        settings: Application settings

    Returns:
        Device details
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/devices/{device_id}")
        )

    device_data = response.get("data", response) if isinstance(response, dict) else response
    device = IntegrationDevice.model_validate(device_data)
    logger.info(sanitize_log_message(f"Retrieved integration API device {device_id}"))
    return device.model_dump(by_alias=True)


# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_clients(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List connected clients via the integration API.

    Args:
        site_id: Site identifier
        settings: Application settings
        limit: Maximum number of clients to return (1-1000)
        offset: Number of clients to skip

    Returns:
        Paginated list of integration API clients
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/clients"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    clients = [IntegrationClient.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(
        sanitize_log_message(f"Listed {len(clients)} integration API clients for site {site_id}")
    )

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": clients,
    }


@read_tool
async def get_integration_client(
    site_id: str,
    client_id: str,
    settings: Settings,
) -> dict[str, Any]:
    """Get a single connected client via the integration API.

    Args:
        site_id: Site identifier
        client_id: Client UUID
        settings: Application settings

    Returns:
        Client details
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/clients/{client_id}")
        )

    client_data = response.get("data", response) if isinstance(response, dict) else response
    client_obj = IntegrationClient.model_validate(client_data)
    logger.info(sanitize_log_message(f"Retrieved integration API client {client_id}"))
    return client_obj.model_dump(by_alias=True)


# ---------------------------------------------------------------------------
# Networks
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_networks(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List networks via the integration API.

    Args:
        site_id: Site identifier
        settings: Application settings
        limit: Maximum number of networks to return (1-1000)
        offset: Number of networks to skip

    Returns:
        Paginated list of integration API networks
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/networks"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    networks = [IntegrationNetwork.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(
        sanitize_log_message(f"Listed {len(networks)} integration API networks for site {site_id}")
    )

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": networks,
    }


@read_tool
async def get_integration_network(
    site_id: str,
    network_id: str,
    settings: Settings,
) -> dict[str, Any]:
    """Get a single network, including its IPv6 configuration, via the integration API.

    For a gateway-managed network, ``ipv6Configuration`` holds the interface
    type (``PREFIX_DELEGATION`` or ``STATIC``), the delegating WAN or static
    prefix, SLAAC and DHCPv6 settings, router advertisement priority and DNS
    server overrides. When it is absent or null, IPv6 is not configured, unless
    ``ipv4Configuration`` is missing too: then the firmware does not report
    either. This is the configured policy, not what clients received.

    Args:
        site_id: Site identifier
        network_id: Network UUID from ``list_integration_networks`` (not the
            ``_id`` that ``list_vlans`` returns)
        settings: Application settings

    Returns:
        Network details as the controller reports them
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    network_id = validate_path_segment(network_id, "network_id")

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/networks/{network_id}")
        )

    network_data = response.get("data", response) if isinstance(response, dict) else response
    network = IntegrationNetwork.model_validate(network_data)
    logger.info(sanitize_log_message(f"Retrieved integration API network {network_id}"))
    return network.model_dump(by_alias=True)


# Returned by the network detail endpoint but absent from the update schema.
_NETWORK_RESPONSE_ONLY_FIELDS = frozenset({"id", "default", "metadata"})


def _parse_ipv6_patch(ipv6_configuration: dict[str, Any]) -> NetworkIPv6Patch:
    """Validate a requested IPv6 change, naming the fields that are wrong."""
    try:
        return NetworkIPv6Patch.model_validate(ipv6_configuration)
    except PydanticValidationError as exc:
        problems = "; ".join(
            ": ".join(filter(None, [".".join(str(part) for part in error["loc"]), error["msg"]]))
            for error in exc.errors()
        )
        raise ValidationError(f"Invalid ipv6_configuration: {problems}") from exc


def _ipv6_write_warnings(
    previous: dict[str, Any] | None,
    requested: dict[str, Any] | None,
    network: dict[str, Any],
) -> list[str]:
    """Compare the controller's reply with the configuration that was sent.

    Fields in ``previous`` but not in ``requested`` were removed, so the reply
    must not have a value for them.
    """
    if not network.get("ipv4Configuration"):
        return [
            "The controller accepted the update but did not return the complete network. "
            "Check the stored configuration with get_integration_network."
        ]
    stored = network.get("ipv6Configuration") or {}
    if requested is None:
        return ["The controller still reports an IPv6 configuration."] if stored else []
    fields = dict.fromkeys([*requested, *(previous or {})])
    differing = [field for field in fields if stored.get(field) != requested.get(field)]
    if differing:
        return [f"The controller reports different values for: {', '.join(differing)}."]
    return []


@write_tool
async def update_integration_network_ipv6(
    site_id: str,
    network_id: str,
    settings: Settings,
    ipv6_configuration: dict[str, Any] | None = None,
    disable_ipv6: bool | str = False,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Change or disable IPv6 on a gateway-managed network via the integration API.

    Only IPv6 changes. The tool reads the network, merges your change and sends
    the whole network back, so IPv4 and other settings keep their values. Local
    API mode only.

    ``ipv6_configuration`` is a partial update. Omitted fields keep their
    stored value, a list replaces the stored list, and null clears an optional
    field. Fields:

    - ``interfaceType``: ``PREFIX_DELEGATION`` or ``STATIC``
    - ``prefixDelegationWanInterfaceId``: WAN UUID from
      ``list_integration_wans`` (``PREFIX_DELEGATION`` only, required)
    - ``hostIpAddress`` and ``prefixLength`` (64-127): ``STATIC`` only, required
    - ``clientAddressAssignment``: ``slaacEnabled`` (boolean) and optional
      ``dhcpConfiguration`` with ``ipAddressSuffixRange`` (``start``, ``stop``)
      and ``leaseTimeSeconds``. SLAAC, DHCPv6 or both must be active
    - ``routerAdvertisement`` (optional): ``priority`` of ``LOW``, ``MEDIUM``
      or ``HIGH``. Without it, clients get no default route
    - ``dnsServerIpAddressesOverride`` (optional): 1-4 IPv6 addresses. Null
      returns to automatic DNS servers
    - ``additionalHostIpSubnets`` (optional): 1-4 IPv6 subnets

    Args:
        site_id: Site identifier
        network_id: Network UUID from ``list_integration_networks``
        settings: Application settings
        ipv6_configuration: IPv6 fields to change
        disable_ipv6: Remove the whole IPv6 configuration. The settings are not
            kept, so read them first if you may need them again. Cannot be
            combined with ``ipv6_configuration``
        confirm: Must be true to apply the change (required unless dry_run)
        dry_run: Check and return the requested change without contacting the
            controller. It cannot show the merged result

    Returns:
        Updated network details, with ``warnings`` when the controller's reply
        does not match the request, or the dry-run result

    Raises:
        ValidationError: If the input or the resulting configuration is
            invalid, or the gateway does not manage the network
        NotImplementedError: If the API type is not local
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    network_id = validate_path_segment(network_id, "network_id")
    validate_confirmation(confirm, "update network IPv6 configuration", dry_run)
    if settings.api_type != APIType.LOCAL:
        raise NotImplementedError(
            "update_integration_network_ipv6 requires UNIFI_API_TYPE='local'."
        )

    disable = coerce_bool(disable_ipv6)
    if (ipv6_configuration is not None) if disable else not ipv6_configuration:
        raise ValidationError(
            "Provide either ipv6_configuration with at least one field, or disable_ipv6=true"
        )
    patch = _parse_ipv6_patch(ipv6_configuration) if ipv6_configuration else None

    if coerce_bool(dry_run):
        effect = (
            "On apply, these changes are merged into the stored network and the result is "
            "checked before it is sent."
            if patch
            else "On apply, this removes the whole IPv6 configuration and does not keep a copy."
        )
        return {
            "dry_run": True,
            "operation": "update_integration_network_ipv6",
            "network_id": network_id,
            "disable_ipv6": disable,
            "changes": {"ipv6Configuration": patch.to_payload() if patch else None},
            "note": f"The controller was not contacted. {effect}",
        }

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        path = settings.get_integration_path(f"sites/{resolved_site_id}/networks/{network_id}")
        response = await client.get(path)
        current = response.get("data", response)

        management = current.get("management")
        if management is None:
            raise ValidationError(
                f"The controller did not report what manages network {network_id}, "
                "so nothing was changed"
            )
        if management != "GATEWAY":
            raise ValidationError(
                f"Network {network_id} is not gateway-managed (management: {management}), "
                "so its IPv6 configuration cannot be changed"
            )

        if not current.get("ipv4Configuration"):
            raise ValidationError(
                f"The controller did not return ipv4Configuration for network {network_id}. "
                "Writing the incomplete record back could erase settings, so nothing was changed"
            )

        # PUT replaces the network, and omitting ipv6Configuration disables
        # IPv6. Build the body from the raw record so that nothing is lost.
        body = {k: v for k, v in current.items() if k not in _NETWORK_RESPONSE_ONLY_FIELDS}
        stored_ipv6 = body.pop("ipv6Configuration", None)
        requested = None
        if patch is not None:
            try:
                requested = merge_ipv6_configuration(stored_ipv6, patch)
            except ValueError as exc:
                raise ValidationError(f"Invalid ipv6_configuration: {exc}") from exc
            body["ipv6Configuration"] = requested

        response = await client.put(path, json_data=body)

    # The write has been applied, so an unexpected reply is a warning, not an error.
    updated = response.get("data", response) if isinstance(response, dict) else None
    result: dict[str, Any] = {"id": network_id, **(updated if isinstance(updated, dict) else {})}
    logger.info(
        sanitize_log_message(f"Updated IPv6 configuration of integration API network {network_id}")
    )

    warnings = _ipv6_write_warnings(stored_ipv6, requested, result)
    if warnings:
        result["warnings"] = warnings
    return result


# ---------------------------------------------------------------------------
# WiFi Broadcasts
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_wifi_broadcasts(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List WiFi broadcasts (SSIDs) via the integration API.

    Args:
        site_id: Site identifier
        settings: Application settings
        limit: Maximum number of broadcasts to return (1-1000)
        offset: Number of broadcasts to skip

    Returns:
        Paginated list of WiFi broadcasts
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/wifi/broadcasts"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    broadcasts = [
        IntegrationWifiBroadcast.model_validate(item).model_dump(by_alias=True) for item in data
    ]
    logger.info(
        sanitize_log_message(
            f"Listed {len(broadcasts)} integration API WiFi broadcasts for site {site_id}"
        )
    )

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": broadcasts,
    }


@read_tool
async def get_integration_wifi_broadcast(
    site_id: str,
    broadcast_id: str,
    settings: Settings,
) -> dict[str, Any]:
    """Get a single WiFi broadcast via the integration API.

    Args:
        site_id: Site identifier
        broadcast_id: WiFi broadcast UUID
        settings: Application settings

    Returns:
        WiFi broadcast details
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(
                f"sites/{resolved_site_id}/wifi/broadcasts/{broadcast_id}"
            )
        )

    broadcast_data = response.get("data", response) if isinstance(response, dict) else response
    broadcast = IntegrationWifiBroadcast.model_validate(broadcast_data)
    logger.info(sanitize_log_message(f"Retrieved integration API WiFi broadcast {broadcast_id}"))
    return broadcast.model_dump(by_alias=True)


# ---------------------------------------------------------------------------
# DNS Policies
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_dns_policies(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List DNS policies via the integration API.

    Args:
        site_id: Site identifier
        settings: Application settings
        limit: Maximum number of policies to return (1-1000)
        offset: Number of policies to skip

    Returns:
        Paginated list of DNS policies
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/dns/policies"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    policies = [
        IntegrationDNSPolicy.model_validate(item).model_dump(by_alias=True) for item in data
    ]
    logger.info(
        sanitize_log_message(
            f"Listed {len(policies)} integration API DNS policies for site {site_id}"
        )
    )

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": policies,
    }


@read_tool
async def get_integration_dns_policy(
    site_id: str,
    policy_id: str,
    settings: Settings,
) -> dict[str, Any]:
    """Get a single DNS policy via the integration API.

    Args:
        site_id: Site identifier
        policy_id: DNS policy UUID
        settings: Application settings

    Returns:
        DNS policy details
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/dns/policies/{policy_id}")
        )

    policy_data = response.get("data", response) if isinstance(response, dict) else response
    policy = IntegrationDNSPolicy.model_validate(policy_data)
    logger.info(sanitize_log_message(f"Retrieved integration API DNS policy {policy_id}"))
    return policy.model_dump(by_alias=True)


# ---------------------------------------------------------------------------
# WANs
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_wans(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List WAN connections via the integration API.

    Args:
        site_id: Site identifier
        settings: Application settings
        limit: Maximum number of WANs to return (1-1000)
        offset: Number of WANs to skip

    Returns:
        Paginated list of WAN connections
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/wans"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    wans = [IntegrationWAN.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(sanitize_log_message(f"Listed {len(wans)} integration API WANs for site {site_id}"))

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": wans,
    }


# ---------------------------------------------------------------------------
# VPN Servers
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_vpn_servers(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List VPN servers via the integration API.

    Args:
        site_id: Site identifier
        settings: Application settings
        limit: Maximum number of servers to return (1-1000)
        offset: Number of servers to skip

    Returns:
        Paginated list of VPN servers
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/vpn/servers"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    servers = [IntegrationVPNServer.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(
        sanitize_log_message(
            f"Listed {len(servers)} integration API VPN servers for site {site_id}"
        )
    )

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": servers,
    }


# ---------------------------------------------------------------------------
# Device Tags
# ---------------------------------------------------------------------------


@read_tool
async def list_integration_device_tags(
    site_id: str,
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List device tags via the integration API.

    For a plain list use `list_device_tags` instead. For the editable MAC tags use
    `list_mac_tags` instead.

    Args:
        site_id: Site identifier
        settings: Application settings
        limit: Maximum number of tags to return (1-1000)
        offset: Number of tags to skip

    Returns:
        Paginated list of device tags
    """
    logger = get_logger(__name__, settings.log_level)
    site_id = validate_site_id(site_id)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        resolved_site_id = await client.resolve_site_id(site_id)
        response = await client.get(
            settings.get_integration_path(f"sites/{resolved_site_id}/device-tags"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    tags = [IntegrationDeviceTag.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(
        sanitize_log_message(f"Listed {len(tags)} integration API device tags for site {site_id}")
    )

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": tags,
    }


# ---------------------------------------------------------------------------
# DPI Categories
# ---------------------------------------------------------------------------


@read_tool
async def list_dpi_application_categories(
    settings: Settings,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """List DPI application categories via the integration API.

    This endpoint is global (not site-scoped) and returns the canonical
    list of application categories used by DPI and traffic-routing features.

    Args:
        settings: Application settings
        limit: Maximum number of categories to return (1-1000)
        offset: Number of categories to skip

    Returns:
        Paginated list of DPI categories
    """
    logger = get_logger(__name__, settings.log_level)
    final_limit, final_offset = validate_limit_offset(limit, offset)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        response = await client.get(
            settings.get_integration_path("dpi/categories"),
            params={"limit": final_limit, "offset": final_offset},
        )

    data = response.get("data", []) if isinstance(response, dict) else []
    total_count = response.get("totalCount", len(data)) if isinstance(response, dict) else len(data)
    count = response.get("count", len(data)) if isinstance(response, dict) else len(data)

    categories = [DPICategory.model_validate(item).model_dump(by_alias=True) for item in data]
    logger.info(sanitize_log_message(f"Listed {len(categories)} DPI application categories"))

    return {
        "offset": final_offset,
        "limit": final_limit,
        "count": count,
        "totalCount": total_count,
        "data": categories,
    }
