"""Client management MCP tools."""

from typing import Any

from ..api import UniFiClient
from ..config import Settings
from ..utils import (
    ResourceNotFoundError,
    ValidationError,
    get_logger,
    log_audit,
    sanitize_log_message,
    validate_confirmation,
    validate_mac_address,
    validate_site_id,
)
from ..utils.access_points import ap_connection_state
from ..utils.access_points import resolve_ap_macs as _resolve_ap_macs
from ..utils.access_points import response_items as _ap_response_items
from ..utils.tool_kind import read_tool, write_tool
from ..utils.validators import coerce_bool
from ..utils.verify import poll_until

_AP_PROVISIONING_POLL_ATTEMPTS = 25


@write_tool
async def block_client(
    site_id: str,
    client_mac: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Block a client from accessing the network.

    Args:
        site_id: Site identifier
        client_mac: Client MAC address
        settings: Application settings
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, validate but don't block the client

    Returns:
        Block result dictionary

    Raises:
        ConfirmationRequiredError: If confirm is not True
        ResourceNotFoundError: If client not found
    """
    site_id = validate_site_id(site_id)
    client_mac = validate_mac_address(client_mac)
    validate_confirmation(confirm, "client management operation", dry_run)
    logger = get_logger(__name__, settings.log_level)

    parameters = {"site_id": site_id, "client_mac": client_mac}

    if dry_run:
        logger.info(
            sanitize_log_message(f"DRY RUN: Would block client '{client_mac}' in site '{site_id}'")
        )
        log_audit(
            operation="block_client",
            parameters=parameters,
            result="dry_run",
            site_id=site_id,
            dry_run=True,
        )
        return {"dry_run": True, "would_block": client_mac}

    try:
        async with UniFiClient(settings) as client:
            await client.authenticate()

            # Verify client exists (check both active and all users)
            response = await client.get(f"/ea/sites/{site_id}/stat/alluser")
            # Client now auto-unwraps the "data" field, so response is the actual data
            clients_data: list[dict[str, Any]] = (
                response if isinstance(response, list) else response.get("data", [])
            )

            client_exists = any(
                validate_mac_address(c.get("mac", "")) == client_mac for c in clients_data
            )
            if not client_exists:
                raise ResourceNotFoundError("client", client_mac)

            # Block the client
            block_data = {"mac": client_mac, "cmd": "block-sta"}
            response = await client.post(f"/ea/sites/{site_id}/cmd/stamgr", json_data=block_data)

            logger.info(sanitize_log_message(f"Blocked client '{client_mac}' in site '{site_id}'"))
            log_audit(
                operation="block_client",
                parameters=parameters,
                result="success",
                site_id=site_id,
            )

            return {
                "success": True,
                "client_mac": client_mac,
                "message": "Client blocked from network",
            }

    except Exception as e:
        logger.error(sanitize_log_message(f"Failed to block client '{client_mac}': {e}"))
        log_audit(
            operation="block_client",
            parameters=parameters,
            result="failed",
            site_id=site_id,
        )
        raise


@write_tool
async def unblock_client(
    site_id: str,
    client_mac: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Unblock a previously blocked client.

    Args:
        site_id: Site identifier
        client_mac: Client MAC address
        settings: Application settings
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, validate but don't unblock the client

    Returns:
        Unblock result dictionary

    Raises:
        ConfirmationRequiredError: If confirm is not True
    """
    site_id = validate_site_id(site_id)
    client_mac = validate_mac_address(client_mac)
    validate_confirmation(confirm, "client management operation", dry_run)
    logger = get_logger(__name__, settings.log_level)

    parameters = {"site_id": site_id, "client_mac": client_mac}

    if dry_run:
        logger.info(
            sanitize_log_message(
                f"DRY RUN: Would unblock client '{client_mac}' in site '{site_id}'"
            )
        )
        log_audit(
            operation="unblock_client",
            parameters=parameters,
            result="dry_run",
            site_id=site_id,
            dry_run=True,
        )
        return {"dry_run": True, "would_unblock": client_mac}

    try:
        async with UniFiClient(settings) as client:
            await client.authenticate()

            # Unblock the client
            unblock_data = {"mac": client_mac, "cmd": "unblock-sta"}
            await client.post(f"/ea/sites/{site_id}/cmd/stamgr", json_data=unblock_data)

            logger.info(
                sanitize_log_message(f"Unblocked client '{client_mac}' in site '{site_id}'")
            )
            log_audit(
                operation="unblock_client",
                parameters=parameters,
                result="success",
                site_id=site_id,
            )

            return {
                "success": True,
                "client_mac": client_mac,
                "message": "Client unblocked",
            }

    except Exception as e:
        logger.error(sanitize_log_message(f"Failed to unblock client '{client_mac}': {e}"))
        log_audit(
            operation="unblock_client",
            parameters=parameters,
            result="failed",
            site_id=site_id,
        )
        raise


@write_tool
async def reconnect_client(
    site_id: str,
    client_mac: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Force a client to reconnect (disconnect and re-authenticate).

    Args:
        site_id: Site identifier
        client_mac: Client MAC address
        settings: Application settings
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, validate but don't force reconnection

    Returns:
        Reconnect result dictionary

    Raises:
        ConfirmationRequiredError: If confirm is not True
        ResourceNotFoundError: If client not found
    """
    site_id = validate_site_id(site_id)
    client_mac = validate_mac_address(client_mac)
    validate_confirmation(confirm, "client management operation", dry_run)
    logger = get_logger(__name__, settings.log_level)

    parameters = {"site_id": site_id, "client_mac": client_mac}

    if dry_run:
        logger.info(
            sanitize_log_message(
                f"DRY RUN: Would force reconnect for client '{client_mac}' in site '{site_id}'"
            )
        )
        log_audit(
            operation="reconnect_client",
            parameters=parameters,
            result="dry_run",
            site_id=site_id,
            dry_run=True,
        )
        return {"dry_run": True, "would_reconnect": client_mac}

    try:
        async with UniFiClient(settings) as client:
            await client.authenticate()

            # Verify client is currently connected
            response = await client.get(f"/ea/sites/{site_id}/sta")
            # Client now auto-unwraps the "data" field, so response is the actual data
            clients_data: list[dict[str, Any]] = (
                response if isinstance(response, list) else response.get("data", [])
            )

            client_exists = any(
                validate_mac_address(c.get("mac", "")) == client_mac for c in clients_data
            )
            if not client_exists:
                raise ResourceNotFoundError("active client", client_mac)

            # Force client reconnection
            reconnect_data = {"mac": client_mac, "cmd": "kick-sta"}
            response = await client.post(
                f"/ea/sites/{site_id}/cmd/stamgr", json_data=reconnect_data
            )

            logger.info(
                sanitize_log_message(
                    f"Forced reconnect for client '{client_mac}' in site '{site_id}'"
                )
            )
            log_audit(
                operation="reconnect_client",
                parameters=parameters,
                result="success",
                site_id=site_id,
            )

            return {
                "success": True,
                "client_mac": client_mac,
                "message": "Client forced to reconnect",
            }

    except Exception as e:
        logger.error(sanitize_log_message(f"Failed to reconnect client '{client_mac}': {e}"))
        log_audit(
            operation="reconnect_client",
            parameters=parameters,
            result="failed",
            site_id=site_id,
        )
        raise


@write_tool
async def authorize_guest(
    site_id: str,
    client_id: str,
    duration: int,
    settings: Settings,
    upload_limit_kbps: int | None = None,
    download_limit_kbps: int | None = None,
    data_usage_limit_mbytes: int | None = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Authorize a guest client for network access.

    Hardware-verified 2026-09-27 against Integration API v10.6.106 (U7
    Express, Network 10.x): the spec route ``/clients/{id}/actions`` answers
    with a 400 ``api.request.unknown-type-id`` for unknown actions (endpoint
    exists and validates), while the legacy singular ``/action`` route
    returns 404 "No endpoint". Payload follows the spec's
    ``AUTHORIZE_GUEST_ACCESS`` discriminator: limits ride at the top level
    (no ``params`` wrapper).

    Args:
        site_id: Site identifier
        client_id: Client MAC address or Integration API client UUID
            (UUID verified live; controllers generally accept either)
        duration: Access duration in seconds (converted to the spec's
            timeLimitMinutes; 1 minute minimum, controller default applies
            when omitted — pass 0 to omit)
        settings: Application settings
        upload_limit_kbps: Upload rate limit (spec txRateLimitKbps, 2-100000)
        download_limit_kbps: Download rate limit (spec rxRateLimitKbps, 2-100000)
        data_usage_limit_mbytes: Data cap in MB (1-1048576)
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, validate but don't authorize

    Returns:
        Authorization result dictionary

    Raises:
        ConfirmationRequiredError: If confirm is not True
    """
    site_id = validate_site_id(site_id)
    client_id = client_id.strip()
    if not client_id:
        raise ValueError("client_id must not be empty")
    validate_confirmation(confirm, "client management operation", dry_run)
    logger = get_logger(__name__, settings.log_level)

    if duration < 0:
        raise ValueError("duration must be >= 0 seconds")
    if upload_limit_kbps is not None and not 2 <= upload_limit_kbps <= 100000:
        raise ValueError("upload_limit_kbps must be between 2 and 100000")
    if download_limit_kbps is not None and not 2 <= download_limit_kbps <= 100000:
        raise ValueError("download_limit_kbps must be between 2 and 100000")
    if data_usage_limit_mbytes is not None and not 1 <= data_usage_limit_mbytes <= 1048576:
        raise ValueError("data_usage_limit_mbytes must be between 1 and 1048576")

    parameters = {
        "site_id": site_id,
        "client_id": client_id,
        "duration": duration,
    }

    if dry_run:
        logger.info(
            sanitize_log_message(
                f"DRY RUN: Would authorize guest client '{client_id}' for {duration}s in site '{site_id}'"
            )
        )
        log_audit(
            operation="authorize_guest",
            parameters=parameters,
            result="dry_run",
            site_id=site_id,
            dry_run=True,
        )
        return {"dry_run": True, "would_authorize": client_id, "duration": duration}

    try:
        async with UniFiClient(settings) as client:
            await client.authenticate()

            # Spec: AUTHORIZE_GUEST_ACCESS with top-level optional limits
            payload: dict[str, Any] = {"action": "AUTHORIZE_GUEST_ACCESS"}
            if duration > 0:
                payload["timeLimitMinutes"] = max(1, -(-duration // 60))
            if upload_limit_kbps is not None:
                payload["txRateLimitKbps"] = upload_limit_kbps
            if download_limit_kbps is not None:
                payload["rxRateLimitKbps"] = download_limit_kbps
            if data_usage_limit_mbytes is not None:
                payload["dataUsageLimitMBytes"] = data_usage_limit_mbytes

            await client.post(
                f"/integration/v1/sites/{site_id}/clients/{client_id}/actions",
                json_data=payload,
            )

            logger.info(
                sanitize_log_message(
                    f"Authorized guest client '{client_id}' for {duration}s in site '{site_id}'"
                )
            )
            log_audit(
                operation="authorize_guest",
                parameters=parameters,
                result="success",
                site_id=site_id,
            )

            return {
                "success": True,
                "client_id": client_id,
                "duration": duration,
                "message": f"Guest authorized for {duration} seconds",
            }

    except Exception as e:
        logger.error(sanitize_log_message(f"Failed to authorize guest client '{client_id}': {e}"))
        log_audit(
            operation="authorize_guest",
            parameters=parameters,
            result="failed",
            site_id=site_id,
        )
        raise


@write_tool
async def limit_bandwidth(
    site_id: str,
    client_mac: str,
    settings: Settings,
    upload_limit_kbps: int | None = None,
    download_limit_kbps: int | None = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Apply bandwidth restrictions to a client.

    Deprecated: the Integration API v10.6.106 defines no bandwidth-only
    client action (hardware-verified — the legacy endpoint 404s). This tool
    now raises ``NotImplementedError`` with migration guidance; use
    ``authorize_guest`` with ``upload_limit_kbps``/``download_limit_kbps``
    to carry limits at authorization time.

    Args:
        site_id: Site identifier
        client_mac: Client MAC address
        settings: Application settings
        upload_limit_kbps: Upload speed limit in kbps
        download_limit_kbps: Download speed limit in kbps
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, validate but don't apply limits

    Raises:
        NotImplementedError: Always — no spec equivalent exists.
    """
    site_id = validate_site_id(site_id)
    client_mac = validate_mac_address(client_mac)
    validate_confirmation(confirm, "client management operation", dry_run)
    logger = get_logger(__name__, settings.log_level)

    # Validate bandwidth limits
    if upload_limit_kbps is not None and upload_limit_kbps <= 0:
        raise ValueError("Upload limit must be positive")
    if download_limit_kbps is not None and download_limit_kbps <= 0:
        raise ValueError("Download limit must be positive")

    parameters = {
        "site_id": site_id,
        "client_mac": client_mac,
        "upload_limit_kbps": upload_limit_kbps,
        "download_limit_kbps": download_limit_kbps,
    }

    if dry_run:
        logger.info(
            sanitize_log_message(
                f"DRY RUN: Would apply bandwidth limits to client '{client_mac}' in site '{site_id}'"
            )
        )
        log_audit(
            operation="limit_bandwidth",
            parameters=parameters,
            result="dry_run",
            site_id=site_id,
            dry_run=True,
        )
        return {
            "dry_run": True,
            "would_limit": client_mac,
            "upload_limit_kbps": upload_limit_kbps,
            "download_limit_kbps": download_limit_kbps,
        }

    # The v10.6.106 Integration API defines exactly two client actions —
    # AUTHORIZE_GUEST_ACCESS and UNAUTHORIZE_GUEST_ACCESS — and no
    # bandwidth-only action. Hardware verification 2026-09-27 confirmed the
    # legacy "limit-bandwidth" endpoint the tool used returns 404 "No
    # endpoint" on current controllers. Bandwidth limits are carried by
    # authorize_guest's txRateLimitKbps/rxRateLimitKbps instead.
    raise NotImplementedError(
        "limit_bandwidth has no Integration API v10.6.106 equivalent — the "
        "legacy 'limit-bandwidth' endpoint returns 404 on current controllers "
        "(hardware-verified 2026-09-27). Apply limits while authorizing via "
        "authorize_guest(upload_limit_kbps=..., download_limit_kbps=...) "
        "instead. For an already-authorized guest, unauthorize and re-authorize "
        "with the desired limits."
    )


#: The controller's per-client command vocabulary. ``cmd/stamgr`` is the
#: legacy route and takes either a single ``mac`` or a ``macs`` list.
_STAMGR_CMDS = {
    "block": "block-sta",
    "unblock": "unblock-sta",
    "reconnect": "kick-sta",
    "forget": "forget-sta",
}

#: Commands that accept the ``macs`` list shape, so N clients go in one
#: request. ``kick-sta`` does NOT: verified live on Network 10.6.111 it reads
#: only the singular ``mac`` field and answers HTTP 500 when ``mac`` is
#: absent, so a reconnect fan-out uses one request per client.
_BATCH_CMDS = frozenset({"block-sta", "unblock-sta", "forget-sta"})

#: Upper bound on one bulk call, so a mistyped argument cannot turn into a
#: request the controller will not answer.
_MAX_BULK_CLIENTS = 100


def _client_user_items(response: Any) -> list[dict[str, Any]]:
    """Unwrap the user collection or a single user record."""
    if isinstance(response, list):
        return [item for item in response if isinstance(item, dict)]
    if not isinstance(response, dict):
        return []
    data = response.get("data", response)
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    return []


async def _find_client_user(client: UniFiClient, site_id: str, client_mac: str) -> dict[str, Any]:
    """Resolve an existing rest/user record by normalized MAC."""
    response = await client.get(f"/ea/sites/{site_id}/rest/user")
    user = next(
        (
            item
            for item in _client_user_items(response)
            if str(item.get("mac", "")).lower() == client_mac.lower()
        ),
        None,
    )
    if user is None:
        raise ResourceNotFoundError("client", client_mac)
    if not user.get("_id"):
        raise ValidationError(f"Client record for {client_mac} has no _id")
    return user


def _client_ap_lock_wire_update(
    site_id: str,
    user: dict[str, Any],
    *,
    enabled: bool,
    ap_mac: str | None,
) -> tuple[str, dict[str, Any]]:
    """Build the confirmed legacy user update.

    The record stores fixed_ap_enabled (bool) and fixed_ap_mac
    (string). Set writes both fields. Clear sets fixed_ap_enabled false and
    deliberately leaves the existing fixed_ap_mac unchanged.
    """
    user_id = user.get("_id")
    if not user_id:
        raise ValidationError("Client user record has no _id")
    payload = dict(user)
    payload["fixed_ap_enabled"] = enabled
    if enabled:
        if not ap_mac:
            raise ValidationError("An AP MAC is required to enable a client AP lock")
        payload["fixed_ap_mac"] = ap_mac
    return f"/ea/sites/{site_id}/rest/user/{user_id}", payload


def _client_ap_lock_state(user: dict[str, Any]) -> dict[str, Any]:
    """Return only the current fixed-AP configuration fields."""
    mac = user.get("fixed_ap_mac")
    return {
        "enabled": coerce_bool(user.get("fixed_ap_enabled", False)),
        "ap_mac": str(mac).lower() if mac else None,
    }


_CLIENT_CONFIG_FIELDS = frozenset(
    {
        "name",
        "note",
        "noted",
        "usergroup_id",
        "use_fixedip",
        "fixed_ip",
        "network_id",
        "local_dns_record",
        "local_dns_record_enabled",
        "blocked",
        "virtual_network_override_enabled",
        "virtual_network_override_id",
    }
)


def _verify_client_ap_lock(
    user: dict[str, Any],
    before: dict[str, Any],
    *,
    enabled: bool,
    ap_mac: str | None,
    verify_mac: bool = True,
) -> dict[str, Any]:
    """Verify lock fields and preservation of explicitly configured user fields."""
    observed = _client_ap_lock_state(user)
    mac_matches = observed["ap_mac"] == (ap_mac.lower() if ap_mac else None)
    changed_other = sorted(
        key
        for key in _CLIENT_CONFIG_FIELDS.intersection(before)
        if key not in user or before[key] != user[key]
    )
    if observed["enabled"] != enabled or (verify_mac and not mac_matches) or changed_other:
        observed_wire = {
            "fixed_ap_enabled": observed["enabled"],
            "fixed_ap_mac": observed["ap_mac"],
            "other_fields_changed": changed_other,
        }
        raise ValidationError(
            "Client AP lock verification failed; write was applied; state not rolled back. "
            f"observed_state={observed_wire!r}"
        )
    return observed


async def _poll_client_ap_lock(
    client: UniFiClient,
    endpoint: str,
    before: dict[str, Any],
    *,
    enabled: bool,
    ap_mac: str | None,
    verify_mac: bool = True,
) -> dict[str, Any]:
    """Poll the user record until the fixed-AP state and preserved fields match."""

    async def read_and_check() -> tuple[bool, dict[str, Any]]:
        """Fetch one user record and compare the requested lock state."""
        response = await client.get(endpoint)
        observed_items = _client_user_items(response)
        observed_user = observed_items[0] if observed_items else {}
        try:
            verified = _verify_client_ap_lock(
                observed_user,
                before,
                enabled=enabled,
                ap_mac=ap_mac,
                verify_mac=verify_mac,
            )
        except ValidationError as exc:
            return False, {"error": str(exc)}
        return True, verified

    verified, observed = await poll_until(read_and_check)
    if not verified:
        raise ValidationError(observed["error"])
    return observed


async def _find_station(
    client: UniFiClient, site_id: str, client_mac: str
) -> dict[str, Any] | None:
    """Return the active stat/sta record for a MAC, if connected."""
    response = await client.get(f"/ea/sites/{site_id}/sta")
    stations = _client_user_items(response)
    return next(
        (
            station
            for station in stations
            if str(station.get("mac", "")).lower() == client_mac.lower()
        ),
        None,
    )


async def _resolve_ap_device(
    client: UniFiClient, site_id: str, ap_selector: str | None
) -> dict[str, Any] | None:
    """Resolve an AP-capable device from one stat/device inventory read."""
    if not ap_selector:
        return None
    devices = _ap_response_items(await client.get(f"/ea/sites/{site_id}/stat/device"))
    try:
        resolved = await _resolve_ap_macs(client, site_id, [ap_selector], devices=devices)
    except ResourceNotFoundError:
        return None
    if not resolved:
        return None
    return next(
        (
            device
            for device in devices
            if str(device.get("mac", "")).casefold() == resolved[0].casefold()
        ),
        None,
    )


async def _read_ap_connection_state(
    client: UniFiClient, site_id: str, ap_mac: str
) -> tuple[bool, str]:
    """Re-read one AP's state and report whether it is connected."""
    devices = _ap_response_items(await client.get(f"/ea/sites/{site_id}/stat/device"))
    ap = next(
        (
            device
            for device in devices
            if str(device.get("mac", "")).casefold() == ap_mac.casefold()
        ),
        None,
    )
    state = ap_connection_state(ap or {})
    return state == "connected", state


async def _wait_for_provisioning_ap(client: UniFiClient, site_id: str, ap_mac: str) -> str:
    """Wait for a provisioning AP to report connected, returning its last state."""
    connected, state = await poll_until(
        lambda: _read_ap_connection_state(client, site_id, ap_mac),
        attempts=_AP_PROVISIONING_POLL_ATTEMPTS,
    )
    return "connected" if connected else state


async def _ap_name_for_mac(client: UniFiClient, site_id: str, ap_mac: str | None) -> str | None:
    """Resolve a saved AP MAC to its current AP name with one inventory read."""
    ap = await _resolve_ap_device(client, site_id, ap_mac)
    return str(ap["name"]) if ap and ap.get("name") else None


@write_tool
async def bulk_client_action(
    site_id: str,
    client_macs: list[str],
    action: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Apply one action to several clients at once, reporting each client.

    Network 11 adds bulk client editing. Live-verified 2026-11-21 against
    Network 10.6.111 (UniFi OS): the legacy ``cmd/stamgr`` route accepts a
    ``macs`` list, so ``block-sta``, ``unblock-sta`` and ``forget-sta`` all
    take N clients in a single request and answer with one record per
    client. ``kick-sta`` is the exception — it reads only the singular
    ``mac`` field — so a reconnect is issued one request per client.

    Unknown MACs are reported and left alone. The controller does not
    validate them: ``block-sta`` on a MAC that has never been seen
    **creates** a blocked client record, so a typo would otherwise leave a
    phantom block behind. Every requested MAC is checked against the site
    inventory first and only the known ones are sent.

    Args:
        site_id: Site identifier
        client_macs: Client MAC addresses to act on
        action: One of ``block``, ``unblock``, ``reconnect``, ``forget``
        settings: Application settings
        confirm: Confirmation flag (must be True to execute)
        dry_run: If True, report what would happen without acting

    Returns:
        Per-client results: ``results`` lists every requested client with its
        outcome, ``not_found`` the ones the site does not know, and the
        counts of what was applied and what failed.

    Raises:
        ConfirmationRequiredError: If confirm is not True
        ValidationError: If the action is unknown or the list is empty
    """
    site_id = validate_site_id(site_id)
    action = action.strip().lower()
    if action not in _STAMGR_CMDS:
        raise ValueError(f"action must be one of {sorted(_STAMGR_CMDS)}, got '{action}'")
    if not client_macs:
        raise ValueError("client_macs must not be empty")
    if len(client_macs) > _MAX_BULK_CLIENTS:
        raise ValueError(
            f"client_macs accepts at most {_MAX_BULK_CLIENTS} clients, got {len(client_macs)}"
        )

    macs: list[str] = []
    for raw in client_macs:
        mac = validate_mac_address(raw)
        if mac not in macs:
            macs.append(mac)

    validate_confirmation(confirm, "bulk client management operation", dry_run)
    # The signature accepts a string, and MCP clients serialise booleans as
    # strings, so the flag is coerced the way the rest of the write tools do
    # it. Without this, dry_run="false" reads as a preview.
    dry_run_bool = coerce_bool(dry_run)
    logger = get_logger(__name__, settings.log_level)
    cmd = _STAMGR_CMDS[action]

    parameters = {"site_id": site_id, "action": action, "client_count": len(macs)}

    if dry_run_bool:
        logger.info(
            sanitize_log_message(
                f"DRY RUN: Would apply '{action}' to {len(macs)} client(s) in site '{site_id}'"
            )
        )
        log_audit(
            operation="bulk_client_action",
            parameters=parameters,
            result="dry_run",
            site_id=site_id,
            dry_run=True,
        )
        return {
            "dry-run": True,
            "action": action,
            "command": cmd,
            "client_count": len(macs),
            "batch_request": cmd in _BATCH_CMDS,
        }

    try:
        async with UniFiClient(settings) as client:
            await client.authenticate()

            # Resolve the requested MACs against the site inventory. A MAC the
            # controller has never seen is not an error to fail on — it is a
            # per-client result, and it must not be sent, because block-sta
            # would create a record for it.
            response = await client.get(f"/ea/sites/{site_id}/stat/alluser")
            clients_data: list[dict[str, Any]] = (
                response if isinstance(response, list) else response.get("data", [])
            )
            known = {validate_mac_address(c.get("mac", "")) for c in clients_data if c.get("mac")}
            present = [m for m in macs if m in known]
            absent = [m for m in macs if m not in known]

            results: list[dict[str, Any]] = [{"mac": m, "status": "not_found"} for m in absent]

            if present:
                if cmd in _BATCH_CMDS:
                    payload = await client.post(
                        f"/ea/sites/{site_id}/cmd/stamgr",
                        json_data={"cmd": cmd, "macs": present},
                    )
                    body = payload.get("data", []) if isinstance(payload, dict) else payload
                    entries = body if isinstance(body, list) else []
                    seen: set[str] = set()
                    for entry in entries:
                        if not isinstance(entry, dict):
                            continue
                        mac = str(entry.get("mac", "")).lower()
                        seen.add(mac)
                        results.append(
                            {
                                "mac": mac,
                                "status": "ok",
                                "blocked": entry.get("blocked"),
                            }
                        )
                    for mac in present:
                        if mac not in seen:
                            results.append({"mac": mac, "status": "no_result"})
                else:
                    # kick-sta has no batch form: one request per client.
                    for mac in present:
                        try:
                            payload = await client.post(
                                f"/ea/sites/{site_id}/cmd/stamgr",
                                json_data={"cmd": cmd, "mac": mac},
                            )
                            body = payload.get("data", []) if isinstance(payload, dict) else payload
                            entries = body if isinstance(body, list) else []
                            blocked = (
                                entries[0].get("blocked")
                                if entries and isinstance(entries[0], dict)
                                else None
                            )
                            results.append({"mac": mac, "status": "ok", "blocked": blocked})
                        except Exception as exc:  # noqa: BLE001 - one client, not the batch
                            results.append(
                                {"mac": mac, "status": "failed", "error": str(exc)[:200]}
                            )

            applied = [r for r in results if r["status"] == "ok"]
            failed = [r for r in results if r["status"] in ("failed", "no_result")]
            not_found = [r for r in results if r["status"] == "not_found"]

            logger.info(
                sanitize_log_message(
                    f"Applied '{action}' to {len(applied)} of {len(macs)} client(s) "
                    f"in site '{site_id}'"
                )
            )
            log_audit(
                operation="bulk_client_action",
                parameters=parameters,
                result="success" if not failed else "partial",
                site_id=site_id,
            )

            return {
                "success": not failed,
                "action": action,
                "command": cmd,
                "batch_request": cmd in _BATCH_CMDS,
                "requested": len(macs),
                "applied": len(applied),
                "failed": len(failed),
                "not_found": len(not_found),
                "results": sorted(results, key=lambda r: r["mac"]),
            }

    except Exception as e:
        logger.error(
            sanitize_log_message(
                f"Failed to apply '{action}' to {len(macs)} client(s) in site '{site_id}': {e}"
            )
        )
        log_audit(
            operation="bulk_client_action",
            parameters=parameters,
            result="failed",
            site_id=site_id,
        )
        raise


@read_tool
async def get_client_ap_lock(site_id: str, client_mac: str, settings: Settings) -> dict[str, Any]:
    """Read a client's fixed-AP lock and current station association.

    To change the lock use `set_client_ap_lock` instead.

    Args:
        site_id: Site identifier
        client_mac: Client MAC address
        settings: Application settings

    Returns:
        Lock enabled state, configured AP MAC/name, and current stat/sta AP MAC
    """
    site_id = validate_site_id(site_id)
    client_mac = validate_mac_address(client_mac)
    async with UniFiClient(settings) as client:
        await client.authenticate()
        user = await _find_client_user(client, site_id, client_mac)
        station = await _find_station(client, site_id, client_mac)
        state = _client_ap_lock_state(user)
        ap_name = await _ap_name_for_mac(client, site_id, state["ap_mac"])
    return {
        "client_mac": client_mac,
        **state,
        "ap_name": ap_name,
        "connected_ap_mac": (
            str(station.get("ap_mac")).lower() if station and station.get("ap_mac") else None
        ),
    }


@write_tool
async def set_client_ap_lock(
    site_id: str,
    client_mac: str,
    ap_name_or_mac: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
    allow_offline_ap: bool | str = False,
) -> dict[str, Any]:
    """Lock a wireless client to a specific AP.

    To read the current lock use `get_client_ap_lock` instead.

    A locked client cannot roam and loses WiFi connectivity if that AP is
    offline. AP selectors resolve against UAP devices and gateway radios listed
    in the default All APs group, by exact name or MAC.
    Numeric stat/device state names follow the aiounifi DeviceState enum: 0
    disconnected, 1 connected, 2 pending, 4 upgrading, 5 provisioning, 6
    heartbeat missed, and 7 adopting. States other than connected and
    provisioning are inferred from the aiounifi enum and have not been
    confirmed live. A provisioning AP is re-read for up to about 60 seconds
    at 2.5-second intervals until
    connected before an applied lock; dry runs never wait. Clients should set
    an MCP tool timeout long enough for this wait. Other non-connected states
    require allow_offline_ap=True. Read-back verifies the requested lock
    fields and preservation of the explicit user-configuration field allowlist;
    changing runtime fields such as disconnect_timestamp is allowed.
    The fixed-AP user-record fields and write shape were confirmed on Network
    11.1.61.

    Args:
        site_id: Site identifier
        client_mac: Existing client MAC address
        ap_name_or_mac: Exact AP name or case-insensitive AP MAC
        settings: Application settings
        allow_offline_ap: Permit selecting an AP not currently connected
        confirm: Must be true to apply the change
        dry_run: Resolve the client/AP and preview without writing

    Returns:
        Old/new lock state for dry runs or verified current lock state

    Raises:
        ResourceNotFoundError: If the client or AP does not exist
        ValidationError: If resolution or read-back verification fails
    """
    validate_confirmation(confirm, "set client AP lock", dry_run)
    site_id = validate_site_id(site_id)
    client_mac = validate_mac_address(client_mac)
    if not ap_name_or_mac or not ap_name_or_mac.strip():
        raise ValidationError("AP name or MAC cannot be empty")

    async with UniFiClient(settings) as client:
        await client.authenticate()
        user = await _find_client_user(client, site_id, client_mac)
        ap = await _resolve_ap_device(client, site_id, ap_name_or_mac.strip())
        if ap is None:
            raise ResourceNotFoundError("access point", ap_name_or_mac.strip())
        target_ap_mac = str(ap["mac"]).lower()
        target_ap_name = str(ap.get("name") or target_ap_mac)
        target_ap_state = ap_connection_state(ap)
        is_dry_run = coerce_bool(dry_run)
        if target_ap_state == "provisioning" and not is_dry_run:
            target_ap_state = await _wait_for_provisioning_ap(client, site_id, target_ap_mac)
            if target_ap_state in {"pending", "upgrading", "provisioning", "adopting"}:
                raise ValidationError(
                    f"Access point '{target_ap_name}' is still {target_ap_state}; "
                    "retry after it finishes provisioning"
                )
        if (
            target_ap_state != "connected"
            and not (is_dry_run and target_ap_state == "provisioning")
            and not coerce_bool(allow_offline_ap)
        ):
            raise ValidationError(
                f"Access point '{target_ap_name}' is {target_ap_state}; "
                "set allow_offline_ap=True to proceed"
            )
        old_state = _client_ap_lock_state(user)
        new_state = {"enabled": True, "ap_mac": target_ap_mac}
        if is_dry_run:
            return {
                "dry_run": True,
                "operation": "set_client_ap_lock",
                "client_mac": client_mac,
                "old": old_state,
                "new": new_state,
                "ap_name": target_ap_name,
                "ap_mac": target_ap_mac,
                "ap_state": target_ap_state,
            }

        endpoint, payload = _client_ap_lock_wire_update(
            site_id, user, enabled=True, ap_mac=target_ap_mac
        )
        await client.put(
            settings.get_site_api_path(site_id, endpoint.removeprefix(f"/ea/sites/{site_id}/")),
            json_data=payload,
        )
        verified = await _poll_client_ap_lock(
            client, endpoint, user, enabled=True, ap_mac=target_ap_mac
        )
        return {
            "client_mac": client_mac,
            **verified,
            "ap_name": target_ap_name,
            "ap_mac": target_ap_mac,
            "ap_state": target_ap_state,
        }


@write_tool
async def clear_client_ap_lock(
    site_id: str,
    client_mac: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Clear a client's fixed-AP lock.

    The confirmed clear operation disables the lock and includes the saved AP
    MAC in the request. The controller may blank that MAC on read-back; only
    the disabled flag and preservation of explicitly configured user fields
    are verified. Runtime fields may change during the write.

    Args:
        site_id: Site identifier
        client_mac: Existing client MAC address
        settings: Application settings
        confirm: Must be true to apply the change
        dry_run: Preview without writing

    Returns:
        Old/new lock state for dry runs or verified current lock state

    Raises:
        ResourceNotFoundError: If the client does not exist
        ValidationError: If read-back verification fails
    """
    validate_confirmation(confirm, "clear client AP lock", dry_run)
    site_id = validate_site_id(site_id)
    client_mac = validate_mac_address(client_mac)

    async with UniFiClient(settings) as client:
        await client.authenticate()
        user = await _find_client_user(client, site_id, client_mac)
        old_state = _client_ap_lock_state(user)
        new_state = {"enabled": False, "ap_mac": old_state["ap_mac"]}
        if coerce_bool(dry_run):
            return {
                "dry_run": True,
                "operation": "clear_client_ap_lock",
                "client_mac": client_mac,
                "old": old_state,
                "new": new_state,
            }

        endpoint, payload = _client_ap_lock_wire_update(site_id, user, enabled=False, ap_mac=None)
        await client.put(
            settings.get_site_api_path(site_id, endpoint.removeprefix(f"/ea/sites/{site_id}/")),
            json_data=payload,
        )
        verified = await _poll_client_ap_lock(
            client,
            endpoint,
            user,
            enabled=False,
            ap_mac=old_state["ap_mac"],
            verify_mac=False,
        )
        return {"client_mac": client_mac, **verified}
