"""Local Network static route configuration and gateway forwarding state (#421)."""

import re
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager
from ipaddress import IPv6Address, ip_address, ip_network
from typing import Any, Literal

import httpx
from pydantic import StrictBool, StrictInt

from ..api import UniFiClient
from ..config import APIType, Settings
from ..utils import (
    APIError,
    AuthenticationError,
    ValidationError,
    validate_confirmation,
    validate_site_id,
)
from ..utils.exceptions import NetworkError, ResourceNotFoundError, UniFiMCPException
from ..utils.tool_kind import read_tool, write_tool
from ..utils.validators import coerce_bool, validate_object_id

Kind = Literal["nexthop-route", "interface-route", "blackhole"]
_FIELDS = {
    "name": "name",
    "enabled": "enabled",
    "destination": "static-route_network",
    "route_type": "static-route_type",
    "next_hop": "static-route_nexthop",
    "interface": "static-route_interface",
    "distance": "static-route_distance",
}


def _local(settings: Settings) -> None:
    if settings.api_type != APIType.LOCAL:
        raise ValidationError("Routing requires a local Network controller")


@asynccontextmanager
async def _site(site_id: str, settings: Settings) -> AsyncIterator[tuple[UniFiClient, str]]:
    _local(settings)
    async with UniFiClient(settings) as client:
        await client.authenticate()
        client.preserve_envelope = True
        yield client, validate_site_id(client._site_uuid_to_name.get(site_id, site_id))


class _Unsupported(APIError):
    """Legacy controller reports a missing endpoint in a successful HTTP response."""


def _check(raw: Any) -> None:
    if isinstance(raw, dict):
        meta = raw.get("meta", {})
        if not isinstance(meta, dict) or meta.get("rc", "ok") != "ok":
            msg = meta.get("msg") if isinstance(meta, dict) else None
            if msg in ("api.err.LoginRequired", "api.err.NoPermission", "api.err.Unauthorized"):
                raise AuthenticationError("Routing access denied")
            if msg in (
                "api.err.NotFound",
                "api.err.Invalid",
                "api.err.Unsupported",
                "api.err.InvalidPath",
            ):
                raise _Unsupported(f"Controller rejected routing request: {msg}")
            # Only expose structured API codes, never free text or the raw envelope.
            detail = (
                f": {msg}"
                if isinstance(msg, str) and re.fullmatch(r"api\.err\.[A-Za-z0-9_.-]{1,80}", msg)
                else ""
            )
            raise APIError(f"Controller rejected routing request{detail}")
        if raw.get("truncated"):
            raise APIError("Controller truncated the routing table; cannot report all routes")


def _rows(raw: Any) -> list[dict[str, Any]]:
    _check(raw)
    value = raw.get("data", raw) if isinstance(raw, dict) else raw
    if isinstance(value, dict) and "items" in value:
        _check(value)
        value = value["items"]
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise APIError("Unexpected response: expected a list of route objects")
    return value


def _static(row: dict[str, Any]) -> dict[str, Any]:
    if row.get("type") != "static-route" or not row.get("static-route_network"):
        raise APIError("Expected a static route with a destination")
    route = {key: row.get(field) for key, field in _FIELDS.items()}
    route["id"] = row.get("_id")
    distance = route["distance"]
    if isinstance(distance, str) and re.fullmatch(r"[0-9]{1,3}", distance):
        route["distance"] = int(distance)
    for key in ("gateway_type", "gateway_device"):
        if key in row:
            route[key] = row[key]
    return route


@read_tool
async def list_static_routes(site_id: str, settings: Settings) -> list[dict[str, Any]]:
    """List configured static routes including disabled entries, not active or policy routes.

    Args:
        site_id: Local site name or UUID.
        settings: Server settings.
    """
    validate_site_id(site_id)
    async with _site(site_id, settings) as (client, name):
        rows = _rows(await client.get(settings.get_site_api_path(name, "rest/routing")))
        if any(not row.get("type") for row in rows):
            raise APIError("Routing record missing its type")
        return [_static(row) for row in rows if row["type"] == "static-route"]


def _active(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for row in rows:
        prefix = row.get("pfx") or row.get("destination") or row.get("target_subnet")
        hops = row.get("nh")
        if not isinstance(hops, list):
            hops = row.get("nexthops")
        if not isinstance(hops, list):
            hops = []
        if not isinstance(prefix, str) or not prefix:
            raise APIError("Unexpected gateway routing table record")
        for hop in hops or [row]:
            if not isinstance(hop, dict):
                raise APIError("Malformed next hop in routing table")
            if hop.get("in_use") is False:
                continue
            result.append(
                {
                    "prefix": prefix,
                    "next_hop": hop.get("via") or hop.get("gateway") or hop.get("nexthop"),
                    "interface": hop.get("intf") or hop.get("interface"),
                    "origin": row.get("origin", row.get("proto")),
                    "metric": row.get("metric"),
                    "distance": row.get("distance"),
                    "table": row.get("table"),
                    "route_type": row.get("route_type", row.get("type")),
                }
            )
    return result


@read_tool
async def get_routing_table(site_id: str, settings: Settings) -> list[dict[str, Any]]:
    """Read the active gateway routing table, one row per next hop. A policy table is not the main table. Unreported fields are null.

    Args:
        site_id: Local site name or UUID.
        settings: Server settings.
    """
    validate_site_id(site_id)
    async with _site(site_id, settings) as (client, name):
        try:
            rows = _rows(await client.get(settings.get_site_api_path(name, "stat/routing")))
        except (ResourceNotFoundError, _Unsupported):
            rows = None
        if rows:
            return _active(rows)
        # Some versions leave stat/routing empty and report routes only through v2.
        try:
            return _active(_rows(await client.get(settings.get_v2_api_path(name) + "/routes")))
        except (ResourceNotFoundError, _Unsupported, AuthenticationError) as exc:
            if rows is not None:
                return []
            if isinstance(exc, AuthenticationError):
                raise AuthenticationError("Active routing table access denied") from None
            raise APIError("Active routing table unavailable on this controller") from None


def _preview(settings: Settings, op: str, confirm: bool | str, dry_run: bool | str) -> bool:
    if isinstance(dry_run, str) and dry_run.lower() not in ("true", "false", "1", "0", "yes", "no"):
        raise ValidationError("Invalid dry_run")
    validate_confirmation(confirm, op, dry_run)
    _local(settings)
    return coerce_bool(dry_run)


def _validate(fields: dict[str, Any], *, partial: bool = False) -> None:
    if not fields:
        raise ValidationError("Specify at least one change")
    for key in ("name", "destination", "next_hop", "interface"):
        if key in fields and not isinstance(fields[key], str):
            raise ValidationError(f"{key} must be a string")
    if "name" in fields and (not fields["name"].strip() or len(fields["name"]) > 128):
        raise ValidationError("Provide a route name of 1-128 characters")
    if "enabled" in fields and type(fields["enabled"]) is not bool:
        raise ValidationError("enabled must be boolean")
    if "distance" in fields and (
        type(fields["distance"]) is not int or not 1 <= fields["distance"] <= 255
    ):
        raise ValidationError("distance must be 1-255")
    if "interface" in fields and not re.fullmatch(r"[a-zA-Z0-9_-]+", fields["interface"]):
        raise ValidationError("Invalid interface")
    dest = fields.get("destination")
    via = fields.get("next_hop")
    try:
        network = ip_network(dest) if dest is not None else None
        if network is not None and (
            str(network) != dest or network.prefixlen == 0 or "%" in str(network)
        ):
            raise ValueError
        if via is not None:
            addr = ip_address(via)
            if (
                addr.is_unspecified
                or addr.is_multicast
                or addr.is_loopback
                or via == "255.255.255.255"
                or "%" in via
                or (isinstance(addr, IPv6Address) and addr.ipv4_mapped is not None)
                or (network is not None and addr.version != network.version)
            ):
                raise ValueError
    except ValueError:
        raise ValidationError(
            "Expected a canonical non-default CIDR and a same-family unicast next hop"
        ) from None
    kind = fields.get("route_type")
    if kind is None and partial:
        if via and fields.get("interface"):
            raise ValidationError("Choose either next_hop or interface")
        return
    if kind not in ("nexthop-route", "interface-route", "blackhole"):
        raise ValidationError("Unknown route_type")
    for key, target in (("next_hop", "nexthop-route"), ("interface", "interface-route")):
        if (key in fields or not partial) and bool(fields.get(key)) != (kind == target):
            raise ValidationError(f"{key} must be supplied only for {target}")


def _payload(fields: dict[str, Any]) -> dict[str, Any]:
    return {_FIELDS[k]: v for k, v in fields.items()}


def _one(raw: Any, route_id: str | None = None) -> dict[str, Any]:
    rows = _rows(raw)
    if len(rows) != 1 or not rows[0].get("_id") or (route_id and rows[0]["_id"] != route_id):
        raise APIError("Expected one matching route")
    _static(rows[0])
    return rows[0]


def _configured(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k in _FIELDS and v not in (None, "")}


def _verified(raw: Any, fields: dict[str, Any], route_id: str) -> dict[str, Any]:
    row = _static(_one(raw, route_id))
    for key, value in fields.items():
        if type(row[key]) is not type(value) or row[key] != value:
            raise APIError(f"Route readback mismatch: {key}")
    _validate(_configured(row))
    return row


async def _submit(request: Awaitable[Any], operation: str) -> Any:
    """Separate explicit write rejection from transport loss or failed readback."""
    try:
        response = await request
    except (APIError, NetworkError) as exc:
        if (
            isinstance(exc, APIError)
            and exc.status_code is not None
            and 400 <= exc.status_code < 500
            and exc.status_code != 408
        ):
            raise APIError(
                f"Controller rejected route {operation} (HTTP {exc.status_code})",
                status_code=exc.status_code,
            ) from None
        raise APIError(
            f"Route {operation} unconfirmed. List static routes before retrying."
        ) from exc
    _check(response)
    return response


@write_tool
async def create_static_route(
    site_id: str,
    name: str,
    destination: str,
    settings: Settings,
    route_type: Kind = "nexthop-route",
    next_hop: str | None = None,
    interface: str | None = None,
    distance: StrictInt = 1,
    enabled: StrictBool = True,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Create a configured static route. A blackhole discards matching traffic.

    Args:
        site_id: Local site name or UUID.
        name: Route label.
        destination: Non-default IPv4 or IPv6 network in CIDR notation.
        settings: Server settings.
        route_type: nexthop-route, interface-route or blackhole.
        next_hop: Router IP for nexthop-route only.
        interface: Interface identifier for interface-route only.
        distance: Administrative distance from 1 to 255.
        enabled: Enable the new route.
        confirm: Explicit approval to apply.
        dry_run: Preview without controller access.
    """
    validate_site_id(site_id)
    preview = _preview(settings, "create_static_route", confirm, dry_run)
    fields = {
        "name": name,
        "destination": destination,
        "route_type": route_type,
        "distance": distance,
        "enabled": enabled,
    }
    if next_hop is not None:
        fields["next_hop"] = next_hop
    if interface is not None:
        fields["interface"] = interface
    _validate(fields)
    body = {"type": "static-route", **_payload(fields)}
    if preview:
        return {"dry_run": True, "site_id": site_id, "create": body}
    # A lost POST response does not mean the controller failed to create the route.
    async with _site(site_id, settings.model_copy(update={"max_retries": 0})) as (client, site):
        path = settings.get_site_api_path(site, "rest/routing")
        response = await _submit(client.post(path, body), "creation")
        try:
            rows = _rows(response)
            if len(rows) != 1:
                raise APIError("Expected one created route ID")
            route_id = validate_object_id(rows[0].get("_id", ""), "route_id")
            return _verified(await client.get(path + "/" + route_id), fields, route_id)
        except UniFiMCPException as exc:
            raise APIError(
                "Route creation unconfirmed. List static routes before retrying."
            ) from exc


@write_tool
async def update_static_route(
    site_id: str,
    route_id: str,
    settings: Settings,
    name: str | None = None,
    destination: str | None = None,
    route_type: Kind | None = None,
    next_hop: str | None = None,
    interface: str | None = None,
    distance: StrictInt | None = None,
    enabled: StrictBool | None = None,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Change only supplied static route fields. Changing type requires its new target.

    Args:
        site_id: Local site name or UUID.
        route_id: ID from list_static_routes.
        settings: Server settings.
        name: New label.
        destination: Non-default network CIDR.
        route_type: nexthop-route, interface-route or blackhole.
        next_hop: Next-hop IP.
        interface: Interface identifier.
        distance: Administrative distance from 1 to 255.
        enabled: Enable or disable this route.
        confirm: Explicit approval to apply.
        dry_run: Preview without controller access or current-state checks.
    """
    validate_site_id(site_id)
    preview = _preview(settings, "update_static_route", confirm, dry_run)
    route_id = validate_object_id(route_id, "route_id")
    values = {
        "name": name,
        "destination": destination,
        "route_type": route_type,
        "next_hop": next_hop,
        "interface": interface,
        "enabled": enabled,
        "distance": distance,
    }
    changes = {k: v for k, v in values.items() if v is not None}
    _validate(changes, partial=True)
    body = _payload(changes)
    if preview:
        return {"dry_run": True, "site_id": site_id, "route_id": route_id, "changes": body}
    async with _site(site_id, settings) as (client, site):
        path = settings.get_site_api_path(site, "rest/routing") + "/" + route_id
        raw = _one(await client.get(path), route_id)
        if raw.get("attr_no_edit"):
            raise ValidationError("Protected route")
        current = _static(raw)
        merged = _configured(current)
        # PUT may replace the record. Preserve controller-specific fields and
        # explicitly clear the previous target even on merge-style controllers.
        body = raw | body
        if route_type is not None and route_type != current["route_type"]:
            for target in ("next_hop", "interface"):
                if target in merged and target not in changes:
                    body[_FIELDS[target]] = ""
            merged.pop("next_hop", None)
            merged.pop("interface", None)
        expected = merged | changes
        _validate(expected)
        await _submit(client.put(path, body), "update")
        try:
            return _verified(await client.get(path), expected, route_id)
        except UniFiMCPException as exc:
            raise APIError("Route update unconfirmed. List static routes before retrying.") from exc


@write_tool
async def delete_static_route(
    site_id: str,
    route_id: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Remove a static route after checking its ID, type and deletion protection.

    Args:
        site_id: Local site name or UUID.
        route_id: ID from list_static_routes.
        settings: Server settings.
        confirm: Explicit approval to delete.
        dry_run: Preview without controller access.
    """
    validate_site_id(site_id)
    preview = _preview(settings, "delete_static_route", confirm, dry_run)
    route_id = validate_object_id(route_id, "route_id")
    if preview:
        return {"dry_run": True, "site_id": site_id, "route_id": route_id, "delete": True}
    async with _site(site_id, settings.model_copy(update={"max_retries": 0})) as (client, site):
        path = settings.get_site_api_path(site, "rest/routing")
        raw = _one(await client.get(path + "/" + route_id), route_id)
        if raw.get("attr_no_delete"):
            raise ValidationError("Protected route")
        try:
            _check(await client.delete(path + "/" + route_id))
        except (NetworkError, ResourceNotFoundError):
            # Reconcile a lost response or concurrent deletion without replay.
            pass
        except APIError as exc:
            # The client wraps a peer disconnect as APIError, not NetworkError.
            if not isinstance(exc.__cause__, httpx.RemoteProtocolError):
                raise
        try:
            rows = _rows(await client.get(path))
        except UniFiMCPException as exc:
            raise APIError("Could not verify deletion; list routes before retrying") from exc
        for row in rows:
            identity = row.get("_id")
            kind = row.get("type")
            unrelated = isinstance(kind, str) and kind.strip() not in ("", "static-route")
            if identity == route_id or (
                not unrelated and (not isinstance(identity, str) or not identity.strip())
            ):
                raise APIError("Could not verify deletion; list routes before retrying")
        return {"deleted": route_id}
